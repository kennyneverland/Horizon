# -*- coding: utf-8 -*-
"""2026-12-27 同花顺优先整改 P0 的离线单测（全部打桩，不碰网络）。"""
from __future__ import annotations

import json

import pytest

import scripts.post_market as pm
import scripts.renqi as renqi
from src.processing import opening, price_stage, session, ths_finance


# ---- A2 交易日判断 ----

def test_is_trading_day_uses_ths_calendar_and_cache(tmp_path, monkeypatch):
    cache = tmp_path / "days.json"
    monkeypatch.setattr(ths_finance, "trading_days", lambda s, e, timeout=20: ["20261225", "20261228"])
    assert ths_finance.is_trading_day("2026-12-28", cache_path=str(cache)) is True
    assert ths_finance.is_trading_day("2026-12-27", cache_path=str(cache)) is False
    assert json.loads(cache.read_text(encoding="utf-8"))["days"] == ["20261225", "20261228"]

    def boom(*a, **k):
        raise RuntimeError("calendar down")

    monkeypatch.setattr(ths_finance, "trading_days", boom)
    assert ths_finance.is_trading_day("2026-12-28", cache_path=str(cache)) is True
    assert ths_finance.is_trading_day("2026-12-27", cache_path=str(cache)) is False
    # 缓存不覆盖的日期：不猜
    assert ths_finance.is_trading_day("2027-03-01", cache_path=str(cache)) is None


def test_session_opened_uses_calendar_not_eastmoney(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "_calendar_probe", lambda day, timeout: True)
    assert session.opened("2026-12-28", store=tmp_path) is True
    monkeypatch.setattr(session, "_calendar_probe", lambda day, timeout: False)
    assert session.opened("2026-12-27", store=tmp_path) is False
    monkeypatch.setattr(session, "_calendar_probe", lambda day, timeout: None)
    assert session.opened("2026-12-27", store=tmp_path) is None


# ---- A1 早报池：Financial API 日期闸 ----

def test_opening_ths_finance_pool_skips_non_today(monkeypatch):
    def fail(*a, **k):
        raise AssertionError("非当日不应调用 Financial API 池")

    monkeypatch.setattr(ths_finance, "fetch_limit_up_pool", fail)
    assert opening._ths_finance_pool("zt", "20200101") is None


def test_opening_normalizes_hhmm_fbt():
    assert opening._norm_fbt("09:45") == 94500
    assert opening._norm_fbt("09:45:30") == 94530
    assert opening._norm_fbt(94500) == 94500


# ---- A3 KPI 对账 ----

def test_reconcile_kpi_reports_diffs():
    kpi = {"limit_up": 46, "zhaban": 25, "seal_rate_pct": 64.8, "lianban": 17, "max_board": 10}
    stats = {
        "limit_up_stock_count": 46,
        "open_stock_count": 25,
        "seal_rate": 0.647887323943662,
        "exact_boards": [{"board_num": 10, "stock_count": 1}, {"board_num": 2, "stock_count": 14}, {"board_num": 6, "stock_count": 2}],
    }
    rec = ths_finance.reconcile_kpi(kpi, stats)
    assert rec["consistent"] is True and rec["diff_fields"] == []
    bad = ths_finance.reconcile_kpi({**kpi, "limit_up": 40}, stats)
    assert bad["consistent"] is False and "limit_up" in bad["diff_fields"]


# ---- A4 龙虎榜 ----

def test_ths_lhb_maps_rows_and_seat_ratio(monkeypatch):
    monkeypatch.setattr(
        ths_finance,
        "fetch_dragon_tiger",
        lambda date, board_type="all": {
            "stock_items": [
                {"ticker": "000001", "name": "甲", "change": 0.1, "net_value": 2e8, "limit_reason": "r", "range_days": 1},
                {"ticker": "000001", "name": "甲", "change": 0.1, "net_value": 1e8, "limit_reason": "r", "range_days": 3},
                {"ticker": "600000", "name": "乙", "change": -0.05, "net_value": 1e7, "limit_reason": "r2", "range_days": 1},
            ]
        },
    )
    monkeypatch.setattr(
        ths_finance,
        "fetch_lhb_institution",
        lambda code, date, range_days=None: [
            {
                "range_days": 1,
                "buy_departments": [{"name": "机构专用", "department_id": "THS59"}, {"name": "某营业部", "department_id": "T1"}],
                "sell_departments": [{"name": "机构专用", "department_id": "THS59"}],
            }
        ],
    )
    errors: list = []
    out = pm._ths_lhb("2026-12-25", errors)
    assert out["source"] == "ths_finance" and len(out["items"]) == 2
    first = out["items"][0]
    assert first["code"] == "000001" and first["net"] == "+2.00 亿"
    assert first["range_days"] == 1
    assert first["seat_org_ratio"] == "66.7%" and first["seat_org_count"] == 2 and first["seat_total"] == 3
    assert errors == []


# ---- A6 代码搜索 ----

def test_resolve_codes_exact_match_and_ambiguous(monkeypatch):
    import scripts.build_theme_pool as btp

    rows = {
        "贵州茅台": [{"ticker": "600519", "name": "贵州茅台", "exchange": "SH", "asset_type": "a-share"}],
        "同名": [
            {"ticker": "600001", "name": "同名", "exchange": "SH", "asset_type": "a-share"},
            {"ticker": "000001", "name": "同名", "exchange": "SZ", "asset_type": "a-share"},
        ],
        "近似": [{"ticker": "600002", "name": "近似科技", "exchange": "SH", "asset_type": "a-share"}],
    }
    monkeypatch.setattr(ths_finance, "fetch_ticker_search", lambda q, **k: rows.get(q, []))
    out = btp.resolve_codes(["贵州茅台", "同名", "近似"])
    assert out == {"贵州茅台": {"name": "贵州茅台", "code": "600519"}}


# ---- B3 人气榜补价 ----

def test_renqi_em_quotes_uses_ths_snapshot(monkeypatch):
    monkeypatch.setattr(ths_finance, "fetch_snapshot", lambda codes: {"000001": {"price_change_ratio_pct": 1.23}})
    monkeypatch.setattr(ths_finance, "fetch_ticker_search", lambda q, **k: [{"ticker": "000001", "name": "平安银行"}])
    em = {"000001": {"rank": 3, "market": "SZ"}}
    out = renqi.em_quotes(em)
    assert out["000001"] == {"name": "平安银行", "pct": "+1.23%"}


# ---- C1 K 线层级 ----

def test_price_stage_ths_layer_before_eastmoney(monkeypatch):
    monkeypatch.setattr(price_stage, "_bars_tencent", lambda code: ([], [], "net_error"))
    monkeypatch.setattr(price_stage, "_bars_ths_finance", lambda code: (["20260101"], [10.0], "ok"))
    monkeypatch.setattr(price_stage, "_bars_em", lambda code: (_ for _ in ()).throw(AssertionError("不该走东财")))
    dates, closes, reason = price_stage._fetch_bars("600519")
    assert reason == "ok" and closes == [10.0]


# ---- B2/A5 去东财 ----

def test_attach_board_flow_falls_back_to_ths_not_eastmoney(monkeypatch):
    from datetime import datetime, timedelta, timezone

    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    monkeypatch.setattr(pm, "fetch_board_flow", lambda: (_ for _ in ()).throw(RuntimeError("lianban down")))
    monkeypatch.setattr(pm.eastmoney, "board_flow", lambda: (_ for _ in ()).throw(AssertionError("不该调东财")))
    monkeypatch.setattr(
        pm,
        "_ths_board_flow",
        lambda: {"source": "ths", "industry": [{"name": "电子", "net": 1.0}], "concept": [], "missing_fields": ["net_5d"]},
    )
    payload = {"extra": {}, "errors": []}
    pm._attach_board_flow(payload, today)
    assert payload["extra"]["board_flow"]["source"] == "ths"
    assert any("lianban board_flow" in x for x in payload["errors"])


def test_strength_note_has_no_eastmoney_source():
    assert "东财" not in pm._STRENGTH_SOURCE_NOTE
