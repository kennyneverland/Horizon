"""题材行的盘面回执、正主优先、次日定价。

三条来自 2026-12-10 的 P0-3 审计建议，用户认可第 1、3、5 条，否掉第 2、4 条：

* ① 盘面回执：每组带一行「几家上涨、中位多少」。只陈述昨日盘面，**不参与方向
  判定**——拿昨日涨跌当「这条新闻算不算数」的前提是本末倒置，昨日涨、今日利空
  的线会被瞒掉。
* ③ 正主优先：新闻主体是本组某只票时排首位并标「（正主）」；主体不在组里则写明。
  「中无人机 37 亿合同」是反例：签约方是它自己，映射里五只外围票全跌。
* ⑤ 时点判定：收盘后发布的新闻，昨日跌不能当市场否定，标「次日定价」。

② 零涨强制降级、④ 利空事件方向必须为负都没有采纳：前者就是被否掉的那条前提，
后者会误伤「美国制裁→国产替代」这类看起来利空实则利好的映射。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import src.processing.pick_rules as pick_rules
from src.ai.summarizer import _board_line, _render_theme_annotation
from src.processing.ashare_themes import POSITIVE

CN = timezone(timedelta(hours=8))


def _stage(pct):
    return {"today_num": pct}


def test_board_stats_counts_up_days_and_median():
    stats = pick_rules.board_stats(
        ["A", "B", "C"], {"A": _stage(-1.9), "B": _stage(-2.3), "C": _stage(-2.5)}
    )
    assert stats["up"] == 0
    assert stats["n"] == 3
    assert stats["median"] == -2.3
    assert stats["all_down"] is True


def test_board_stats_is_empty_without_quotes():
    assert pick_rules.board_stats(["A", "B"], {"A": None, "B": {"short_history": True}}) == {}


def test_lead_of_finds_a_member_named_in_the_title():
    lead, outside = pick_rules.lead_of(
        "中无人机签订 37 亿元军贸合同", ["新劲刚（300629）", "中无人机（600760）"]
    )
    assert lead == "中无人机"
    assert outside == ""


def test_lead_of_names_the_subject_when_it_sits_outside_the_group():
    lead, outside = pick_rules.lead_of(
        "中无人机签订 37 亿元军贸合同",
        ["新劲刚（300629）", "光启技术（002625）"],
        {"中无人机": "600760"},
    )
    assert lead is None
    assert outside == "中无人机"


def test_lead_of_ignores_three_character_names_outside_the_group():
    """三字名太容易撞上标题里的普通词，组外不指认。"""
    lead, outside = pick_rules.lead_of(
        "无人机出口新规落地", ["新劲刚（300629）"], {"新劲刚": "300629"}
    )
    assert (lead, outside) == (None, "")


def test_board_line_reports_the_group_and_flags_after_close_items():
    theme = {
        "name": "无人机",
        "board": {"n": 5, "priced": 5, "up": 0, "median": -2.25, "all_down": True},
    }
    item = SimpleNamespace(
        published_at=datetime(2026, 12, 9, 20, 10, tzinfo=CN)
    )
    line = _board_line(theme, item)
    assert "盘面回执：0/5 上涨" in line
    assert "中位 -2.25%" in line
    assert "次日定价" in line


def test_board_line_does_not_claim_next_day_pricing_for_intraday_news():
    theme = {
        "name": "无人机",
        "board": {"n": 5, "priced": 5, "up": 0, "median": -2.25, "all_down": True},
    }
    item = SimpleNamespace(published_at=datetime(2026, 12, 9, 10, 30, tzinfo=CN))
    line = _board_line(theme, item)
    assert "盘面回执" in line
    assert "次日定价" not in line


def test_annotation_marks_the_subject_and_keeps_the_receipt():
    themes = [
        {
            "name": "无人机",
            "direction": POSITIVE,
            "members": ["中无人机（600760）", "新劲刚（300629）"],
            "direction_reason": "军贸订单落地",
            "board": {
                "n": 2,
                "priced": 2,
                "up": 1,
                "median": 0.5,
                "all_down": False,
                "lead": "中无人机",
                "lead_missing": "",
            },
        }
    ]
    block = _render_theme_annotation(themes, None, seen={}, index=0, item=None)
    assert "（正主）" in block
    # 2026-12-23 用户方案（提交 299165c4）已删「盘面回执」行，不再断言该行


def test_annotation_names_a_subject_that_is_not_in_the_group():
    themes = [
        {
            "name": "无人机",
            "direction": POSITIVE,
            "members": ["新劲刚（300629）"],
            "direction_reason": "军贸订单落地",
            "board": {
                "n": 1,
                "priced": 1,
                "up": 0,
                "median": -2.25,
                "all_down": True,
                "lead": "",
                "lead_missing": "中无人机",
            },
        }
    ]
    block = _render_theme_annotation(themes, None, seen={}, index=0, item=None)
    assert "主体 中无人机 不在本组" in block
