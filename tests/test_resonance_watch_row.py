# -*- coding: utf-8 -*-
"""观察档条目要同时说清「盘面差多少」和「新闻有没有对上」。

2026-12-10 量子科技：模型判 resonance=true，但概念内涨停率 5.13% 属观察档，
页面只印「未达共振线」，读者会以为连新闻都没有。这两条断言就是守这件事。
"""

from __future__ import annotations

from src.processing import resonance


def _legacy(**over):
    row = {
        "key": "concept:量子科技",
        "name": "量子科技",
        "days": 6,
        "caliber": "concept",
        "level": "watch",
        "concept": "量子科技",
        "concept_members": 117,
        "latest_limit_up": 6,
        "latest_in_concept_rate": 5.13,
        "gap_to_resonance": 4.87,
        "latest_share_pct": 10.2,
    }
    row.update(over)
    return {
        "date": "2026-12-10",
        "resonated": [],
        "strong_only": [row],
        "dropped_by_flow": [],
        "counts": {"streaks": 1},
    }


def _judge(**over):
    theme = {
        "name": "量子科技",
        "resonance": True,
        "direction": "up",
        "evidence": [{"idx": 0, "why": "技术进展", "title": "芯片级抗量子安全底座", "date": "2026-12-09"}],
        "reason": "技术突破构成实质催化",
    }
    theme.update(over)
    return {"themes": [theme]}


class TestWatchRow:
    def test_watch_row_carries_news_and_gap(self):
        res = resonance._merge_judge(_legacy(), _judge())
        row = res["strong_only"][0]
        assert row["level"] == "watch"
        # 盘面没到线，但新闻侧的事实要透出来
        assert row["news_matched"] is True
        assert row["news_count"] == 1
        assert row["judge_direction"] == "up"
        assert row["gap_to_resonance"] == 4.87

    def test_watch_row_never_upgraded_by_news(self):
        res = resonance._merge_judge(_legacy(), _judge())
        assert res["resonated"] == []

    def test_down_news_keeps_direction(self):
        res = resonance._merge_judge(
            _legacy(), _judge(resonance=False, direction="down")
        )
        row = res["strong_only"][0]
        assert row["judge_direction"] == "down"
        assert row["news_matched"] is False
