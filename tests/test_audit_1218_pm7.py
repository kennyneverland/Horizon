# -*- coding: utf-8 -*-
"""12-19 复核：第 16 条仅合并项文案、第 21 条英文全过滤时标签回退。"""
from __future__ import annotations

import scripts.post_market as pm  # noqa: F401 - 先把 scripts 目录加入导入路径
import scripts.post_market_page as page


def test_pullback_merged_only_reads_cleanly():
    html = page._prior_result_html({
        "prior_result": {
            "source_date": "2026-12-17",
            "total": 3,
            "hit": 3,
            "layers": {"全部兑现": 3},
            "no_sample": [],
            "pullback_only": [],
            "pullback_merged": ["海南", "芯片", "数字经济"],
        }
    })
    assert "另有主线低位补涨另有" not in html
    # 2026-12-28：现行文案去掉了「另有」前缀
    assert "3 个题材的补涨与主线重合，已并入主线、不重复计（海南、芯片、数字经济）。" in html


def test_pullback_only_and_merged_both_shown():
    html = page._prior_result_html({
        "prior_result": {
            "source_date": "2026-12-17",
            "total": 2,
            "hit": 2,
            "layers": {"全部兑现": 2},
            "no_sample": [],
            "pullback_only": ["数字经济"],
            "pullback_merged": ["机器人概念"],
        }
    })
    # 2026-12-28：现行文案去掉了「另有」前缀
    assert "主线低位补涨 1 个题材（数字经济）" in html
    assert "；1 个题材的补涨与主线重合，已并入主线、不重复计（机器人概念）。" in html


def test_english_only_news_falls_back_to_no_news_tag():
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
        ],
    }
    html = page._resonance_html({"resonance": {"strong_only": [row]}})
    assert "有报道但未形成共振" not in html
    assert "近期未找到相关报道" in html
    assert "已有相关新闻" not in html
    assert "Arkema Expands" not in html
    assert "有相关报道" not in html
