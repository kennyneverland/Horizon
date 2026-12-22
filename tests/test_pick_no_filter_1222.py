# -*- coding: utf-8 -*-
"""2026-12-22 晚报审计 P1-7：第三方信源选股参考三块不做筛选/剔除/去重。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_gain60_prefilter_on_picks():
    src = (ROOT / "scripts" / "post_market.py").read_text(encoding="utf-8")
    assert "filter: 优选蓄势剔除" not in src
    # 三块解析后不再按 60 日涨幅截断
    assert "PREFILTER_GAIN60_MAX" not in src


def test_no_mainline_drop_and_no_cross_panel_dedupe():
    src = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    assert "not _on_mainline(r, idx_themes, mainline_keys)" not in src
    assert "已剔除 {dropped} 只题材不在当日主线的票" not in src
    # 面板内不再用「另见」替换数字（人气榜仍保留另见标记）
    assert "colspan='2'>另见" not in src


def test_mainline_pick_has_caliber_hint():
    """2026-12-22：主线强攻块标题下加口径说明（第三方模板口径，非当日主线名单）。"""
    src = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    assert "第三方模板口径，非当日主线名单" in src
    assert 'if label == "主线强攻"' in src
