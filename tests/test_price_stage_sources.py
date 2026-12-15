"""2026-12-15 早报：腾讯主域名 501 时，先用同为前复权的备用入口。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from src.processing import price_stage


class _Resp:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *exc) -> bool:
        return False


def _tencent_rows(n: int = 70) -> bytes:
    rows = [[f"2026-01-{i:02d}", "10", str(10 + i * 0.1)] for i in range(1, n + 1)]
    return json.dumps({"data": {"sh600584": {"qfqday": rows}}}).encode()


def test_tencent_primary_501_falls_back_to_proxy(monkeypatch, caplog) -> None:
    seen: list[str] = []

    def fake(req, timeout=None):
        seen.append(req.full_url)
        if "web.ifzq.gtimg.cn" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 501, "Not Implemented", None, None)
        return _Resp(_tencent_rows())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    closes, reason = price_stage._fetch_closes_tencent("600584")

    assert reason == "ok"
    assert len(closes) == 70
    assert any("proxy.finance.qq.com" in url for url in seen)
    assert "used proxy (qfq)" in caplog.text


def test_proxy_is_tried_before_em_and_sina(monkeypatch) -> None:
    def fake(req, timeout=None):
        if "web.ifzq.gtimg.cn" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 501, "Not Implemented", None, None)
        return _Resp(_tencent_rows())

    def fail(code):
        raise AssertionError("腾讯备用入口成功时，不该再走东财/新浪")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr(price_stage, "_fetch_closes_em", fail)
    monkeypatch.setattr(price_stage, "_fetch_closes_sina", fail)

    closes, reason = price_stage._fetch_closes("600584")
    assert reason == "ok"
    assert len(closes) == 70


def test_both_tencent_hosts_fail_returns_net_error(monkeypatch) -> None:
    def fake(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 501, "Not Implemented", None, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    closes, reason = price_stage._fetch_closes_tencent("600584")
    assert (closes, reason) == ([], "net_error")
