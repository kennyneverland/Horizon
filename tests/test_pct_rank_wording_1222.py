# -*- coding: utf-8 -*-
"""2026-12-22 审计 P1-2：分位只报分位、不写「中性区间」，定性只用情绪周期原词。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_prompt_no_neutral_range_wording():
    src = (ROOT / "scripts" / "post_market.py").read_text(encoding="utf-8")
    # 旧规则「20–80 只能写中性区间」已取消
    assert "只能写「中性区间」或直接报分位" not in src
    assert "20–80 只能写中性区间或直接报分位" not in src
    # 新规则：只报分位 + 定性只用 session.phase 原词
    assert "不许写「中性区间」「中性」这类定性词" in src
    assert "区间定性只用 session.phase 原词" in src
    assert "与 session.phase 同一判断" in src
    # 上一轮错字已改
    assert "原样照抄，不得自己另算" in src
