# -*- coding: utf-8 -*-
"""第 14 项：theme_aliases 写方（2026-12-24）。"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _mod():
    p = Path(__file__).resolve().parent.parent / "scripts" / "build_theme_aliases.py"
    spec = importlib.util.spec_from_file_location("build_theme_aliases", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_keeps_manual_overlay_and_adds_generated_groups():
    m = _mod()
    existing = {
        "version": 1,
        "note": "hand overlay",
        "groups": [{"w": 1.0, "themes": ["算力概念"], "terms": ["ai compute"]}],
    }
    # 两个题材成员完全重合 -> 应被自举；另加一个不重合的题材
    members = {
        "题材A": {"000001", "000002", "000003", "000004", "000005"},
        "题材A别名": {"000001", "000002", "000003", "000004", "000005"},
        "题材B": {"600001", "600002"},
    }
    doc = m.build_document(existing, members, "2026-12-24T23:50:00+08:00")
    assert doc["groups"][0]["terms"] == ["ai compute"]
    auto = [g for g in doc["groups"] if g.get("source") == "auto"]
    manual = [g for g in doc["groups"] if g.get("source") == "manual"]
    assert any("题材A别名" in g["terms"] for g in auto)
    assert manual, "显式条目（MANUAL）应写入"
    assert doc["generated"]["kept_manual_overlay_groups"] == 1


def test_idempotent_rerun_does_not_duplicate_groups():
    m = _mod()
    members = {
        "题材A": {"000001", "000002", "000003", "000004", "000005"},
        "题材A别名": {"000001", "000002", "000003", "000004", "000005"},
    }
    d1 = m.build_document({}, members, "t1")
    d2 = m.build_document(d1, members, "t2")
    assert [g for g in d1["groups"]] == [g for g in d2["groups"]]


def test_reader_shape_compatible():
    """读方 ashare_themes._load_alias_overlay 只认 groups 里的 w / themes / terms。"""
    m = _mod()
    members = {
        "题材A": {"000001", "000002", "000003", "000004", "000005"},
        "题材A别名": {"000001", "000002", "000003", "000004", "000005"},
    }
    doc = m.build_document({}, members, "t")
    for g in doc["groups"]:
        assert set(["w", "themes", "terms"]).issubset(g.keys())
        assert isinstance(g["themes"], list) and isinstance(g["terms"], list)
        assert g["w"] > 0
