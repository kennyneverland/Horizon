# -*- coding: utf-8 -*-
"""2026-12-29：同花顺瞬时网络错误重试、主力净额超时不再重复等、stock_flow 重试一次。"""
import io
import json
import logging
import sys
import urllib.error
import urllib.request

from src.processing import ths_finance
from src.processing import ths_stock_metrics as sm



class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_open_json_retries_transient_then_succeeds(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.URLError(OSError("handshake timed out"))
        return _Resp({"code": 0, "data": {"item": []}})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(ths_finance.time, "sleep", lambda s: None)
    doc = ths_finance._open_json(urllib.request.Request("https://example.test/x"), 5.0)
    assert doc["code"] == 0
    assert len(calls) == 2


def test_open_json_does_not_retry_4xx(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(ths_finance.time, "sleep", lambda s: None)
    try:
        ths_finance._open_json(urllib.request.Request("https://example.test/x"), 5.0)
        raise AssertionError("应抛出 403")
    except urllib.error.HTTPError as exc:
        assert exc.code == 403
    assert len(calls) == 1


def test_limit_up_pool_recovers_after_one_transient_failure(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise urllib.error.URLError(OSError("ssl handshake timed out"))
        return _Resp({"code": 0, "data": {"item": [{"ticker": "600000.SH", "name": "浦发银行"}],
                                            "pagination": {"pages": 1}}})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(ths_finance.time, "sleep", lambda s: None)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "k")
    rows = ths_finance.fetch_limit_up_pool("2026-12-29")
    assert [r["c"] for r in rows] == ["600000"]
    assert len(calls) == 2


class _CountThs:
    def __init__(self):
        self.calls = []

    def auth(self):
        return True

    def concept_block_quotes(self, limit=500):
        self.calls.append(limit)
        import time as _t
        _t.sleep(0.2)
        return []

    def industry_block_quotes(self, limit=500):
        self.calls.append(limit)
        return []


def test_main_force_timeout_does_not_retry_with_small_limit(monkeypatch, caplog):
    fake = _CountThs()
    monkeypatch.setattr(sm, "_THS_BOARD_TIMEOUT", 0.05)
    monkeypatch.setitem(sys.modules, "thsdk", fake)
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force()
    assert out == {"concept": {}, "industry": {}}
    assert fake.calls == [500, 500]  # 概念、行业各只等一次，不再用 limit=100 再等
    assert "concept 接口超时" in caplog.text


class _Row:
    def __init__(self, d):
        self._d = d

    def to_dict(self):
        return self._d


class _FlowThs:
    def __init__(self):
        self.calls = 0

    def auth(self):
        return True

    def all_a_share_quotes(self, offset=0, limit=6000, timeout=60):
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError("request timed out")
        return [_Row({"code": "600000", "main_force_net_inflow": 200000000})]


class _HtmlResp:
    def __init__(self, body):
        self._b = body.encode("gbk")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _block_html(prefix):
    cells = "".join(
        f"<tr><td>1</td><td>{prefix}{i}</td><td>0</td><td>1.00%</td><td>0</td><td>0</td><td>1.00</td><td>0</td></tr>"
        for i in range(50)
    )
    return f"<table>{cells}</table>"


def test_ths_block_all_retries_failed_page_once(monkeypatch, capsys):
    import scripts.post_market as pm

    calls = []

    def fake_urlopen(req, timeout=0):
        page = int(req.full_url.split("/page/")[1].split("/")[0])
        calls.append(page)
        if page == 2 and calls.count(2) == 1:
            raise OSError("_ssl.c:994: The handshake operation timed out")
        return _HtmlResp(_block_html(f"p{page}_"))

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(pm.time, "sleep", lambda s: None)
    rows = pm._ths_block_all("gnzjl", pages=3)
    assert len(rows) == 150
    assert calls == [1, 2, 2, 3]
    assert "重试一次" in capsys.readouterr().err


def test_ths_block_all_stops_when_retry_also_fails(monkeypatch, capsys):
    import scripts.post_market as pm

    calls = []

    def fake_urlopen(req, timeout=0):
        page = int(req.full_url.split("/page/")[1].split("/")[0])
        calls.append(page)
        if page == 2:
            raise OSError("_ssl.c:994: The handshake operation timed out")
        return _HtmlResp(_block_html(f"p{page}_"))

    monkeypatch.setattr(pm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(pm.time, "sleep", lambda s: None)
    rows = pm._ths_block_all("gnzjl", pages=3)
    assert len(rows) == 50
    assert calls == [1, 2, 2]
    err = capsys.readouterr().err
    assert "重试仍失败" in err and "50 个板块 1 页" in err


def test_stock_flow_ths_retries_once(monkeypatch, tmp_path):
    (tmp_path / "stock_codes.json").write_text(
        json.dumps({"rows": {"1": {"code": "600000"}}}), encoding="utf-8"
    )
    fake = _FlowThs()
    monkeypatch.setitem(sys.modules, "thsdk", fake)
    monkeypatch.setattr(sm.time, "sleep", lambda s: None)
    rows = sm.fetch_stock_flow_ths(str(tmp_path))
    assert rows == {"600000": {"y_net": 2.0}}
    # 2026-12-29 夜改两批 3000×2：第一批首次超时、重试成功（2 次），第二批 1 次成功，共 3 次
    assert fake.calls == 3
