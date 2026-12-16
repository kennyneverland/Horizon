# -*- coding: utf-8 -*-
"""2026-12-16 共振明细行：按结论四类顺序排列，并改成投资者能读懂的表述。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _row(name: str, **kw):
    base = {
        "name": name,
        "caliber": "concept",
        "level": "resonance",
        "days": 3,
        "concept_members": 30,
        "latest_limit_up": 3,
        "latest_in_concept_rate": 10.0,
        "latest_share_pct": 10.0,
        "latest_share_comparable": True,
        "latest_board_pct_rel": 0.60,
        "news_count": 1,
        "news": [{"title": f"{name}新闻", "url": "https://example.com/a"}],
    }
    base.update(kw)
    return base


def test_resonance_rows_follow_summary_order():
    import post_market_page

    html = post_market_page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 100,
                "market_total": 88,
                "resonated": [_row("共振题材")],
                # 故意打乱输入顺序：有报道 → 反向 → 无新闻
                "strong_only": [
                    _row(
                        "有报道题材",
                        caliber="concept",
                        level="watch",
                        concept_members=27,
                        latest_limit_up=2,
                        latest_in_concept_rate=7.41,
                        gap_to_resonance=2.59,
                        latest_board_pct_rel=None,
                        news_related=[{"title": "相关报道"}],
                    ),
                    _row("反向题材", news_conflict=True, news_related=[{"title": "降价消息"}]),
                    _row("无新闻题材", news_count=0, news=[], news_related=[]),
                ],
                "counts": {"streaks": 4, "resonated": 1, "strong_only": 3},
            }
        }
    )
    headings = [
        "<h3>与新闻共振</h3>",
        "<h3>仅盘面有反应、未找到新闻内容支撑</h3>",
        "<h3>盘面走强、但新闻内容反向</h3>",
        "<h3>有报道但未形成共振</h3>",
    ]
    pos = [html.index(h) for h in headings]
    assert pos == sorted(pos)
    # 明细行也必须按同一顺序出现
    assert html.index("共振题材") < html.index("无新闻题材")
    assert html.index("无新闻题材") < html.index("反向题材")
    assert html.index("反向题材") < html.index("有报道题材")


def test_resonance_rows_use_investor_wording():
    import post_market_page

    html = post_market_page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 100,
                "market_total": 88,
                "resonated": [_row("共振题材")],
                "strong_only": [
                    _row(
                        "观察题材",
                        caliber="concept",
                        level="watch",
                        concept_members=24,
                        latest_limit_up=2,
                        latest_in_concept_rate=8.33,
                        gap_to_resonance=1.67,
                        latest_board_pct_rel=None,
                        news_related=[{"title": "相关报道"}],
                    )
                ],
                "counts": {"streaks": 2, "resonated": 1, "strong_only": 1},
            }
        }
    )
    assert "近 7 天有 <b>1</b> 条相关新闻" in html
    assert "板块涨幅高于全市场板块涨幅中位数 <b>0.60</b> 个百分点" in html
    assert "距共振线还差 <b>1.67</b> 个百分点" in html
    assert "事件性新闻" not in html
    assert "比全市场板块中位数" not in html
    assert "有报道但不成因果" not in html
    assert "观察档·未达共振线" not in html
    assert "个点" not in html


def test_all_related_news_titles_and_sources_are_listed():
    import post_market_page

    html = post_market_page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 100,
                "market_total": 88,
                "resonated": [
                    _row(
                        "机器人概念",
                        news_count=2,
                        news=[
                            {"title": "机器人新闻一", "url": "https://example.com/1", "source": "财联社"},
                            {"title": "机器人新闻二", "url": "https://example.com/2", "source": "证券时报"},
                        ],
                    )
                ],
                "strong_only": [
                    _row(
                        "锂电池",
                        caliber="concept",
                        level="watch",
                        concept_members=24,
                        latest_limit_up=2,
                        latest_in_concept_rate=8.33,
                        gap_to_resonance=1.67,
                        latest_board_pct_rel=None,
                        news_count=2,
                        news_related=[
                            {"title": "锂电新闻一", "url": "https://example.com/3", "source": "上海证券报"},
                            {"title": "锂电新闻二", "url": "", "source": ""},
                        ],
                    )
                ],
                "counts": {"streaks": 2, "resonated": 1, "strong_only": 1},
            }
        }
    )
    assert (
        "相关新闻：<a href='https://example.com/1' target='_blank' rel='noopener'>机器人新闻一</a>（财联社）"
        "<br><a href='https://example.com/2' target='_blank' rel='noopener'>机器人新闻二</a>（证券时报）"
    ) in html
    assert (
        "相关新闻：<a href='https://example.com/3' target='_blank' rel='noopener'>锂电新闻一</a>（上海证券报）"
        "<br>锂电新闻二"
    ) in html
