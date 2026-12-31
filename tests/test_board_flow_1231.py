# -*- coding: utf-8 -*-
"""2026-12-31：板块（概念/行业）主力净额晚报落盘 + 早报改读前日落盘自算前日/前5日主力净额。"""
import json
import sys

from src.processing import next_day, opening, ths_stock_metrics as sm
import scripts.post_market as pm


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
        return self._concept

    def industry_block_quotes(self, limit=500, timeout=None):
        return self._industry


def test_fetch_board_main_force_with_code(monkeypatch):
    monkeypatch.setitem(sys.modules, "thsdk", _FakeThs(
        [_Row({"name": "机器人概念", "main_force_net_inflow": 123000000, "change_percent": 1.5,
               "ths_code": "URFI885942"})],
        [_Row({"name": "银行", "main_force_net_inflow": -50000000, "change_percent": -0.2,
               "ths_code": "URFI881155"})],
    ))
    out = sm.fetch_board_main_force(date="2026-12-31", with_code=True)
    assert out["concept"]["机器人概念"] == {"net": 1.23, "pct": 1.5, "code": "URFI885942"}
    assert out["industry"]["银行"]["code"] == "URFI881155"


def test_save_board_flow_ths_d5_strict_window(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "_flow_trading_window", lambda date, root="data": [
        "2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29", "2026-12-30",
    ])
    base = tmp_path / "board_flow"
    base.mkdir()
    for i, d in enumerate(["2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29"]):
        doc = {"date": d, "source": "ths", "concept": {}, "industry": {}}
        if d != "2026-12-29":  # 缺 12-29：机器人概念 5 日窗口不齐 -> None
            doc["concept"]["机器人概念"] = {"y_net": 1.0, "pct": 0.5, "ths_code": "U1", "d5_net": None}
        doc["concept"]["半导体"] = {"y_net": 2.0, "pct": 0.5, "ths_code": "U2", "d5_net": None}
        (base / f"{d}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    sm.save_board_flow_ths(str(tmp_path), "2026-12-30", {
        "concept": {
            "机器人概念": {"net": 3.0, "pct": 1.2, "code": "U1"},
            "半导体": {"net": 4.0, "pct": 2.0, "code": "U2"},
        },
        "industry": {"软件开发": {"net": -1.5, "pct": -0.3, "code": "U3"}},
    })
    doc = json.loads((base / "2026-12-30.json").read_text(encoding="utf-8"))
    assert doc["source"] == "ths" and doc["d5_window"][-1] == "2026-12-30"
    assert doc["concept"]["机器人概念"]["y_net"] == 3.0
    assert doc["concept"]["机器人概念"]["d5_net"] is None
    assert doc["concept"]["半导体"]["d5_net"] == 12.0
    assert doc["industry"]["软件开发"]["d5_net"] is None
    assert doc["industry"]["软件开发"]["ths_code"] == "U3"


def test_board_flow_metrics_lookup():
    doc = {
        "source": "ths",
        "concept": {"机器人概念": {"y_net": 3.2, "pct": 1.0, "d5_net": 8.5}},
        "industry": {"软件开发": {"y_net": -1.5, "pct": -0.3, "d5_net": None}},
    }
    m = sm.board_flow_metrics(doc, "机器人概念")
    assert m["main_force_net"] == 3.2 and m["main_force_net_5d"] == 8.5
    m2 = sm.board_flow_metrics(doc, "软件开发")
    assert m2["main_force_net"] == -1.5 and m2["main_force_net_5d"] is None
    m3 = sm.board_flow_metrics(doc, "不存在")
    assert m3["main_force_net"] is None and m3["main_force_net_5d"] is None


def test_board_flow_post_market_writes_and_records(monkeypatch, tmp_path):
    saved = {}
    monkeypatch.setattr(pm, "_BOARD_MF_RAW", {
        "concept": {"机器人概念": {"net": 3.0, "pct": 1.2, "code": "U1"}},
        "industry": {"软件开发": {"net": -1.5, "pct": -0.3, "code": "U3"}},
    })
    monkeypatch.setattr(sm, "save_board_flow_ths", lambda root, date, data: saved.update(
        {"root": root, "date": date, "data": data}
    ))
    rec = {}
    monkeypatch.setattr(pm, "_record_board_flow", lambda date, info: rec.update(info))
    payload = {}
    pm._board_flow_post_market("2026-12-31", payload, root=str(tmp_path))
    assert saved["date"] == "2026-12-31"
    assert saved["data"]["concept"]["机器人概念"]["net"] == 3.0
    assert rec["status"] == "ok" and rec["concept_n"] == 1 and rec["industry_n"] == 1
    assert not payload.get("errors")


def test_board_flow_post_market_empty_records_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(pm, "_BOARD_MF_RAW", {})
    monkeypatch.setattr(sm, "fetch_board_main_force", lambda date=None, root=None, with_code=False: {
        "concept": {}, "industry": {},
    })
    monkeypatch.setattr(pm, "_record_board_flow", lambda date, info: None)
    payload = {}
    pm._board_flow_post_market("2026-12-31", payload, root=str(tmp_path))
    assert any("board_flow: 未落盘" in e for e in payload["errors"])


def test_opening_full_concepts_keeps_5d():
    rows = opening._full_concepts(
        [{"n": "机器人概念", "p": 1.2, "main_force_net": 3.2, "main_force_net_5d": 8.5}],
        [], [],
    )
    assert rows[0]["main_force_net"] == 3.2
    assert rows[0]["main_force_net_5d"] == 8.5


def test_morning_watch_renders_prev_day_and_5d():
    snapshot = {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [{"n": "承接题材", "p": 1.2, "main_force_net": 3.2, "main_force_net_5d": 8.5}],
            "top": [{"n": "承接题材", "p": 1.2, "lu": 3, "lb": 1}],
        },
    }
    result = {"rows": [{
        "theme": "承接题材", "bucket": "主线", "signal": "", "stocks": ["甲"], "roles": [""],
        "tags": [""], "limit_up": [0], "positions": [{}], "early": "", "early_names": [],
        "blocked_count": 0, "matched": [], "stories": 0,
    }], "source_date": "2026-12-30"}
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(next_day, "_watch_concept_members", lambda: {})
    try:
        out = next_day.render_morning_watch(result, snapshot)
    finally:
        mp.undo()
    assert "前日主力净额 +3.20 亿" in out
    assert "前5日主力净额 +8.50 亿" in out
    assert "资金净额（" not in out
