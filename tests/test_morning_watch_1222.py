# -*- coding: utf-8 -*-
"""2026-12-22 早盘观察口径：榜外概念涨停数补源 + 新晋取消 3 席上限。"""

from src.processing import next_day


def _row(theme):
    return {
        "theme": theme,
        "bucket": "主线",
        "signal": "",
        "stocks": ["甲"],
        "roles": [""],
        "tags": [""],
        "limit_up": [0],
        "positions": [{}],
        "early": "",
        "early_names": [],
        "blocked_count": 0,
        "matched": [],
        "stories": 0,
    }


def test_board_outside_top_gets_limit_up_from_pool(monkeypatch):
    """榜外概念（如 MLOps）涨停数缺失：用 09:45 涨停池 ∩ 同花顺概念成员表补数。"""
    members = {
        "榜外概念": {
            "members": [
                {"code": "000001.SZ"},
                {"code": "000002.SZ"},
                {"code": "000003.SZ"},
                {"code": "600004.SH"},
                {"code": "600005.SH"},
            ]
        }
    }
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: members)
    snapshot = {
        "today": {
            "sealed_open_rows": [
                {"n": "甲", "c": "000001", "lbc": 1},
                {"n": "乙", "c": "000002", "lbc": 3},
                {"n": "丙", "c": "000003", "lbc": 2},
                {"n": "丁", "c": "600004", "lbc": 1},
                {"n": "戊", "c": "600005", "lbc": 1},
            ]
        },
        "concepts": {
            "boards": [{"n": "榜外概念", "p": 4.0, "f": 1.0, "main_force_net": 1.0}],
            "top": [],
        },
    }
    items = next_day.watch_strength_items({"rows": [_row("榜外概念")]}, snapshot, limit=5)
    assert len(items) == 1
    it = items[0]
    assert it["limit_up"] == 5 and it["lb"] == 2
    assert it["score"] == 7 and it["grade"] == "强"


def test_top_value_wins_and_empty_pool_does_not_fill_zero(monkeypatch):
    members = {"榜内概念": {"members": [{"code": "000001.SZ"}]}}
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: members)
    snapshot = {
        "today": {"sealed_open_rows": [{"n": "甲", "c": "000001", "lbc": 1}]},
        "concepts": {
            "boards": [{"n": "榜内概念", "p": 4.0, "f": 1.0, "main_force_net": 1.0}],
            "top": [{"n": "榜内概念", "p": 4.0, "lu": 4, "lb": 1}],
        },
    }
    it = next_day.watch_strength_items({"rows": [_row("榜内概念")]}, snapshot, limit=5)[0]
    assert it["limit_up"] == 4  # block_top 原值优先，不被补源覆盖
    # 涨停池没取到：不拿空池补 0，保持缺失并最高「中」
    empty = {"today": {"sealed_open_rows": []}, "concepts": {"boards": snapshot["concepts"]["boards"], "top": []}}
    it2 = next_day.watch_strength_items({"rows": [_row("榜内概念")]}, empty, limit=5)[0]
    assert it2["limit_up"] is None and it2["score"] == 3 and it2["grade"] == "中"


def test_fresh_has_no_three_seat_cap_and_tie_prefers_carry():
    rows = [_row("承接题材")]
    snapshot = {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [
                {"n": "承接题材", "p": -1.0, "f": -2.0, "main_force_net": -2.0},
                {"n": "新1", "p": 3.1, "f": 5.0, "main_force_net": 5.0},
                {"n": "新2", "p": 3.1, "f": 5.0, "main_force_net": 5.0},
                {"n": "新3", "p": 3.1, "f": 5.0, "main_force_net": 5.0},
                {"n": "新4", "p": 3.1, "f": 5.0, "main_force_net": 5.0},
            ],
            "top": [
                {"n": "新1", "p": 3.1, "lu": 3, "lb": 0},
                {"n": "新2", "p": 3.1, "lu": 3, "lb": 0},
                {"n": "新3", "p": 3.1, "lu": 3, "lb": 0},
                {"n": "新4", "p": 3.1, "lu": 3, "lb": 0},
            ],
        },
    }
    items = next_day.watch_strength_items({"rows": rows}, snapshot, limit=5)
    tags = [(it["theme"], it["tag"]) for it in items]
    assert len(items) == 5
    assert sum(1 for _, t in tags if t == "新晋") == 4
    assert ("承接题材", "承接") in tags
    # 同分时承接在前
    tie = {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [
                {"n": "承接题材", "p": 3.0, "f": 1.0, "main_force_net": 1.0},
                {"n": "新1", "p": 3.0, "f": 1.0, "main_force_net": 1.0},
            ],
            "top": [
                {"n": "承接题材", "p": 3.0, "lu": 3, "lb": 0},
                {"n": "新1", "p": 3.0, "lu": 3, "lb": 0},
            ],
        },
    }
    top1 = next_day.watch_strength_items({"rows": rows}, tie, limit=1)[0]
    assert top1["theme"] == "承接题材" and top1["tag"] == "承接"


def test_fresh_pct_uses_gnzjl_same_as_carry():
    """2026-12-24 Q3：新晋与承接的板块涨幅统一取 gnzjl；block_top 的 p 只在 gnzjl 未收录时兜底。"""
    snapshot = {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [{"n": "新1", "p": 2.0, "f": 1.0, "main_force_net": 1.0}],
            "top": [{"n": "新1", "p": 3.5, "lu": 3, "lb": 0}],
        },
    }
    it = next_day.watch_strength_items({"rows": [_row("承接题材")]}, snapshot, limit=5)[0]
    assert it["theme"] == "新1" and it["pct"] == 2.0
    only_top = {
        "today": {"sealed_open_rows": []},
        "concepts": {"boards": [], "top": [{"n": "新2", "p": 3.5, "lu": 3, "lb": 0}]},
    }
    it2 = next_day.watch_strength_items({"rows": [_row("承接题材")]}, only_top, limit=5)[0]
    assert it2["pct"] == 3.5
