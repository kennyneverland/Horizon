# -*- coding: utf-8 -*-
from src.processing import failure_stats as f


def test_streak_warning(tmp_path):
    p = tmp_path / "stats.json"
    assert f.record_and_check("2026-12-18", ["lianban: timeout"], p) == []
    assert f.record_and_check("2026-12-19", ["lianban: 429"], p) == []
    w = f.record_and_check("2026-12-20", ["lianban: empty"], p)
    assert w == ["SOURCE_FAIL lianban 连续 3 日"]
    assert f.record_and_check("2026-12-21", [], p) == []
