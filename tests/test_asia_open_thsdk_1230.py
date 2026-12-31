# -*- coding: utf-8 -*-
"""2026-12-30 C2：亚太开盘日经/韩国首选 thsdk（新浪报价日期旁证），东财降为第二源。

口径：thsdk 快照不带报价日期，只有新浪 session_days 也报今天才收；旁证缺失
或不是今天整源跳过；主源失败或未放行时按东财 → 新浪降级；thsdk 只在第 1 次
尝试调用（慢 SDK 不拖长兜底链）。
"""
from __future__ import annotations

import asyncio

from src.processing import asia_open

TODAY = "2026-12-30"


def _snapshot():
    return [
        {
            "ths_code": "UFIIN225",
            "code": "N225",
            "name": "东京日经225指数",
            "price": 60962.84,
            "open": 60564.52,
            "previous_close": 60755.81,
        },
        {
            "ths_code": "UFIIKS11",
            "code": "KS11",
            "name": "韩国综合指数",
            "price": 5154.88,
            "open": 5160.62,
            "previous_close": 5238.44,
        },
        {
            "ths_code": "UFIIHSZS",
            "code": "HSZS",
            "name": "香港恒生指数",
            "price": 22734.16,
            "open": 22425.24,
            "previous_close": 22496.09,
        },
    ]


def _quiet_sources(monkeypatch, today_days):
    async def fake_sina_days(client):
        return today_days

    async def empty_twse(client, today):
        return [], False

    async def empty_hk(client, today):
        return [], []

    monkeypatch.setattr(asia_open, "_sina_session_days", fake_sina_days)
    monkeypatch.setattr(asia_open, "_from_twse", empty_twse)
    monkeypatch.setattr(asia_open, "_from_sina_hk", empty_hk)
    monkeypatch.setattr(asia_open, "_save_closed", lambda *a, **k: None)


def test_thsdk_rows_require_sina_session_day_today(monkeypatch):
    monkeypatch.setattr(asia_open, "_thsdk_snapshot", _snapshot)
    days = {"日经225": TODAY, "韩国KOSPI": "2026-12-29"}
    rows = asyncio.run(asia_open._from_thsdk(None, TODAY, days))
    assert [r["name"] for r in rows] == ["日经225"]
    assert rows[0]["last"] == 60564.52
    assert rows[0]["pct"] == (60564.52 / 60755.81 - 1) * 100
    assert rows[0]["mode"] == "open"


def test_thsdk_without_corroboration_skips_snapshot(monkeypatch):
    called = []

    def snap():
        called.append(1)
        return _snapshot()

    monkeypatch.setattr(asia_open, "_thsdk_snapshot", snap)
    assert asyncio.run(asia_open._from_thsdk(None, TODAY, {})) == []
    assert called == []


def test_fetch_prefers_thsdk_over_eastmoney(monkeypatch):
    calls = {"eastmoney": 0}

    async def fake_em(client, today, session_days=None):
        calls["eastmoney"] += 1
        return [{"name": "日经225", "last": 1.0, "pct": 0.0, "mode": "open"}]

    monkeypatch.setattr(asia_open, "_thsdk_snapshot", _snapshot)
    monkeypatch.setattr(asia_open, "_from_eastmoney", fake_em)
    _quiet_sources(monkeypatch, {"日经225": TODAY, "韩国KOSPI": TODAY})
    out = asyncio.run(asia_open.fetch_asia_open(today=TODAY))
    assert [r["name"] for r in out["rows"]] == ["日经225", "韩国KOSPI"]
    assert calls["eastmoney"] == 0


def test_thsdk_failure_falls_back_to_eastmoney_and_is_tried_once(monkeypatch):
    calls = {"thsdk": 0, "eastmoney": 0}

    def snap():
        calls["thsdk"] += 1
        raise RuntimeError("thsdk down")

    async def fake_ths(client, today, session_days=None):
        calls["thsdk"] += 1
        return []

    async def fake_em(client, today, session_days=None):
        calls["eastmoney"] += 1
        if calls["eastmoney"] == 1:
            return []
        return [{"name": "日经225", "last": 60564.52, "pct": -0.31, "mode": "open"}]

    async def empty_sina(client, today, session_days=None):
        return []

    monkeypatch.setattr(asia_open, "_thsdk_snapshot", snap)
    monkeypatch.setattr(asia_open, "_from_thsdk", fake_ths)
    monkeypatch.setattr(asia_open, "_from_eastmoney", fake_em)
    monkeypatch.setattr(asia_open, "_from_sina", empty_sina)
    monkeypatch.setattr(asia_open, "RETRY_SECONDS", 0)
    _quiet_sources(monkeypatch, {"日经225": TODAY, "韩国KOSPI": TODAY})
    out = asyncio.run(asia_open.fetch_asia_open(today=TODAY))
    assert out["rows"][0]["name"] == "日经225"
    # 第 1 次尝试：thsdk 一次 + 东财空；第 2 次尝试不再调 thsdk，东财拿到
    assert calls == {"thsdk": 1, "eastmoney": 2}


def test_thsdk_timeout_logs_exception_type_and_budget(monkeypatch, caplog):
    import logging

    def snap():
        raise TimeoutError("")

    monkeypatch.setattr(asia_open, "_thsdk_snapshot", snap)
    with caplog.at_level(logging.WARNING, logger=asia_open.logger.name):
        rows = asyncio.run(asia_open._from_thsdk(None, TODAY, {"日经225": TODAY}))
    assert rows == []
    assert "Asia open via thsdk failed: TimeoutError" in caplog.text
    assert "outer limit" in caplog.text and "auth 5.0s" in caplog.text and "fetch 10.0s" in caplog.text


def test_thsdk_error_logs_type_and_empty_message(monkeypatch, caplog):
    import logging

    def snap():
        raise RuntimeError("")

    monkeypatch.setattr(asia_open, "_thsdk_snapshot", snap)
    with caplog.at_level(logging.WARNING, logger=asia_open.logger.name):
        rows = asyncio.run(asia_open._from_thsdk(None, TODAY, {"日经225": TODAY}))
    assert rows == []
    assert "Asia open via thsdk failed: RuntimeError: (empty message)" in caplog.text


def test_thsdk_total_timeout_covers_auth_plus_fetch():
    assert asia_open.THSDK_TOTAL_TIMEOUT_SECONDS == (
        asia_open.THSDK_AUTH_TIMEOUT_SECONDS + asia_open.THSDK_TIMEOUT_SECONDS
    )
    assert asia_open.THSDK_TOTAL_TIMEOUT_SECONDS > asia_open.THSDK_TIMEOUT_SECONDS
