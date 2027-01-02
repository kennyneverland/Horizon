# -*- coding: utf-8 -*-
"""2027-01-02 复核 6 项残留修复回归。"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.ai.prompting.analysis import ANALYSIS_RULES, analysis_system_prompt  # noqa: E402
from src.models import ContentAnalysis  # noqa: E402
from src.processing import digest_rules as dr  # noqa: E402
from src.processing import morning_context as mc  # noqa: E402


def _mod(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_shadow_does_not_inject_prompt(monkeypatch):
    doc = {"source_date": "2026-12-31", "themes": [
        {"theme": "数字经济", "focus_bucket": "主线", "streak": 7, "is_confirmed": True}
    ]}
    monkeypatch.setenv(mc.SWITCH_ENV, "on")
    assert "数字经济" in mc.focus_prompt(doc)
    monkeypatch.setenv(mc.SWITCH_ENV, "shadow")
    assert mc.focus_prompt(doc) == ""
    monkeypatch.setenv(mc.SWITCH_ENV, "off")
    assert mc.focus_prompt(doc) == ""


def test_apply_hot_boost_whitelist_and_applied_delta():
    ca = ContentAnalysis.model_validate({
        "score": 6.5, "reason": "r", "summary": "s",
        "hot_theme_match": "数字经济", "hot_boost": 2, "hot_reason": "预算",
    })
    boosted = mc.apply_hot_boost(ca, allowed={"数字经济"})
    assert boosted.score == 7.0
    assert boosted.hot_boost == 2.0            # 模型申报值保留
    assert boosted.hot_boost_applied == 0.5    # 实际加分差
    bad = ContentAnalysis.model_validate({
        "score": 6.5, "reason": "r", "summary": "s",
        "hot_theme_match": "模型编的热点", "hot_boost": 2, "hot_reason": "x",
    })
    cleaned = mc.apply_hot_boost(bad, allowed={"数字经济"})
    assert cleaned.score == 6.5
    assert cleaned.hot_theme_match == "" and cleaned.hot_boost == 0.0
    assert cleaned.hot_boost_applied == 0.0 and cleaned.hot_reason == ""
    # 空白名单（当日无确认热点）同样清空
    assert mc.apply_hot_boost(ca, allowed=set()).hot_theme_match == ""
    # 基础分已达 8 分以上不加分
    hi = ContentAnalysis.model_validate({
        "score": 8.5, "reason": "r", "summary": "s",
        "hot_theme_match": "数字经济", "hot_boost": 2,
    })
    assert mc.apply_hot_boost(hi, allowed={"数字经济"}).score == 8.5


def test_prompt_base_score_and_market_recap_field():
    block = mc.prompt_block({"source_date": "2026-12-31", "themes": [
        {"theme": "数字经济", "focus_bucket": "主线", "streak": 7, "is_confirmed": True}
    ]})
    assert "不含热点加分的基础分" in block and "不要自行把热点加分计入 score" in block
    assert "可评 5-7 分" not in block
    assert "market_recap" in ANALYSIS_RULES and "基础分" in ANALYSIS_RULES
    plain = SimpleNamespace(analysis_prompt="POLICY")
    sys_prompt = analysis_system_prompt(plain, hot_context=True)
    assert '"market_recap":' in sys_prompt
    assert "由程序加到基础分" in sys_prompt
    rubric = (ROOT / "profiles" / "china-market" / "analysis.md").read_text(encoding="utf-8")
    assert "不含热点加分的基础分" in rubric and "可评 5-7 分" not in rubric
    ca = ContentAnalysis.model_validate({"score": 5.0, "reason": "r", "summary": "s", "market_recap": True})
    assert ca.market_recap is True and ca.hot_boost_applied == 0.0


def test_focus_themes_headline_and_1231_backfill():
    ft = _mod("focus_themes_review_mod", "scripts/focus_themes.py")
    payload = {"catalysts": {"items": [
        {"time": "10:30", "text": "【国常会部署算力基础设施建设】会议指出……"},
    ]}}
    doc = ft.build("2027-01-04", {"focus": {"主线": [{"theme": "数字经济"}]}}, payload)
    assert doc["cited_news"][0]["title"] == "国常会部署算力基础设施建设"
    ft31 = json.loads((ROOT / "data" / "focus_themes" / "2026-12-31.json").read_text(encoding="utf-8"))
    assert len(ft31["cited_news"]) == 8 and ft31["counts"]["cited_news"] == 8
    ctx = json.loads((ROOT / "data" / "morning_context" / "2027-01-04.json").read_text(encoding="utf-8"))
    assert ctx["confirmed"] == ["数字经济", "机器人概念"]
    assert len(ctx["cited_news"]) == 8
    assert any("国家药监局批准4款创新医疗器械上市" == t for t in ctx["cited_news"])


def test_recap_reported_metric(tmp_path):
    mod = _mod("news_noise_audit_review_mod", "scripts/news_noise_audit.py")
    date = "2027-01-04"
    hist = {"items": [
        {"id": "r1", "title": "t1", "profile": "china-market", "market_recap": True},
        {"id": "r2", "title": "t2", "profile": "china-market", "market_recap": False},
    ]}
    p = tmp_path / "data" / "morning_history" / ("%s.json" % date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
    ap = tmp_path / "data" / "analysis" / "20270104.jsonl"
    ap.parent.mkdir(parents=True, exist_ok=True)
    ap.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in [
        {"id": "r1", "title": "t1", "profile": "china-market", "score": 5.0, "threshold": 6.0,
         "passed": False, "gated": False, "market_recap": True},
        {"id": "r2", "title": "t2", "profile": "china-market", "score": 6.5, "threshold": 6.0,
         "passed": True, "gated": False, "market_recap": False},
    ]) + "\n", encoding="utf-8")
    dm = mod.collect_day_metrics(tmp_path, date)
    assert dm["hot"]["recap_reported"] == 1 and dm["hot"]["recap_judged"] == 2
    # 旧档案没有 market_recap 字段（analysis 行也没有）：recap_judged=0，不冒充纯盘面复述为 0
    p.write_text(json.dumps({"items": [{"id": "r2", "title": "t2", "profile": "china-market"}]},
                            ensure_ascii=False), encoding="utf-8")
    ap.write_text(json.dumps(
        {"id": "r2", "title": "t2", "profile": "china-market", "score": 6.5,
         "threshold": 6.0, "passed": True, "gated": False}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    dm2 = mod.collect_day_metrics(tmp_path, date)
    assert dm2["hot"]["recap_judged"] == 0


def _item(iid, score, hot="", boost=2.0, profile="A"):
    analysis = SimpleNamespace(score=score, hot_theme_match=hot, hot_boost=(boost if hot else 0.0))
    return SimpleNamespace(
        id=iid, title=iid,
        processing=SimpleNamespace(analysis=analysis, classification=SimpleNamespace(profile=profile)),
    )


def test_analysis_log_writes_applied_and_recap_then_audit_counts(tmp_path):
    """再核查修复：analysis_log 行写 hot_boost_applied/market_recap，审计 hot_boosted_applied 按行统计非 0。"""
    from src.processing.analysis_log import write_analysis_log

    a = _item("r1", 7.0, "数字经济", boost=2.0, profile="china-market")
    a.processing.analysis = ContentAnalysis.model_validate({
        "score": 7.0, "reason": "r", "summary": "s",
        "hot_theme_match": "数字经济", "hot_boost": 2.0, "hot_boost_applied": 0.5,
        "hot_reason": "预算", "market_recap": False,
    })
    b = _item("r2", 5.0, "", boost=0.0, profile="china-market")
    b.processing.analysis = ContentAnalysis.model_validate({
        "score": 5.0, "reason": "r", "summary": "s", "market_recap": True,
    })
    out = tmp_path / "data" / "analysis"
    path = write_analysis_log([a, b], {}, out, today="20270104")
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    by = {r["id"]: r for r in rows}
    assert by["r1"]["hot_boost_applied"] == 0.5 and by["r1"]["market_recap"] is False
    assert by["r2"]["market_recap"] is True and by["r2"]["hot_boost_applied"] == 0.0
    p = tmp_path / "data" / "morning_history" / "2027-01-04.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"items": [
        {"id": "r1", "title": "r1", "profile": "china-market", "market_recap": False},
    ]}, ensure_ascii=False), encoding="utf-8")
    mod = _mod("news_noise_audit_recheck_mod", "scripts/news_noise_audit.py")
    dm = mod.collect_day_metrics(tmp_path, "2027-01-04")
    assert dm["hot"]["hot_boosted_applied"] == 1


def test_group_counts_recomputed_after_hot_cap():
    from src.orchestrator import BalancedDigestResult

    groups = {
        "A": SimpleNamespace(name="A", categories=["A"], limit=2),
        "B": SimpleNamespace(name="B", categories=["B"], limit=2),
    }
    digest = SimpleNamespace(max_items=4, group_by="profile", default_group="B", category_groups=groups)
    orch = SimpleNamespace(
        console=SimpleNamespace(print=lambda *a, **k: None),
        icons={"balance": "*"},
        config=SimpleNamespace(digest=digest),
    )
    h1, h2, h3 = (_item("h%d" % i, 8.0 - i * 0.1, "数字经济", profile="A") for i in range(3))
    pB = _item("pB", 7.0, "", profile="B")
    items = [h1, h2, h3, pB]

    def base_balance(pool, log=True):
        return BalancedDigestResult(
            items=[h1, h2, h3], enabled=True,
            group_counts={"A": 3},  # 旧计数（未含换组）
            group_limits={"A": 2, "B": 2}, duplicate_categories=[],
        )

    res = dr.apply_digest_with_rules(orch, items, base_balance, log=False)
    assert [x.id for x in res.items] == ["h0", "h1", "pB"]
    actual = {}
    for x in res.items:
        gk = dr._group_key_for(orch, x)
        actual[gk] = actual.get(gk, 0) + 1
    assert res.group_counts == actual == {"A": 2, "B": 1}
