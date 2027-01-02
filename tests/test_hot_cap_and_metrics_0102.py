# -*- coding: utf-8 -*-
"""2027-01-02 建议一收尾（热点软上限、3 日未兑现降权）与建议三/四（分板块漏斗、热点覆盖）。"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import news_noise_audit as nna  # noqa: E402
from src.processing import digest_rules as dr  # noqa: E402
from src.processing import morning_context as mc  # noqa: E402


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False))


def _item(iid, score, hot="", boost=2.0, profile="china-market"):
    analysis = SimpleNamespace(score=score, hot_theme_match=hot, hot_boost=(boost if hot else 0.0))
    return SimpleNamespace(
        id=iid,
        title=iid,
        processing=SimpleNamespace(
            analysis=analysis,
            classification=SimpleNamespace(profile=profile),
        ),
    )


def _orch():
    groups = {
        "china-market": SimpleNamespace(name="中国股市", categories=["china-market"], limit=10),
        "finance-news": SimpleNamespace(name="财经要闻", categories=["finance-news"], limit=8),
    }
    digest = SimpleNamespace(
        max_items=12,
        group_by="profile",
        default_group="finance-news",
        category_groups=groups,
    )
    return SimpleNamespace(
        console=SimpleNamespace(print=lambda *a, **k: None),
        icons={"balance": "*"},
        config=SimpleNamespace(digest=digest),
    )


def test_hot_theme_cap_two_and_backfill():
    a = _item("a", 8.0, "数字经济")
    b = _item("b", 7.8, "数字经济")
    c = _item("c", 7.5, "数字经济")
    d = _item("d", 7.0, "")
    kept, removed = dr.cap_by_hot_theme(_orch(), [a, b, c], [a, b, c, d], cap=2)
    assert removed == 1
    assert [x.id for x in kept] == ["a", "b", "d"]
    # 未命中热点的条目不受上限影响
    kept2, removed2 = dr.cap_by_hot_theme(_orch(), [d, _item("e", 6.0, "")], [d], cap=2)
    assert removed2 == 0 and [x.id for x in kept2] == ["d", "e"]
    # 审计修复：hot_boost=0 的命中条目不占热点名额
    z1 = _item("z1", 7.9, "数字经济", boost=0.0)
    z2 = _item("z2", 7.7, "数字经济", boost=0.0)
    kept3, removed3 = dr.cap_by_hot_theme(_orch(), [z1, z2], [z1, z2], cap=2)
    assert removed3 == 0 and [x.id for x in kept3] == ["z1", "z2"]
    # shadow 模式不改选择
    import os
    old = os.environ.get("FOCUS_CONTEXT")
    os.environ["FOCUS_CONTEXT"] = "shadow"
    try:
        kept4, removed4 = dr.cap_by_hot_theme(_orch(), [a, b, c], [a, b, c, d], cap=2)
        assert removed4 == 0 and [x.id for x in kept4] == ["a", "b", "c"]
    finally:
        if old is None:
            os.environ.pop("FOCUS_CONTEXT", None)
        else:
            os.environ["FOCUS_CONTEXT"] = old


def test_hot_cap_backfill_respects_group_quota_and_backlog_loop():
    """审计修复：补位不破板块配额；apply_digest_with_rules 的补位循环不把热点条目补回。"""
    import asyncio
    from src.orchestrator import BalancedDigestResult

    orch = _orch()
    # cap_by_hot_theme 补位：china-market 已满 10 条时不再补该组条目
    hot = [_item("h%d" % i, 8.0 - i * 0.1, "数字经济") for i in range(3)]
    fill = [_item("f%d" % i, 7.0, "", profile="china-market") for i in range(9)]
    pool = hot + fill + [_item("p1", 6.5, "", profile="china-market")]
    selected = hot[:2] + fill  # 11 条？用 10 条：2 热 + 8 普通
    selected = hot[:2] + fill[:8]
    kept, removed = dr.cap_by_hot_theme(orch, selected, pool, cap=2)
    assert removed == 0

    hot3 = [_item("h%d" % i, 8.0 - i * 0.1, "数字经济") for i in range(3)]
    selected2 = hot3 + fill[:7]  # 10 条，china-market 组满 10
    kept2, removed2 = dr.cap_by_hot_theme(orch, selected2, hot3 + fill[:8], cap=2)
    assert removed2 == 1
    assert len(kept2) == 10  # 从同组补位仍为 10 条，不溢出

    # apply_digest_with_rules：被挤出的热点条目不从 leftovers 补回
    items = [_item("h%d" % i, 8.0 - i * 0.1, "数字经济") for i in range(3)] + [
        _item("n1", 6.0, "", profile="finance-news")
    ]

    def base_balance(pool, log=True):
        return BalancedDigestResult(
            items=list(pool),
            enabled=True,
            group_counts={"china-market": 3, "finance-news": 1},
            group_limits={"china-market": 10, "finance-news": 8},
            duplicate_categories=[],
        )

    res = dr.apply_digest_with_rules(orch, items, base_balance, log=False)
    hot_ids = [x.id for x in res.items if getattr(x.processing.analysis, "hot_theme_match", "")]
    assert len(hot_ids) == 2
    assert len(res.items) == 3


def _seed_missed(root: Path):
    # 12-28、12-29、12-30 连续三日进焦点题材「数字经济」，次日涨幅均 ≤0 → 12-31 视图降权
    for day in ("2026-12-28", "2026-12-29", "2026-12-30"):
        _write(root / "data" / "focus_themes" / ("%s.json" % day), {"buckets": {"主线": [{"theme": "数字经济", "stocks": []}]}})
    for day in ("2026-12-29", "2026-12-30", "2026-12-31"):
        _write(root / "data" / "market_history" / ("%s.json" % day), {"strength_all": [{"name": "数字经济", "pct": -1.2}]})
    _write(root / "data" / "market_history" / "2026-12-31.json", {
        "lines": [{"line": "数字经济", "today": 31, "streak": 7}],
        "strength_all": [{"name": "数字经济", "pct": -1.2}],
    })
    _write(root / "data" / "focus_themes" / "2026-12-31.json", {"buckets": {"主线": [{"theme": "数字经济", "stocks": []}]}})


def test_three_day_miss_demotes_hot_theme(tmp_path):
    _seed_missed(tmp_path)
    doc = mc.build("2027-01-04", tmp_path)
    row = doc["themes"][0]
    assert row["missed_streak"] == 3
    assert row["is_confirmed"] is False
    assert "未兑现" in row.get("demote_reason", "")
    assert doc["confirmed"] == []


def test_collect_day_metrics_by_profile_and_hot(tmp_path):
    _write(tmp_path / "data" / "morning_history" / "2027-01-04.json", {"items": [
        {"id": "1", "title": "t1", "profile": "china-market"},
        {"id": "3", "title": "t3", "profile": "ai-app"},
    ]})
    rows = [
        {"id": "1", "title": "t1", "profile": "china-market", "score": 7.2, "threshold": 6.0, "passed": True, "gated": False, "themes": ["数字经济"], "hot_theme_match": "数字经济", "hot_boost": 2},
        {"id": "2", "title": "t2", "profile": "china-market", "score": 8.5, "threshold": 6.0, "passed": True, "gated": False, "themes": [], "hot_theme_match": "", "hot_boost": 0},
        {"id": "3", "title": "t3", "profile": "ai-app", "score": 5.0, "threshold": 6.0, "passed": False, "gated": False, "themes": ["AI智能体"], "hot_theme_match": "", "hot_boost": 0},
    ]
    p = tmp_path / "data" / "analysis" / "20270104.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    _write(tmp_path / "data" / "morning_context" / "2027-01-04.json", {"confirmed": ["数字经济"]})
    dm = nna.collect_day_metrics(tmp_path, "2027-01-04")
    cm = dm["by_profile"]["china-market"]
    assert cm["analyzed"] == 2 and cm["passed"] == 2 and cm["themed"] == 1 and cm["high"] == 1
    assert dm["by_profile"]["ai-app"]["passed"] == 0
    assert dm["hot"]["confirmed_themes"] == 1
    assert dm["hot"]["hot_match"] == 1 and dm["hot"]["hot_boosted"] == 1 and dm["hot"]["hot_passed"] == 1
    # 审计修复：分板块补「去重后」「入报」与噪声率；热点补入报/盘面复述/被拦高分
    assert cm["deduped"] == 2 and cm["reported"] == 1
    assert "noise_rate_pct" in cm
    assert dm["hot"]["hot_reported"] == 1 and dm["hot"]["hot_reported_noboost"] == 0
    assert dm["hot"]["gated_high"] == 0
