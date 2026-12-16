# -*- coding: utf-8 -*-
"""2026-12-16 晚报板块顺序与共振结论行调整回归测试。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_tomorrow_focus_and_picks_render_before_resonance():
    source = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    marks = [
        "{extra['strength']}",
        "{focus_html}",
        "{_risk_html(payload)}",
        "{pick_section}",
        "{_resonance_html(payload)}",
        "{_lhb_html(payload)}",
        "{_regulatory_html(payload)}",
        "{renqi_section}",
    ]
    pos = [source.index(m) for m in marks]
    assert pos == sorted(pos)


def test_resonance_summary_has_its_own_verdict_style():
    source = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    assert ".read .resonance-verdict{" in source
    assert "<p class='resonance-verdict'>{breakdown}</p>" in source
