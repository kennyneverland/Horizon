# -*- coding: utf-8 -*-
"""12-18 晚报审计 P2（四）：兑现小结句式、概念段3日说明、补涨合并说明、英文标题不展示（12-19）。"""
from __future__ import annotations

import scripts.lianban_extra as le
import scripts.post_market as pm
import scripts.post_market_page as page


def test_prior_result_summary_counts_add_up():
    html = page._prior_result_html({
        "prior_result": {
            "source_date": "2026-12-17",
            "total": 4,
            "hit": 4,
            "layers": {"部分兑现（题材兑现，个股未兑现）": 4},
            "no_sample": [{"theme": "AI应用", "name_aligned": False}],
            "pullback_only": ["数字经济"],
            "pullback_merged": ["机器人概念"],
        }
    })
    assert "能看出结果" not in html
    assert "推荐 5 个题材：4 个部分兑现（题材兑现，个股未兑现）、1 个暂不判断（AI应用，题材名待对齐）" in html
    assert "已并入主线、不重复计（机器人概念）" in html


def test_board_flow_notes_missing_concept_3d():
    bf = {
        "source": "ths",
        "industry": [{"name": "通信", "net": 1.0, "net_3d": 30.0, "net_5d": 63.0, "net_10d": 11.0, "pct": 0.5}],
        "concept": [{"name": "超超临界发电", "net": 1.0, "net_5d": 23.6, "net_10d": 23.6, "pct": 0.3}],
    }
    payload = {"extra": {"board_flow": bf}}
    html = le._board_flow_html(payload)
    assert "概念段源站仅提供 5/10 日净额，3 日缺" in html
    lines = pm._board_flow_lines(payload)
    assert "概念段源站仅提供 5/10 日净额，3 日缺" in lines[0]


def test_resonance_skips_english_only_titles():
    row = {
        "name": "PVDF概念",
        "caliber": "concept",
        "level": "watch",
        "days": 1,
        "latest_limit_up": 1,
        "concept_members": 17,
        "latest_in_concept_rate": 5.88,
        "gap_to_resonance": 4.12,
        "news_count": 2,
        "news_related": [
            {"title": "Arkema Expands PVDF Capacity in China by 35% - European Coatings", "source": "google_news/European Coatings", "url": ""},
            {"title": "阿科玛将中国 PVDF 产能扩大 35%", "source": "rss", "url": ""},
        ],
    }
    html = page._resonance_html({"resonance": {"strong_only": [row]}})
    assert "阿科玛将中国 PVDF 产能扩大 35%" in html
    assert "Arkema Expands" not in html
