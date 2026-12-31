# -*- coding: utf-8 -*-
"""2027-01-01：板块主力净额等待预算对齐 stock_flow（60s/类、130s 总），并把耗时行数写进状态文件留痕。"""
import importlib.util
import json
import logging
import sys
import time
from pathlib import Path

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

    def concept_block_quotes(self, limit=500, timeout=None):
        if isinstance(self._concept, Exception):
            raise self._concept
        return self._concept

    def industry_block_quotes(self, limit=500, timeout=None):
        if isinstance(self._industry, Exception):
            raise self._industry
        return self._industry


def test_budget_constants_match_stock_flow_scale():
    assert sm._THS_BOARD_CALL_TIMEOUT >= 60.0
    assert sm._THS_BOARD_TIMEOUT >= sm._THS_BOARD_CALL_TIMEOUT * 2


def test_fetch_records_detail_in_state_file(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "thsdk", _FakeThs(
        [_Row({"name": "机器人概念", "main_force_net_inflow": 100000000})],
        [_Row({"name": "银行", "main_force_net_inflow": 200000000})],
    ))
    out = sm.fetch_board_main_force(date="2026-12-30", root=str(tmp_path))
    assert out["concept"]["机器人概念"]["net"] == 1.0 and out["industry"]["银行"]["net"] == 2.0
    state = json.loads((tmp_path / "ths_main_force_state.json").read_text(encoding="utf-8"))
    assert state["last_result"] == "ok"
    detail = state["last_detail"]
    assert detail["auth"]["ok"] is True
    assert detail["concept"]["ok"] is True and detail["concept"]["rows"] == 1
    assert detail["industry"]["ok"] is True and detail["industry"]["rows"] == 1
    assert isinstance(detail["concept"]["elapsed_s"], float)
    assert detail["concept_rows"] == 1 and detail["industry_rows"] == 1
    assert sm.LAST_BOARD_FORCE_DETAIL.get("concept_rows") == 1


class _SlowConceptThs(_FakeThs):
    def concept_block_quotes(self, limit=500, timeout=None):
        time.sleep(0.3)
        return [_Row({"name": "机器人概念", "main_force_net_inflow": 100000000})]


def test_timeout_records_detail_and_keeps_other_kind(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(sm, "_THS_BOARD_TIMEOUT", 0.05)
    monkeypatch.setitem(sys.modules, "thsdk", _SlowConceptThs(
        [], [_Row({"name": "银行", "main_force_net_inflow": 200000000})]
    ))
    with caplog.at_level(logging.WARNING):
        out = sm.fetch_board_main_force(date="2026-12-30", root=str(tmp_path))
    assert out["concept"] == {} and out["industry"]["银行"]["net"] == 2.0
    assert "concept 接口超时" in caplog.text
    state = json.loads((tmp_path / "ths_main_force_state.json").read_text(encoding="utf-8"))
    assert state["last_detail"]["concept"]["ok"] is False
    assert state["last_detail"]["concept"]["rows"] == 0
    assert state["last_detail"]["industry"]["ok"] is True


def _load_post_market():
    spec = importlib.util.spec_from_file_location("post_market", ROOT / "scripts" / "post_market.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_post_market_prints_main_force_timing(monkeypatch, capsys):
    pm = _load_post_market()
    monkeypatch.setattr(sm, "fetch_board_main_force", lambda with_code=True: {"concept": {}, "industry": {}})
    monkeypatch.setattr(sm, "LAST_BOARD_FORCE_DETAIL", {
        "auth": {"ok": True, "elapsed_s": 0.33},
        "concept": {"rows": 390, "elapsed_s": 0.37, "ok": True},
        "industry": {"rows": 90, "elapsed_s": 0.32, "ok": True},
        "concept_rows": 390, "industry_rows": 90,
    }, raising=False)
    pm._ths_main_force_maps()
    out = capsys.readouterr().out
    assert "main_force: 概念 390 行 / 行业 90 行" in out
    assert "认证 0.33s，概念 0.37s，行业 0.32s" in out
