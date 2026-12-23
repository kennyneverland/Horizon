# -*- coding: utf-8 -*-
from src.ai.theme_picker import ThemePickItem, ThemePicker


def test_ths_concept_enters_model_candidates():
    picker = ThemePicker(None)
    rows = picker.recall("新闻提到东数西算(算力)需求增长", ["东数西算(算力)"])
    hit = [row for row in rows if row["name"] == "东数西算(算力)"]
    assert hit and hit[0].get("target") == "算力概念"


def test_ths_pick_maps_back_to_lianban_theme():
    picker = ThemePicker(None)
    picker._load_ths_candidates()
    picker._known = {"东数西算(算力)": "东数西算(算力)"}
    kept = picker._clean([ThemePickItem(name="东数西算(算力)", score=85)])
    assert kept == ["算力概念"]
