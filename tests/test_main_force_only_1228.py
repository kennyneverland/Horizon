# -*- coding: utf-8 -*-
"""2026-12-28：只采用主力净额，不用资金净额替代。

主力净额（main_force_net）为空时：页面该列留空标「—」，落盘不出现资金净额列；
资金净额（gnzjl 第 7 列 f / strength_all 的 net）不得作为展示或落盘字段。
"""
import asyncio
from types import SimpleNamespace

from src.processing import next_day, opening, theme_streak
from src.ai.summarizer import DailySummarizer


def _row(theme):
    return {
        "theme": theme, "bucket": "主线", "signal": "", "stocks": ["甲"], "roles": [""],
        "tags": [""], "limit_up": [0], "positions": [{}], "early": "", "early_names": [],
        "blocked_count": 0, "matched": [], "stories": 0,
    }


def _snapshot(main_force_net=None, fund_net=5.0):
    return {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [
                {"n": "承接题材", "p": 1.2, "f": fund_net, "main_force_net": main_force_net},
            ],
            "top": [{"n": "承接题材", "p": 1.2, "lu": 3, "lb": 1}],
        },
    }


def test_morning_render_blank_main_force_not_fund_net(monkeypatch):
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: {})
    result = {"rows": [_row("承接题材")], "source_date": "2026-12-25"}
    out = next_day.render_morning_watch(result, _snapshot(main_force_net=None))
    assert "主力净额 —" in out
    assert "资金净额（" not in out
    assert "降级" not in out


def test_strength_detail_has_no_fund_net_column(monkeypatch):
    monkeypatch.setattr(next_day, "_watch_concept_members", lambda: {})
    detail = next_day.watch_strength_detail(
        {"rows": [_row("承接题材")]}, _snapshot(main_force_net=None), limit=5
    )
    assert detail["candidates"]
    for c in detail["candidates"]:
        assert "net" not in c
    assert detail["candidates"][0]["main_force_net"] is None


def test_watch_focus_feed_has_no_fund_net_downgrade():
    seen = {}

    class FakeClient:
        async def complete(self, system, user):
            seen["user"] = user
            return '{"focus": []}'

    summ = DailySummarizer(ai_client=FakeClient())
    items = [SimpleNamespace(
        title="某新闻",
        processing=SimpleNamespace(analysis=SimpleNamespace(score=8, summary="摘要")),
        metadata={"ashare_themes": [{"name": "承接题材"}]},
    )]
    strength = [{
        "theme": "承接题材", "tag": "承接", "bucket": "主线", "score": 3, "grade": "中",
        "limit_up": 3, "pct": 1.2, "net": 9.9, "main_force_net": None, "reasons": ["涨停 3 家"],
    }]
    asyncio.run(summ._watch_focus(
        items, {"rows": [], "source_date": "2026-12-25"}, None, strength, "2026-12-28"
    ))
    assert "资金净额" not in seen["user"]
    assert "主力净额 —" in seen["user"]


def test_opening_main_force_errors_helper():
    errs = opening._main_force_errors({}, {})
    assert any("main_force_net 留空" in e for e in errs)
    assert any("页面不出资金净额列" in e for e in errs)
    assert opening._main_force_errors({"甲": {"net": 1.0}}, {}) == []


def test_theme_streak_ignores_fund_net():
    mp, _ = theme_streak._strength_map(
        {"strength_all": [{"name": "机器人概念", "pct": 1.2, "net": -99.0}]}
    )
    assert mp["机器人概念"]["net"] is None
    mp2, _ = theme_streak._strength_map(
        {"strength_all": [{"name": "机器人概念", "pct": 1.2, "main_force_net": 3.2}]}
    )
    assert mp2["机器人概念"]["net"] == 3.2
