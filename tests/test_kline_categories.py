"""A4：60 日位置取不到时，日志要分得清「网络错」「次新」「坏代码」。

团队 2026-11-28 的结论：``_kline_60`` 原先把所有失败都收敛成一个 ``None``，日志只剩
一句「focus_pos: N 只未取到日线」。三种原因处置完全不同——接口没连上值得退避重试；
次新股上市不满 61 个交易日，本来就没有 60 日口径，重试多少次都一样；代码在源站查
不到属于数据问题，同样不该重试。混在一起，等于每次都要人工翻接口日志才知道该不该
重试，也说不清「这个数是不是缺陷」——A4 的验收只看 ``net_error``，其余两类不算缺陷。

这里锁四件事：三类各自的 reason；只有 ``net_error`` 走退避重试（其余调用次数必须是
1）；三类计数都落到 stderr 那一行；取到的那只仍照旧补进 ``focus_pos``。
"""

from __future__ import annotations

import importlib.util
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pm():
    """按路径加载 scripts/post_market.py：它自己会把 scripts/ 与仓库根插进 sys.path。"""
    spec = importlib.util.spec_from_file_location(
        "_post_market_kline_categories", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class _Resp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *exc) -> bool:
        return False


def _klines(n: int, close: float = 10.0) -> bytes:
    rows = [f"2026-01-01,{close},{close}" for _ in range(n)]
    return json.dumps({"data": {"klines": rows}}).encode()


@pytest.fixture()
def slept(monkeypatch, pm):
    out: list[float] = []
    monkeypatch.setattr(pm.time, "sleep", lambda seconds: out.append(seconds))
    return out


def test_ok_returns_the_three_numbers(monkeypatch, pm, slept):
    monkeypatch.setattr(
        pm.urllib.request, "urlopen", lambda req, timeout=None: _Resp(_klines(70))
    )

    hit, reason = pm._kline_60_with_retry("000001")

    assert reason == "ok"
    assert set(hit) == {"today", "gain60", "from_high"}


def test_short_history_is_not_retried(monkeypatch, pm, slept):
    calls: list[str] = []

    def fake(req, timeout=None):
        calls.append(req.full_url)
        return _Resp(_klines(30))

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "short_history")
    assert len(calls) == 1, "次新股重试多少次都是同一个结果，不该退避重试"


def test_bad_code_is_not_retried(monkeypatch, pm, slept, capsys):
    calls: list[str] = []

    def fake(req, timeout=None):
        calls.append(req.full_url)
        return _Resp(_klines(70, close=0.0))

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "bad_code")
    assert len(calls) == 1
    # 明细要能查到：价格 ≤ 0 这条入口以前是静默的
    assert "non-positive price" in capsys.readouterr().err


def test_net_error_is_retried_with_backoff(monkeypatch, pm, slept):
    calls: list[str] = []

    def boom(req, timeout=None):
        calls.append(req.full_url)
        raise OSError("connection reset by peer")

    monkeypatch.setattr(pm.urllib.request, "urlopen", boom)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "net_error")
    assert len(calls) == 1 + len(pm._KLINE_RETRY_DELAYS)
    assert slept == list(pm._KLINE_RETRY_DELAYS)


def test_counts_line_lists_all_three_categories(monkeypatch, pm, slept, capsys):
    def fake(req, timeout=None):
        url = req.full_url
        if "0.000001" in url:
            return _Resp(_klines(70))  # 取到
        if "0.000002" in url:
            return _Resp(_klines(30))  # 次新
        if "0.000003" in url:
            return _Resp(_klines(70, close=0.0))  # 坏代码
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake)

    payload = {
        "kpi": {"date": "2026-11-28", "_status": "final"},
        "em_zt": [
            {"n": "网络票", "c": "000001"},
            {"n": "次新票", "c": "000002"},
            {"n": "坏码票", "c": "000003"},
        ],
        "filter": {},
    }
    read = {
        "focus": {
            "主桶": [
                {"stocks": [{"name": "网络票"}, {"name": "次新票"}, {"name": "坏码票"}]}
            ]
        }
    }

    pm._fill_focus_position(payload, read)

    err = capsys.readouterr().err
    assert "net_error=0" in err
    assert "short_history=1" in err
    assert "bad_code=1" in err
    assert "取到 1 只" in err
    assert payload["focus_pos"]["网络票"]["gain60"].startswith("+")


def test_http_404_is_bad_code_and_not_retried(monkeypatch, pm, slept):
    calls: list[str] = []

    def fake(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "bad_code")
    assert len(calls) == 1, "源站没有这个代码，重试变不出数据"


def test_http_503_is_net_error_and_retried(monkeypatch, pm, slept):
    calls: list[str] = []

    def fake(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None, None)

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "net_error")
    assert len(calls) == 1 + len(pm._KLINE_RETRY_DELAYS)


def test_empty_klines_is_bad_code_not_short_history(monkeypatch, pm, slept, capsys):
    calls: list[str] = []

    def fake(req, timeout=None):
        calls.append(req.full_url)
        return _Resp(json.dumps({"data": {"klines": []}}).encode())

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "bad_code"), "空 K 线是代码的问题，不是次新股"
    assert len(calls) == 1
    # 以前这条入口完全静默，日志只剩计数
    assert "empty klines" in capsys.readouterr().err
