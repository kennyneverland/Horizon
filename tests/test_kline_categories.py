"""A4：60 日位置取不到时，日志要分得清「网络错」「次新」「坏代码」。

团队 2026-11-28 的结论：``_kline_60`` 原先把所有失败都收敛成一个 ``None``，日志只剩
一句「focus_pos: N 只未取到日线」。三种原因处置完全不同——接口没连上值得退避重试；
次新股上市不满 61 个交易日，本来就没有 60 日口径，重试多少次都一样；代码在源站查
不到属于数据问题，同样不该重试。混在一起，等于每次都要人工翻接口日志才知道该不该
重试，也说不清「这个数是不是缺陷」——A4 的验收只看 ``net_error``，其余两类不算缺陷。

这里锁四件事：三类各自的 reason；只有 ``net_error`` 走退避重试（其余调用次数必须是
1）；三类计数都落到 stderr 那一行；取到的那只仍照旧补进 ``focus_pos``。

2026-12-02 起 ``_kline_60`` 改走 ``price_stage.stage()``（东财失败自动换新浪），HTTP
不再由 post_market 直接发起，所以 mock 分两层：

* 重试与分类语义 → mock ``price_stage.stage`` 与 ``_kline_60_sina``，数调用次数；
* 404／503／空 K 线／非正价格归到哪一类 → 直接测 ``price_stage._fetch_closes_em``
  与 ``_kline_60_sina`` 的解析，日志断言也在这一层。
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


def _em_klines(n: int, close: float = 10.0) -> bytes:
    """东财日线格式：{"data": {"klines": ["日期,收盘,..."]}}。"""
    rows = [f"2026-01-01,{close},{close}" for _ in range(n)]
    return json.dumps({"data": {"klines": rows}}).encode()


def _sina_rows(n: int, close: float = 10.0) -> bytes:
    """新浪日线格式：[{"close": "10.0"}, ...]。"""
    return json.dumps([{"close": str(close)} for _ in range(n)]).encode()


def _ok_stage():
    return {"today": "+1.0%", "gain60": "+2.0%", "from_high": "-3.0%"}, "ok"


@pytest.fixture()
def slept(monkeypatch, pm):
    out: list[float] = []
    monkeypatch.setattr(pm.time, "sleep", lambda seconds: out.append(seconds))
    return out


def test_ok_returns_the_three_numbers(monkeypatch, pm, slept):
    monkeypatch.setattr(pm.price_stage, "stage", lambda code: _ok_stage())

    hit, reason = pm._kline_60_with_retry("000001")

    assert reason == "ok"
    # 2026-12-28：函数后来多返回 gain10，改为「至少包含三键」而不是精确相等
    assert {"today", "gain60", "from_high"} <= set(hit)


def test_short_history_is_not_retried(monkeypatch, pm, slept):
    calls: list[str] = []

    def fake(code):
        calls.append(code)
        return None, "short_history"

    def no_sina(code):
        raise AssertionError("次新股不该换源：东财已拿到数据，只是不够 61 根")

    monkeypatch.setattr(pm.price_stage, "stage", fake)
    monkeypatch.setattr(pm, "_kline_60_sina", no_sina)

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "short_history")
    assert len(calls) == 1, "次新股重试多少次都是同一个结果，不该退避重试"


def test_bad_code_is_not_retried(monkeypatch, pm, slept, capsys):
    calls: list[str] = []

    def fake(code):
        calls.append(code)
        return None, "bad_code"

    monkeypatch.setattr(pm.price_stage, "stage", fake)
    # 新浪兜底照跑，价格 ≤ 0 的明细要能从 stderr 里查到
    monkeypatch.setattr(
        pm.urllib.request,
        "urlopen",
        lambda req, timeout=None: _Resp(_sina_rows(70, close=0.0)),
    )

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "bad_code")
    assert len(calls) == 1
    assert "non-positive price" in capsys.readouterr().err


def test_net_error_is_retried_with_backoff(monkeypatch, pm, slept):
    calls: list[str] = []

    def fake(code):
        calls.append(code)
        return None, "net_error"

    monkeypatch.setattr(pm.price_stage, "stage", fake)
    monkeypatch.setattr(pm, "_kline_60_sina", lambda code: (None, "net_error"))

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "net_error")
    assert len(calls) == 1 + len(pm._KLINE_RETRY_DELAYS)
    assert slept == list(pm._KLINE_RETRY_DELAYS)


def test_counts_line_lists_all_three_categories(monkeypatch, pm, slept, capsys):
    def fake(code):
        if code == "000001":
            return _ok_stage()  # 取到
        if code == "000002":
            return None, "short_history"  # 次新
        if code == "000003":
            return None, "bad_code"  # 坏代码
        raise AssertionError(f"unexpected code: {code}")

    monkeypatch.setattr(pm.price_stage, "stage", fake)
    monkeypatch.setattr(pm, "_kline_60_sina", lambda code: (None, "bad_code"))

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


def test_http_404_is_bad_code(monkeypatch, pm, slept):
    """404 的归类在 price_stage：源站没有这个代码，重试变不出数据。"""

    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)

    monkeypatch.setattr(pm.price_stage.urllib.request, "urlopen", boom)

    closes, reason = pm.price_stage._fetch_closes_em("000001")

    assert (closes, reason) == ([], "bad_code")


def test_http_503_is_net_error_and_retried(monkeypatch, pm, slept):
    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None, None)

    monkeypatch.setattr(pm.price_stage.urllib.request, "urlopen", boom)
    closes, reason = pm.price_stage._fetch_closes_em("000001")
    assert (closes, reason) == ([], "net_error")

    calls: list[str] = []

    def fake(code):
        calls.append(code)
        return None, "net_error"

    monkeypatch.setattr(pm.price_stage, "stage", fake)
    monkeypatch.setattr(pm, "_kline_60_sina", lambda code: (None, "net_error"))

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "net_error")
    assert len(calls) == 1 + len(pm._KLINE_RETRY_DELAYS)


def test_empty_klines_is_bad_code_not_short_history(monkeypatch, pm, slept, capsys):
    calls: list[str] = []

    def fake(code):
        calls.append(code)
        return None, "bad_code"

    monkeypatch.setattr(pm.price_stage, "stage", fake)
    # 新浪兜底返回空数组：closes 为空，不是「不够 61 根」
    monkeypatch.setattr(pm.urllib.request, "urlopen", lambda req, timeout=None: _Resp(b"[]"))

    hit, reason = pm._kline_60_with_retry("000001")

    assert (hit, reason) == (None, "bad_code"), "空 K 线是代码的问题，不是次新股"
    assert len(calls) == 1, "空 K 线不该退避重试"
    assert "empty klines" in capsys.readouterr().err
