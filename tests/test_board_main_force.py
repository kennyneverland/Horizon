# -*- coding: utf-8 -*-
"""板块主力净额：可观测性与晚报单轮只取一次。"""
import importlib.util
import json
import logging
import sys
import time
from pathlib import Path

import pytest

from src.processing import ths_stock_metrics as sm

ROOT = Path(__file__).resolve().parents[1]



class _Row:
    def __init__(self, d):
        self._d = d

    def to_dict(self):
        return self._d


class _FakeThs:
    def __init__(self, concept, industry):
        self._concept = concept
        self._industry = industry

    def auth(self):
        return True

    def concept_block_quotes(self, limit=500):
        if isinstance(self._concept, Exception):
            raise self._concept
        return self._concept

    def industry_block_quotes(self, limit=500):
        if isinstance(self._industry, Exception):
            raise self._industry
        return self._industry


def _install(monkeypatch, concept, industry):
    monkeypatch.setitem(sys.modules, "thsdk", _FakeThs(concept, industry))


def test_structure_mismatch_logs_warning(monkeypatch, caplog):
    _install(monkeypatch, [object()], [])
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force()
    assert out == {"concept": {}, "industry": {}}
    assert "无可解析主力净额" in caplog.text
    assert "返回为空" in caplog.text


def test_failure_vs_empty_logged_separately(monkeypatch, caplog):
    _install(monkeypatch, RuntimeError("boom"), [])
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force()
    assert out == {"concept": {}, "industry": {}}
    assert "接口失败" in caplog.text
    assert "返回为空" in caplog.text


def test_positive_rows_parsed(monkeypatch):
    _install(
        monkeypatch,
        [_Row({"name": "机器人概念", "main_force_net_inflow": 123000000, "change_percent": 1.5})],
        [_Row({"name": "银行", "main_force_net_inflow": -50000000})],
    )
    out = sm.fetch_board_main_force()
    assert out["concept"]["机器人概念"] == {"net": 1.23, "pct": 1.5}
    assert out["industry"]["银行"] == {"net": -0.5, "pct": None}


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_mf_cache", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_concept_strength_fetches_main_force_once(post_market, monkeypatch):
    calls = []

    def fake_block_all(kind="gnzjl", pages=9):
        if kind == "hyzjl":
            return [{"name": "乙行业", "pct": 0.8, "net": 2.0}]
        return [{"name": "甲概念", "pct": 1.2, "net": 1.0}]

    def fake_mf():
        calls.append(1)
        return {"甲概念": 1.0}, {"乙行业": 2.0}

    monkeypatch.setattr(post_market, "_ths_block_all", fake_block_all)
    monkeypatch.setattr(post_market, "_ths_main_force_maps", fake_mf)
    payload = {
        "date": "2026-12-25",
        "matrix": {"lines": [
            {"line": "甲概念", "today": 2},
            {"line": "乙行业", "today": 1},
        ]},
    }
    rows = post_market._concept_strength(payload)
    assert len(rows) == 2
    assert len(calls) == 1
    extra = payload["extra"]
    assert extra["strength_all"][0]["main_force_net"] == 1.0
    assert extra["industry_all"][0]["main_force_net"] == 2.0


class _SlowAuthThs(_FakeThs):
    def auth(self):
        time.sleep(0.3)
        return True


def test_auth_timeout_returns_empty(monkeypatch, caplog):
    monkeypatch.setattr(sm, "_THS_BOARD_TIMEOUT", 0.05)
    monkeypatch.setitem(sys.modules, "thsdk", _SlowAuthThs([], []))
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force()
    assert out == {"concept": {}, "industry": {}}
    assert "认证超时" in caplog.text


class _SlowConceptThs(_FakeThs):
    def concept_block_quotes(self, limit=500):
        time.sleep(0.3)
        return []


def test_quotes_timeout_degrades_without_blocking_other_kind(monkeypatch, caplog):
    monkeypatch.setattr(sm, "_THS_BOARD_TIMEOUT", 0.05)
    monkeypatch.setitem(sys.modules, "thsdk", _SlowConceptThs(
        [], [_Row({"name": "银行", "main_force_net_inflow": 50000000})]
    ))
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force()
    assert out["concept"] == {}
    assert out["industry"]["银行"] == {"net": 0.5, "pct": None}
    assert "concept 接口超时" in caplog.text


def test_empty_main_force_log_states_blank_not_degrade(monkeypatch, caplog):
    """2026-12-28：main_force 为空时 main_force_net 留空标源，文案不得写「降级为资金净额」。"""
    _install(monkeypatch, RuntimeError("boom"), [])
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force()
    assert out == {"concept": {}, "industry": {}}
    assert "main_force_net 留空标源" in caplog.text
    assert "页面不出资金净额列" in caplog.text
    assert "资金净额列照出" not in caplog.text
    assert "降级为资金净额" not in caplog.text


def test_strength_all_has_no_fund_net_and_records_error(post_market, monkeypatch):
    """2026-12-28：只采用主力净额；main_force 为空时落盘无资金净额列并写 errors。"""
    def fake_block_all(kind="gnzjl", pages=0):
        if kind == "hyzjl":
            return [{"name": "乙行业", "pct": 0.8, "net": 2.0}]
        return [{"name": "甲概念", "pct": 1.2, "net": 1.0}]

    monkeypatch.setattr(post_market, "_ths_block_all", fake_block_all)
    monkeypatch.setattr(post_market, "_ths_main_force_maps", lambda: ({}, {}))
    payload = {
        "date": "2026-12-25",
        "matrix": {"lines": [{"line": "甲概念", "today": 2}, {"line": "乙行业", "today": 1}]},
    }
    rows = post_market._concept_strength(payload)
    assert len(rows) == 2
    extra = payload["extra"]
    for row in extra["strength_all"] + extra["industry_all"]:
        assert "net" not in row
        assert row["main_force_net"] is None
    assert any("概念板块" in e and "main_force_net 留空" in e for e in payload["errors"])
    assert any("行业板块" in e and "main_force_net 留空" in e for e in payload["errors"])
    assert all("页面不出资金净额列" in e for e in payload["errors"] if "main_force_net" in e)


def test_concept_strength_records_errors_per_kind(post_market, monkeypatch):
    """只有概念为空、行业有值时：概念侧记 errors，行业侧不记。"""
    def fake_block_all(kind="gnzjl", pages=0):
        if kind == "hyzjl":
            return [{"name": "乙行业", "pct": 0.8}]
        return [{"name": "甲概念", "pct": 1.2}]

    monkeypatch.setattr(post_market, "_ths_block_all", fake_block_all)
    monkeypatch.setattr(post_market, "_ths_main_force_maps", lambda: ({}, {"乙行业": 2.0}))
    payload = {
        "date": "2026-12-25",
        "matrix": {"lines": [{"line": "甲概念", "today": 2}, {"line": "乙行业", "today": 1}]},
    }
    post_market._concept_strength(payload)
    errs = [e for e in payload["errors"] if "main_force_net" in e]
    assert len(errs) == 1 and "概念板块" in errs[0]
    assert payload["extra"]["strength_all"][0]["main_force_net"] is None
    assert payload["extra"]["industry_all"][0]["main_force_net"] == 2.0


class _SlowBothThs(_FakeThs):
    def concept_block_quotes(self, limit=500, timeout=None):
        time.sleep(0.25)
        return [_Row({"name": "机器人概念", "main_force_net_inflow": 100000000})]

    def industry_block_quotes(self, limit=500, timeout=None):
        time.sleep(0.25)
        return [_Row({"name": "银行", "main_force_net_inflow": 200000000})]


def test_concept_and_industry_fetched_in_parallel(monkeypatch, tmp_path):
    monkeypatch.setattr(sm, "_THS_BOARD_TIMEOUT", 0.8)
    monkeypatch.setitem(sys.modules, "thsdk", _SlowBothThs([], []))
    started = time.monotonic()
    out = sm.fetch_board_main_force(date="2026-12-30", root=str(tmp_path))
    elapsed = time.monotonic() - started
    assert out["concept"]["机器人概念"]["net"] == 1.0
    assert out["industry"]["银行"]["net"] == 2.0
    assert elapsed < 0.45  # 串行至少 0.5s


class _BoomThs(_FakeThs):
    def __init__(self, calls):
        super().__init__([], [])
        self._calls = calls

    def concept_block_quotes(self, limit=500, timeout=None):
        self._calls.append(("concept", limit))
        raise RuntimeError("boom")

    def industry_block_quotes(self, limit=500, timeout=None):
        self._calls.append(("industry", limit))
        raise RuntimeError("boom")


def test_circuit_breaker_opens_after_three_failed_days(monkeypatch, tmp_path, caplog):
    calls = []
    monkeypatch.setitem(sys.modules, "thsdk", _BoomThs(calls))
    for day in ("2026-12-30", "2026-12-31", "2027-01-04"):
        assert sm.fetch_board_main_force(date=day, root=str(tmp_path)) == {"concept": {}, "industry": {}}
    state = json.loads((tmp_path / sm.MAIN_FORCE_STATE_FILE).read_text(encoding="utf-8"))
    assert state["fail_dates"] == ["2026-12-30", "2026-12-31", "2027-01-04"]
    assert state["circuit_open_until"] == "2027-01-11"
    before = len(calls)
    with caplog.at_level(logging.WARNING):
        assert sm.fetch_board_main_force(date="2027-01-05", root=str(tmp_path)) == {"concept": {}, "industry": {}}
    assert len(calls) == before  # 熔断期内不再调用 sdk
    assert "熔断中" in caplog.text
    # 复测日再试一次，仍失败则顺延一周
    sm.fetch_board_main_force(date="2027-01-11", root=str(tmp_path))
    assert len(calls) > before
    state = json.loads((tmp_path / sm.MAIN_FORCE_STATE_FILE).read_text(encoding="utf-8"))
    assert state["circuit_open_until"] == "2027-01-18"


def test_same_day_failure_not_retried(monkeypatch, tmp_path, caplog):
    calls = []
    monkeypatch.setitem(sys.modules, "thsdk", _BoomThs(calls))
    sm.fetch_board_main_force(date="2026-12-30", root=str(tmp_path))
    first = len(calls)
    with caplog.at_level(logging.WARNING):
        sm.fetch_board_main_force(date="2026-12-30", root=str(tmp_path))
    assert len(calls) == first
    assert "今日已失败" in caplog.text


def test_success_clears_fail_streak(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "thsdk", _BoomThs([]))
    sm.fetch_board_main_force(date="2026-12-30", root=str(tmp_path))
    sm.fetch_board_main_force(date="2026-12-31", root=str(tmp_path))
    _install(monkeypatch, [_Row({"name": "机器人概念", "main_force_net_inflow": 100000000})], [])
    out = sm.fetch_board_main_force(date="2027-01-04", root=str(tmp_path))
    assert out["concept"]["机器人概念"]["net"] == 1.0
    state = json.loads((tmp_path / sm.MAIN_FORCE_STATE_FILE).read_text(encoding="utf-8"))
    assert state["fail_dates"] == []
    assert state["circuit_open_until"] == ""
    assert state["last_ok_date"] == "2027-01-04"


def test_parse_ths_block_rows_ignores_fund_net(post_market):
    html = "<table><tr><td>1</td><td>甲概念</td><td>0</td><td>1.20%</td><td>0</td><td>0</td><td>9.99</td><td>0</td></tr></table>"
    rows = post_market._parse_ths_block_rows(html)
    assert rows == [{"name": "甲概念", "pct": 1.2}]
