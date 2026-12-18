# -*- coding: utf-8 -*-
"""P1-6：成交额观察门槛超出今日 ±10% 时，代码夹到边界并同步正文。"""

from __future__ import annotations

from scripts.post_market import _clamp_watch_turnover


def test_clamps_high_and_low_turnover_thresholds_and_syncs_text():
    watch = [
        {
            "kind": "观察点",
            "if": "若明日成交额回升至1.6万亿以上",
            "then": "确认增量资金入场",
            "metric": "其他",
        },
        {
            "kind": "风险",
            "if": "若明日成交额继续低于1.0万亿且涨跌比跌破40%",
            "then": "确认资金退潮",
            "metric": "其他",
        },
    ]
    sections = [
        {"h": "趋势展望", "p": "若明日成交额回升至1.6万亿以上，则确认增量资金入场。"}
    ]
    doc = {"risk": "若明日成交额继续低于1.0万亿且涨跌比跌破40%，则确认资金退潮。"}
    out = _clamp_watch_turnover(watch, sections, doc, 13466.43)
    assert out[0]["if"] == "若明日成交额回升至1.48万亿以上"
    assert "1.48万亿" in sections[0]["p"]
    assert out[1]["if"] == "若明日成交额继续低于1.22万亿且涨跌比跌破40%"
    assert "1.22万亿" in doc["risk"]


def test_keeps_threshold_within_ten_percent():
    watch = [{"kind": "观察点", "if": "若明日成交额回升至1.45万亿以上", "then": "确认"}]
    sections = [{"h": "趋势展望", "p": "若明日成交额回升至1.45万亿以上，则确认。"}]
    doc = {"risk": ""}
    out = _clamp_watch_turnover(watch, sections, doc, 13466.43)
    assert out[0]["if"] == "若明日成交额回升至1.45万亿以上"
    assert sections[0]["p"] == "若明日成交额回升至1.45万亿以上，则确认。"
