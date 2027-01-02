# -*- coding: utf-8 -*-
"""2027-01-02 审计报告修复回归：被引新闻字段、审计样本 hot 字段、分板块漏斗/噪声/热点覆盖。"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def _mod(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _wj(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def test_focus_themes_cited_reads_text_field():
    ft = _mod("focus_themes_audit_mod", "scripts/focus_themes.py")
    payload = {"catalysts": {"items": [{"time": "10:30", "text": "国常会部署算力基础设施建设", "source": "新浪"}]}}
    doc = ft.build("2027-01-04", {"focus": {"主线": [{"theme": "数字经济"}]}}, payload)
    assert doc["cited_news"] == [{"time": "10:30", "title": "国常会部署算力基础设施建设", "source": "新浪"}]
    assert doc["counts"]["cited_news"] == 1


def test_audit_sample_carries_hot_from_analysis(tmp_path):
    mod = _mod("news_noise_audit_audit_mod", "scripts/news_noise_audit.py")
    history = {"items": [{"id": "a1", "title": "工信部发布数字经济方案", "profile": "china-market", "score": 7.0}]}
    analysis_index = {"a1": {"hot_theme_match": "数字经济", "hot_boost": 2.0}}
    sample = mod.collect_sample(history, ({}, {}), analysis_index)
    assert sample[0]["hot_theme_match"] == "数字经济" and sample[0]["hot_boost"] == 2.0
    items, _ = mod.build_items(sample, {1: {"verdict": "保留", "reason": "r"}}, {})
    assert items[0]["hot_theme_match"] == "数字经济" and items[0]["hot_boost"] == 2.0


def test_day_metrics_funnel_noise_and_hot_fields(tmp_path):
    mod = _mod("news_noise_audit_audit_mod2", "scripts/news_noise_audit.py")
    date = "2027-01-04"
    _wj(tmp_path / "data" / "morning_history" / ("%s.json" % date), {
        "items": [
            {"id": "r1", "title": "t1", "profile": "china-market", "hot_theme_match": "数字经济", "hot_boost": 2},
            {"id": "r2", "title": "t2", "profile": "china-market", "hot_theme_match": "数字经济", "hot_boost": 0},
        ]
    })
    rows = [
        {"id": "r1", "title": "t1", "profile": "china-market", "score": 7.0, "threshold": 6.0, "passed": True, "gated": False, "themes": [], "hot_theme_match": "数字经济", "hot_boost": 2},
        {"id": "r2", "title": "t2", "profile": "china-market", "score": 6.0, "threshold": 6.0, "passed": True, "gated": False, "themes": [], "hot_theme_match": "数字经济", "hot_boost": 0},
        {"id": "r3", "title": "t3", "profile": "china-market", "score": 8.5, "threshold": 6.0, "passed": False, "gated": True, "themes": ["数字经济"], "hot_theme_match": "数字经济", "hot_boost": 2},
    ]
    p = tmp_path / "data" / "analysis" / "20270104.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    _wj(tmp_path / "data" / "dedup_trace" / "20270104.json", {
        "passes": [{"stage": "topic_dedup", "cross_profile": False, "dropped_ids": ["r2"], "parsed": {}}]
    })
    audit_items = [
        {"profile": "china-market", "verdict": "保留"},
        {"profile": "china-market", "verdict": "噪声"},
        {"profile": "ai-app", "verdict": "保留"},
    ]
    dm = mod.collect_day_metrics(tmp_path, date, audit_items=audit_items)
    cm = dm["by_profile"]["china-market"]
    assert cm["analyzed"] == 3 and cm["passed"] == 2 and cm["deduped"] == 1 and cm["reported"] == 2
    assert cm["noise_judged"] == 2 and cm["noise"] == 1 and cm["noise_rate_pct"] == 50.0
    assert dm["by_profile"]["ai-app"]["noise_rate_pct"] == 0.0
    hot = dm["hot"]
    assert hot["hot_match"] == 3 and hot["hot_boosted"] == 2 and hot["hot_passed"] == 2
    assert hot["hot_reported"] == 2 and hot["hot_reported_noboost"] == 1
    assert hot["gated_high"] == 1 and hot["gated_high_items"][0]["id"] == "r3"
