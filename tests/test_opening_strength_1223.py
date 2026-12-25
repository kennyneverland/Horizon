# -*- coding: utf-8 -*-
"""2026-12-22 早盘强度审计 P0-3 评分明细 + P2 同质度落盘（自 12-23 早报起生效）。"""

import json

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


def test_factors_missing_is_none_not_zero():
    r = next_day._watch_strength({"limit_up": None, "lb": None, "pct": None, "net": None, "main_force_net": None})
    assert r["factors"] == {"limit_up": None, "lb": None, "pct": None, "net": None}
    assert r["score"] == 0 and r["grade"] == "弱"

    full = next_day._watch_strength({"limit_up": 5, "lb": 2, "pct": 3.5, "net": 99.0, "main_force_net": 2.0})
    assert full["factors"] == {"limit_up": 3, "lb": 1, "pct": 2, "net": 1}
    assert full["score"] == 7 and full["grade"] == "强"

    # 有值但得 0 分（0 家 / 涨幅不足 / 净额 0）记 0，与缺失 None 分开
    zero = next_day._watch_strength({"limit_up": 0, "lb": 1, "pct": 0.5, "net": 99.0, "main_force_net": 0})
    assert zero["factors"] == {"limit_up": 0, "lb": 0, "pct": 0, "net": 0}
    assert zero["score"] == 0 and zero["grade"] == "弱"

    # 涨停缺失时最高只给「中」，因子明细仍可解释
    no_lu = next_day._watch_strength({"limit_up": None, "lb": 0, "pct": 3.2, "net": 99.0, "main_force_net": 1.0})
    assert no_lu["factors"]["limit_up"] is None
    assert no_lu["score"] == 3 and no_lu["grade"] == "中"


def test_detail_ranks_all_candidates_and_matches_items(monkeypatch):
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: {})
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
                {"n": "新5", "p": 3.1, "f": 5.0, "main_force_net": 5.0},
                {"n": "新6", "p": 3.1, "f": 5.0, "main_force_net": 5.0},
            ],
            "top": [
                {"n": f"新{i}", "p": 3.1, "lu": 3, "lb": 0} for i in range(1, 7)
            ],
        },
    }
    items = next_day.watch_strength_items({"rows": rows}, snapshot, limit=5)
    detail = next_day.watch_strength_detail({"rows": rows}, snapshot, limit=5)
    assert detail["candidate_count"] == 7 and detail["selected_count"] == 5
    assert [c["theme"] for c in detail["candidates"][:5]] == [it["theme"] for it in items]
    assert [c["rank"] for c in detail["candidates"]] == list(range(1, 8))
    assert [c["selected"] for c in detail["candidates"]] == [True] * 5 + [False] * 2
    for c in detail["candidates"]:
        ints = [v for v in c["factors"].values() if isinstance(v, int)]
        assert c["score"] == sum(ints)
        assert c["grade"] == next_day._watch_strength(c)["grade"]
    assert detail["candidates"][-1]["tag"] == "承接"


def test_homogeneity_overlap_and_missing(monkeypatch):
    members = {
        "机器人概念": {"members": [{"code": f"00000{i}.SZ"} for i in range(1, 6)]},
        "减速器": {"members": [{"code": f"00000{i}.SZ"} for i in range(1, 5)] + [{"code": "600001.SH"}]},
        "无成员概念": {"members": []},
    }
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: members)
    items = [
        {"board": "机器人概念", "theme": "机器人概念"},
        {"board": "减速器", "theme": "减速器"},
        {"board": "无成员概念", "theme": "无成员概念"},
    ]
    h = next_day._watch_homogeneity(items)
    assert h["members_available"] is True
    assert h["missing"] == ["无成员概念"]
    assert len(h["pairs"]) == 1
    assert h["pairs"][0]["shared"] == 4 and h["pairs"][0]["overlap"] == 0.8
    assert h["max_overlap"] == 0.8 and h["high_overlap_pairs"] == 1


def test_homogeneity_no_members_is_none(monkeypatch):
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: {})
    h = next_day._watch_homogeneity([{"board": "A", "theme": "A"}, {"board": "B", "theme": "B"}])
    assert h["members_available"] is False
    assert h["pairs"] == [] and h["max_overlap"] is None and h["high_overlap_pairs"] == 0
    assert h["missing"] == ["A", "B"]


def test_dump_writes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: {})
    rows = [_row("承接题材")]
    snapshot = {
        "today": {"sealed_open_rows": []},
        "concepts": {"boards": [{"n": "承接题材", "p": 2.0, "f": 1.0, "main_force_net": 1.0}], "top": []},
    }
    detail = next_day.watch_strength_detail({"rows": rows}, snapshot, limit=5)
    path = next_day.dump_watch_strength("2026-12-23", detail, root=tmp_path)
    assert path is not None and path.name == "20261223_strength.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["date"] == "2026-12-23"
    assert doc["source"] == "next_day.watch_strength_detail"
    c = doc["candidates"][0]
    assert c["theme"] == "承接题材" and c["rank"] == 1 and c["selected"] is True
    assert c["factors"] == {"limit_up": None, "lb": None, "pct": 1, "net": 1}
    assert c["score"] == 2 and c["grade"] == "弱"
    assert doc["homogeneity"]["members_available"] is False
    assert next_day.dump_watch_strength("", detail, root=tmp_path) is None
