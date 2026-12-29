# -*- coding: utf-8 -*-
"""2026-12-28：只采用主力净额，不用资金净额替代。

主力净额（main_force_net）为空时：页面该列留空标「—」，落盘不出现资金净额列；
资金净额（gnzjl 第 7 列 f / strength_all 的 net）不得作为展示或落盘字段。
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from src.processing import next_day, opening, prior_review, theme_streak
from src.ai.summarizer import DailySummarizer
import scripts.post_market as pm
from scripts.post_market_page import _prior_result_html, render_html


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
    assert len(errs) == 2
    assert any("概念板块" in e and "main_force_net 留空" in e for e in errs)
    assert any("行业板块" in e and "main_force_net 留空" in e for e in errs)
    assert all("页面不出资金净额列" in e for e in errs)
    only_industry = opening._main_force_errors({"甲": {"net": 1.0}}, {})
    assert len(only_industry) == 1 and "行业板块" in only_industry[0]
    only_concept = opening._main_force_errors({}, {"乙": {"net": 2.0}})
    assert len(only_concept) == 1 and "概念板块" in only_concept[0]
    assert opening._main_force_errors({"甲": {"net": 1.0}}, {"乙": {"net": 2.0}}) == []


def test_opening_does_not_wait_for_board_main_force():
    """2026-12-29 A5（用户同意）：开盘块不再同步等待主力净额。"""
    src = Path("src/processing/opening.py").read_text(encoding="utf-8")
    assert "fetch_board_main_force" not in src
    assert "_ths_board_main_force" not in src
    errs = opening._main_force_errors({}, {}, why="开盘块不同步取同花顺凭证")
    assert len(errs) == 2
    assert all("开盘块不同步取" in e for e in errs)
    assert all("main_force_net 留空" in e and "页面不出资金净额列" in e for e in errs)


def test_theme_streak_ignores_fund_net():
    mp, _ = theme_streak._strength_map(
        {"strength_all": [{"name": "机器人概念", "pct": 1.2, "net": -99.0}]}
    )
    assert "net" not in mp["机器人概念"]
    assert mp["机器人概念"]["main_force_net"] is None
    mp2, _ = theme_streak._strength_map(
        {"strength_all": [{"name": "机器人概念", "pct": 1.2, "main_force_net": 3.2}]}
    )
    assert mp2["机器人概念"]["main_force_net"] == 3.2


def _prior_doc():
    item = {
        "theme": "机器人概念",
        "bucket": "主线",
        "status": "miss",
        "signal": "若无法晋级3板，则需警惕板块退潮风险。",
        "stocks": [{"name": "甲"}],
        "stock_pct": [{"name": "甲", "pct": 1.2}],
        "sector_pct": 0.74,
        "theme_net": None,
        "theme_today": {
            "zt_count": 3, "zt_names": ["甲"], "sector_pct": 0.74,
            "net_yi": None, "in_mainline": True, "code_why": "",
        },
        "ai_review": {"review": "昨日条件未触发，偏空结论今日未兑现；板块涨0.74%，主力净额 —"},
        "signal_eval": {"checks": [], "condition_met": False},
    }
    return {
        "checked_on": "2026-12-29",
        "source_date": "2026-12-28",
        "total": 1,
        "hit": 0,
        "layers": {"未兑现": 1},
        "items": [],
        "miss": [item],
        "no_sample": [],
    }


def test_prior_review_missing_main_force_renders_dash_not_error():
    doc = _prior_doc()
    html = _prior_result_html({"prior_result": doc})
    assert "主力净额 —" in html
    assert "None" not in html
    assert "资金净额" not in html
    built = prior_review.build_input({}, {**doc, "items": doc["miss"]})
    assert built["items"][0]["theme_today"]["net_yi"] is None
    assert "主力净额 —" in prior_review.REVIEW_PROMPT


def test_page_and_push_render_without_fund_net():
    payload = {
        "date": "2026-12-29",
        "kpi": {"date": "2026-12-29"},
        "matrix": {
            "dates": ["2026-12-29"], "day": {},
            "lines": [{"line": "机器人概念", "today": 3, "prev": 2, "delta1": 1,
                       "delta3": 1, "streak": 2, "state": ""}],
        },
        "extra": {
            "strength_all": [{"name": "机器人概念", "pct": 1.2, "main_force_net": None}],
            "industry_all": [{"name": "机械设备", "pct": 0.5, "main_force_net": None}],
            "strength_em": [{"name": "机器人概念", "pct": "+1.2%", "src": "同花顺全量"}],
            "strength_meta": {"src": "同花顺全量", "pool": 387, "total": 1, "hit": 1},
            "board_flow": {"source": "ths", "industry": [], "concept": []},
        },
        "prior_result": _prior_doc(),
    }
    html = render_html(payload, {}, "")
    assert "机器人概念" in html
    assert "资金净额" not in html
    text = pm.data_markdown(payload, read={})
    assert "资金净额" not in text
