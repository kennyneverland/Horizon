# -*- coding: utf-8 -*-
"""共振块的口径标记：占比可比性、行业口径标签、标题全名核对。

盯四件事：
  · 全市场涨停不足 40 家时，占比要标 * 并在块说明里解释，不能默默印一个数；
  · 全市场涨停不足 60 家（冰点日）时，行业口径要求至少 3 家，2 家票不算题材走强；
  · 行业口径印的是「占当日已归类涨停」，不是「占当日涨停」，两个分母不能混写；
  · 标题里没有完整题材名时要说一句，否则读者会把「芯片级抗量子」当成量子科技的催化；
  · 行业口径缺日期不能当连续——12-03 的数字不能出现在 12-10 的页面上。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _page():
    for p in (str(ROOT), str(ROOT / "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import post_market_page

    return post_market_page


def _row(**kw):
    base = {
        "name": "芯片",
        "caliber": "industry",
        "days": 3,
        "latest_limit_up": 10,
        "latest_share_pct": 16.9,
        "latest_share_comparable": False,
        "latest_in_concept_rate": None,
        "latest_board_pct_rel": 0.04,
        "news_count": 1,
        "news": [{"title": "博通上季营收接近翻倍", "url": "https://example.com/a"}],
    }
    base.update(kw)
    return base


def test_share_is_starred_when_market_too_small():
    """38 家 < 40：2 家票就能占 5%，占比会骗人，必须标 *。"""
    page = _page()
    html = page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 1721,
                "market_total": 38,
                "resonated": [_row()],
                "strong_only": [],
                "counts": {"streaks": 1, "resonated": 1, "strong_only": 0},
            }
        }
    )
    assert "占当日已归类涨停 16.9%*" in html
    assert "带 * 的占比：当日已归类涨停 38 家，家数偏少" in html
    # 行业口径不能印成「占当日涨停」——分母不同
    assert "占当日涨停 16.9%" not in html


def test_no_star_when_market_is_big_enough():
    page = _page()
    html = page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 1721,
                "market_total": 88,
                "resonated": [_row(latest_share_comparable=True)],
                "strong_only": [],
                "counts": {"streaks": 1, "resonated": 1, "strong_only": 0},
            }
        }
    )
    assert "占当日已归类涨停 16.9% ·" in html
    assert "带 * 的占比" not in html


def test_no_star_between_40_and_60():
    """59 家（12-10 实际值）在 40 线之上：3 家票才占 5%，占比没有失真，不标 *。"""
    page = _page()
    html = page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 1721,
                "market_total": 59,
                "resonated": [_row(latest_share_comparable=True)],
                "strong_only": [],
                "counts": {"streaks": 1, "resonated": 1, "strong_only": 0},
            }
        }
    )
    assert "占当日已归类涨停 16.9% ·" in html
    assert "带 * 的占比" not in html


def test_page_no_longer_flags_title_by_word_match():
    page = _page()
    html = page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 100,
                "market_total": 59,
                "resonated": [],
                "strong_only": [
                    {
                        "name": "量子科技",
                        "caliber": "concept",
                        "level": "watch",
                        "days": 6,
                        "latest_limit_up": 6,
                        "latest_in_concept_rate": 5.13,
                        "concept_members": 117,
                        "latest_share_comparable": False,
                        "latest_board_pct_rel": 0.05,
                        "news_count": 0,
                        "news_related": [
                            {
                                "title": "芯片级抗量子安全底座来了",
                                "url": "https://example.com/b",
                            }
                        ],
                    }
                ],
                "counts": {"streaks": 1, "resonated": 0, "strong_only": 1},
            }
        }
    )
    # 2026-12-11 改：这句提示本身是词表逻辑，等于用字符串包含推翻模型已经判过的
    # 共振结论。抗量子密码是量子科技下的密码方向（成员表里就有三未信安、格尔软件、
    # 吉大正元），不是「只命中量子两个字」。判断归 resonance_judge，页面不再加话。
    assert "标题未出现" not in html


def test_industry_share_carries_comparability_flag():
    from src.processing.theme_streak import compute_streaks

    def _docs(classified, market_total):
        """classified = _themes 合计（占比分母），market_total = kpi.limit_up。"""
        return [
            {"date": d, "kpi": {"limit_up": market_total,
                                "_themes": [{"name": "芯片", "limit_up": 6},
                                            {"name": "化工", "limit_up": classified - 6}]},
             "strength_all": []}
            for d in ("2026-12-08", "2026-12-09", "2026-12-10")
        ]

    def _chip(classified, market_total):
        res = compute_streaks(
            _docs(classified, market_total),
            members_doc={"concepts": {}},
            theme_map={},
            limit_up_pools={},
        )
        return [s for s in res["streaks"] if s["name"] == "芯片"][0]

    # 占比分母 38 < 40：不可比
    row = _chip(38, 38)
    assert row["latest_market_total"] == 38
    assert row["latest_classified_total"] == 38
    assert row["latest_share_comparable"] is False

    # 12-08 实况：kpi 108 但已归类只有 92。判据看 92（>=40 可比），
    # 不是看 108——用 kpi 判会和页面上「占当日已归类涨停」的分母打架。
    row = _chip(92, 108)
    assert row["latest_market_total"] == 108
    assert row["latest_classified_total"] == 92
    assert row["latest_share_comparable"] is True

    # 反过来：kpi 很大但归类很少，仍按占比分母判不可比
    row = _chip(38, 108)
    assert row["latest_market_total"] == 108
    assert row["latest_classified_total"] == 38
    assert row["latest_share_comparable"] is False


def test_theme_missing_on_latest_day_is_dropped():
    """12-09 有、12-10 没被归类：不能带着 12-09 的数字算「连续」。"""
    from src.processing.theme_streak import compute_streaks

    docs = [
        {"date": "2026-12-09", "kpi": {"limit_up": 59, "_themes": [{"name": "民用爆破", "limit_up": 6}]},
         "strength_all": []},
        {"date": "2026-12-10", "kpi": {"limit_up": 59, "_themes": [{"name": "芯片", "limit_up": 10}]},
         "strength_all": []},
    ]
    res = compute_streaks(docs, members_doc={"concepts": {}}, theme_map={}, limit_up_pools={})
    assert "民用爆破" not in [s["name"] for s in res["streaks"]]


def test_ice_day_requires_three_limit_ups():
    """37 家（< 60）：2 家票 5.4% 曾被当成走强，现在要求至少 3 家。

    12-04 实测农业、并购重组各 2 家、占 5.4%，都被算进观察区。
    """
    from src.processing.theme_streak import compute_streaks

    def _run(count):
        docs = [
            {"date": d,
             "kpi": {"limit_up": 37,
                     "_themes": [{"name": "农业", "limit_up": count},
                                 {"name": "化工", "limit_up": 37 - count}]},
             "strength_all": []}
            for d in ("2026-12-09", "2026-12-10")
        ]
        res = compute_streaks(
            docs, members_doc={"concepts": {}}, theme_map={}, limit_up_pools={}
        )
        return [s["name"] for s in res["streaks"]]

    assert "农业" not in _run(2)   # 2/37 = 5.4%，占比过线但家数不够
    assert "农业" in _run(3)       # 3/37 = 8.1%，家数与占比同时过线


def test_resonance_exposes_market_total(tmp_path):
    from src.processing.resonance import build_resonance

    res = build_resonance(
        {
            "date": "2026-12-10",
            "streaks": [],
            "day_totals": [{"date": "2026-12-10", "classified": 59, "limit_up": 59}],
        },
        tmp_path,
    )
    assert res["market_total"] == 59
    assert res["judged_by"] == "rules"
