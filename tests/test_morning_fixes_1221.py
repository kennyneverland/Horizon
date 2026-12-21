# -*- coding: utf-8 -*-
"""12-21 早报验收后修复：同 URL 跨板块去重、纯代码补公司名、英文标题括号保留原文。"""
from datetime import datetime, timezone
from types import SimpleNamespace

from rich.console import Console

import src.ai.summarizer as summarizer
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.processing.digest_rules import _dedup_same_url, _url_dedup_key


def make_item(item_id, score, url, profile="china-market"):
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=f"title {item_id}",
        url=url,
        content="body",
        published_at=datetime.now(timezone.utc),
        profile=profile,
        processing=ProcessingResult(
            classification=ClassificationResult(profile=profile, method="source_override"),
            analysis=ContentAnalysis(score=score, reason="test", summary=item_id),
        ),
    )


def test_url_key_ignores_google_news_tracking_query():
    a = SimpleNamespace(url="https://news.google.com/rss/articles/CBMidkF?oc=5")
    b = SimpleNamespace(url="https://news.google.com/rss/articles/CBMidkF/")
    assert _url_dedup_key(a) == _url_dedup_key(b)
    other = SimpleNamespace(url="https://example.com/a?id=1")
    assert _url_dedup_key(other) != _url_dedup_key(SimpleNamespace(url="https://example.com/a?id=2"))


def test_same_url_is_dropped_across_profiles_keeping_higher_score():
    url = "https://news.google.com/rss/articles/CBMidkF?oc=5"
    items = [
        make_item("cn", 7.0, url, "china-market"),
        make_item("hw", 8.0, url, "ai-hardware"),
        make_item("other", 6.0, "https://example.com/other"),
    ]
    orch = SimpleNamespace(console=Console(record=True))
    kept, removed = _dedup_same_url(items, log=True, orchestrator=orch)
    assert [item.id for item in kept] == ["hw", "other"]
    assert removed == 1


def test_company_name_injected_for_bare_code(monkeypatch):
    monkeypatch.setattr(summarizer, "_NAME_BY_CODE", {"300308": "中际旭创"})
    assert (
        summarizer._attach_company_name("A 股 300308 启动最高 40 亿元回购")
        == "A 股 中际旭创(300308) 启动最高 40 亿元回购"
    )
    # 已有公司名不重复插
    assert (
        summarizer._attach_company_name("中际旭创(300308) 启动回购")
        == "中际旭创(300308) 启动回购"
    )
    # 非股票代码的六位数字不动
    assert summarizer._attach_company_name("金额 999999 元") == "金额 999999 元"


def test_english_original_kept_in_parentheses(monkeypatch):
    monkeypatch.setattr(summarizer, "_NAME_BY_CODE", {})
    item = SimpleNamespace(title="Senate approves AI chip export control bills")
    assert (
        summarizer._title_with_original(
            item, "参议院通过 AI 芯片出口管制法案", "zh"
        )
        == "参议院通过 AI 芯片出口管制法案（Senate approves AI chip export control bills）"
    )
    # 已带原文不重复
    once = "参议院通过 AI 芯片出口管制法案（Senate approves AI chip export control bills）"
    assert summarizer._title_with_original(item, once, "zh") == once
    # 中文源标题不加括号
    zh_item = SimpleNamespace(title="人形机器人概念股拉升")
    assert summarizer._title_with_original(zh_item, "人形机器人概念股拉升", "zh") == "人形机器人概念股拉升"


def test_board_line_uses_priced_denominator_and_formats_date():
    from src.ai import summarizer
    theme = {"board": {"n": 5, "priced": 3, "up": 3, "median": 1.48, "date": "20261218"}}
    line = summarizer._board_line(theme)
    assert "盘面回执（2026-12-18 收盘，有行情 3 只）：3/3 上涨，中位 +1.48%，2 只无行情" in line


def test_render_matrix_turns_tomorrow_into_today_and_guards_words():
    from src.processing import next_day
    result = {
        "rows": [
            {
                "bucket": "活跃",
                "theme": "机器人概念",
                "signal": "华阳智能若明日无法晋级，则警惕题材一日游",
                "stocks": ["华阳智能"],
                "roles": [""],
                "limit_up": [0],
                "tags": ["涨停（池未收录）"],
            }
        ],
        "fresh": [],
    }
    out = next_day.render_matrix(result)
    assert "若今日无法走强" in out
    assert "晋级" not in out
    assert "明日" not in out
    assert "池未收录" not in out


def test_impact_direction_renders_beneficiary_and_loser():
    from src.ai.summarizer import _render_theme_annotation
    from src.processing.ashare_themes import format_theme_line

    themes = [
        {
            "name": "半导体设备",
            "direction": "impact",
            "members": ["北方华创（002371）"],
            "direction_reason": "受益方：国产替代设备；受损方：被限制出口的美系设备",
        }
    ]
    block = _render_theme_annotation(themes, None, seen={}, index=0, item=None)
    assert "**影响**" in block
    assert "受益方：国产替代设备" in block
    assert "受损方：被限制出口的美系设备" in block
    assert "积极影响" not in block
    assert "方向待定" not in block
    line = format_theme_line(themes)
    assert "影响：" in line
    assert "受益方" in line and "受损方" in line
