# -*- coding: utf-8 -*-
"""明日关注·主线只留主攻，补涨统一由「主线低位补涨」承接。"""

from __future__ import annotations

import scripts.post_market as _post_market  # noqa: F401 - 先把 scripts/ 加进 sys.path
from scripts.post_market import _focus_markdown
from scripts.post_market_page import _focus_html, _next_day_block


FOCUS = {
    "主线": [
        {
            "theme": "机器人概念",
            "signal": "看承接",
            "stocks": [
                {"name": "甲", "role": "主攻", "tag": "首板"},
                {"name": "乙", "role": "补涨"},
                {"name": "丙", "role": ""},
            ],
        },
        {
            "theme": "智能电网",
            "signal": "看延续",
            "stocks": [{"name": "福能股份", "role": "补涨"}],
        },
    ]
}


def test_page_mainline_block_drops_pullbacks_and_keeps_separate_block():
    html = _focus_html(FOCUS, {}, {}, {}, {})
    main, pb = html.split("<h2>主线低位补涨</h2>")
    assert "明日关注 · 主线" in main
    assert "甲" in main and "丙" in main
    assert "乙" not in main
    assert "福能股份" not in main
    assert "智能电网" not in main
    assert "乙" in pb and "福能股份" in pb
    assert "智能电网" in pb


def test_page_only_pullback_theme_still_renders_pullback_block():
    focus = {
        "主线": [
            {"theme": "智能电网", "stocks": [{"name": "福能股份", "role": "补涨"}]}
        ]
    }
    html = _focus_html(focus, {}, {}, {}, {})
    assert "明日关注 · 主线" not in html
    assert "<h2>主线低位补涨</h2>" in html
    assert "福能股份" in html


def test_markdown_mainline_block_drops_pullbacks_and_keeps_separate_block():
    text = "\n".join(_focus_markdown({"focus": FOCUS}, {}))
    main, pb = text.split("### 主线低位补涨")
    assert "### 🎯 主线" in main
    assert "甲" in main and "丙" in main
    assert "乙" not in main
    assert "福能股份" not in main
    assert "智能电网" not in main
    assert "乙" in pb and "福能股份" in pb
    assert "智能电网" in pb


def test_markdown_only_pullback_theme_has_no_empty_mainline_heading():
    focus = {
        "主线": [
            {"theme": "智能电网", "stocks": [{"name": "福能股份", "role": "补涨"}]}
        ]
    }
    text = "\n".join(_focus_markdown({"focus": focus}, {}))
    assert "### 🎯 主线" not in text
    assert "### 主线低位补涨" in text
    assert "福能股份" in text


def test_next_day_brief_json_still_carries_pullback_roles():
    payload = {"kpi": {"date": "2026-12-14"}, "theme_watch": [], "matrix": {}}
    html = _next_day_block(payload, {"focus": FOCUS})
    assert '"role": "补涨"' in html
    assert "福能股份" in html
