# -*- coding: utf-8 -*-
"""2026-12-22 审计 P0：09:50 全量概念快照（含涨停数来源）+ 封板股概念归属。"""
from src.processing import opening


def test_full_concepts_sources(monkeypatch):
    monkeypatch.setattr(
        opening, "_member_table",
        lambda: {"减速器": {"members": [{"code": "000001"}, {"code": "000002"}]}},
    )
    rows = [
        {"n": "机器人概念", "p": 0.84, "f": 6.01},
        {"n": "减速器", "p": 2.71, "f": 18.61},
        {"n": "无成员概念", "p": 0.1, "f": None},
    ]
    top = [{"n": "机器人概念", "p": 0.84, "lu": 10, "lb": 3}]
    sealed = [{"c": "000001", "n": "A", "lbc": 2}, {"c": "000002", "n": "B", "lbc": 1}]
    out = {r["n"]: r for r in opening._full_concepts(rows, top, sealed)}
    assert out["机器人概念"]["lu"] == 10 and out["机器人概念"]["lu_source"] == "block_top"
    assert out["减速器"]["lu"] == 2 and out["减速器"]["lb"] == 1 and out["减速器"]["lu_source"] == "members"
    assert out["无成员概念"]["lu"] is None and out["无成员概念"]["lu_source"] == "missing"


def test_full_concepts_no_sealed_pool_marks_missing(monkeypatch):
    monkeypatch.setattr(opening, "_member_table", lambda: {"减速器": {"members": [{"code": "000001"}]}})
    out = opening._full_concepts([{"n": "减速器", "p": 1.0, "f": 0.0}], [], None)
    assert out[0]["lu"] is None and out[0]["lu_source"] == "missing"


def test_sealed_rows_get_concepts(monkeypatch):
    monkeypatch.setattr(opening, "_member_table", lambda: {"减速器": {"members": [{"code": "000001"}]}})
    rows = [{"c": "000001", "n": "A", "lbc": 2}, {"c": "999999", "n": "B", "lbc": 1}]
    opening._sealed_with_concepts(rows)
    assert rows[0]["concepts"] == ["减速器"] and rows[1]["concepts"] == []
