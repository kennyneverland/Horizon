# -*- coding: utf-8 -*-
"""「昨日主线今日核验」四列块的渲染口径。"""

from src.processing import next_day


def _row(bucket, theme, label, reason, hits, badge=''):
    row = {"bucket": bucket, "theme": theme, "verify": {"label": label, "reason": reason, "hits": hits}}
    if badge:
        row["badge"] = badge
    return row


def test_block_has_four_columns():
    block = next_day.render_verify_block(
        {
            "source_date": "2026-12-04",
            "rows": [_row("主线", "CPO概念", "今日有利好新闻", "今日 3 条报道中 2 条为新增", ["某公司获大额订单"], "93家")],
        }
    )
    line = [x for x in block.splitlines() if x.startswith("- ")][0]
    assert line.startswith("- **主线·CPO概念（93家）**")
    assert "今日有利好新闻" in line
    assert "今日 3 条报道中 2 条为新增" in line
    assert "首条「某公司获大额订单」" in line


def test_no_verify_means_no_block():
    assert next_day.render_verify_block({"rows": [{"bucket": "主线", "theme": "x"}]}) == ''
    assert next_day.render_verify_block({"rows": []}) == ''


def test_no_news_row_shows_dash():
    block = next_day.render_verify_block(
        {"rows": [_row("主线", "稀土永磁", "今日无相关新闻", "今日无相关报道", [])]}
    )
    assert "· —" in block
