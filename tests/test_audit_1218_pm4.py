# -*- coding: utf-8 -*-
"""12-18 晚报审计 P1/P2（三）：断档线不进强度表、行业指数来源标注、全角名比对（12-19）。"""
from __future__ import annotations

import scripts.lianban_extra as le
import scripts.post_market as pm


def test_strength_excludes_faded_lines(monkeypatch):
    boards = [
        {"name": "机器人概念", "pct": 1.2, "net": 1.0},
        {"name": "光伏概念", "pct": -2.0, "net": -1.0},
    ]
    monkeypatch.setattr(
        pm, "_ths_block_all", lambda kind="gnzjl", pages=0: boards if kind == "gnzjl" else []
    )
    payload = {
        "date": "2026-12-21",
        "matrix": {"lines": [
            {"line": "机器人概念", "today": 6, "prev": 4},
            {"line": "光伏概念", "today": 0, "prev": 5},
        ]},
        "extra": {},
    }
    rows = pm._concept_strength(payload)
    names = [r["name"] for r in rows]
    assert names == ["机器人概念"]
    assert payload["extra"]["strength_meta"]["total"] == 1


def test_strength_note_names_industry_rows(monkeypatch):
    def _all(kind="gnzjl", pages=0):
        if kind == "gnzjl":
            return [{"name": "白酒", "pct": 1.0, "net": 0.0}]
        if kind == "hyzjl":
            return [{"name": "食品饮料", "pct": 0.5, "net": 0.0}]
        return []

    monkeypatch.setattr(pm, "_ths_block_all", _all)
    payload = {
        "date": "2026-12-21",
        "matrix": {"lines": [
            {"line": "白酒", "today": 3, "prev": 1},
            {"line": "食品饮料", "today": 2, "prev": 1},
        ]},
        "extra": {},
    }
    rows = pm._concept_strength(payload)
    by_name = {r["name"]: r for r in rows}
    assert by_name["白酒"]["src"] == "同花顺全量"
    assert by_name["食品饮料"]["src"] == "行业"
    payload["extra"]["strength_em"] = rows
    note = " ".join(pm._strength_note(payload))
    assert "行业指数（非概念指数）：食品饮料" in note
    hint = le._strength_hint(payload, rows)
    assert "行业指数（非概念）：食品饮料" in hint
    lines = pm._strength_lines(payload)
    assert any("食品饮料 +0.5%" in x for x in lines)


def test_stock_name_key_folds_fullwidth():
    assert pm._stock_name_key("粤宏远Ａ") == pm._stock_name_key("粤宏远A")
    assert pm._stock_name_key(" 粤宏远Ａ ") == "粤宏远A"
    assert pm._stock_name_key("兆威机电") == "兆威机电"
