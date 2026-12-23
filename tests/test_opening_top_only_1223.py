# -*- coding: utf-8 -*-
"""2026-12-23：concepts.all 补 block_top 独有概念（不在 gnzjl 概念表的）。"""
from src.processing import opening


def test_top_only_concepts_are_added_to_all(monkeypatch):
    monkeypatch.setattr(opening, "_member_table", lambda: {})
    rows = [{"n": "区块链", "p": -0.63, "f": 0.19}]
    top = [
        {"n": "区块链", "p": -0.63, "lu": 5, "lb": 2},
        {"n": "芯片概念", "p": -0.73, "lu": 5, "lb": 1},
        {"n": "低空经济", "p": -0.72, "lu": 4, "lb": 2},
    ]
    out = opening._full_concepts(rows, top, [])
    by = {x["n"]: x for x in out}
    assert list(by) == ["区块链", "芯片概念", "低空经济"]
    assert by["区块链"]["lu"] == 5 and by["区块链"]["lu_source"] == "block_top"
    c = by["芯片概念"]
    assert c["lu"] == 5 and c["lb"] == 1 and c["lu_source"] == "block_top"
    assert c["p"] == -0.73 and c["f"] is None
    assert by["低空经济"]["lu"] == 4 and by["低空经济"]["lu_source"] == "block_top"
