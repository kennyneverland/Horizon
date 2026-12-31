# -*- coding: utf-8 -*-
"""2026-12-31：题材名转义归一化统一到 theme_key 一份实现，各匹配入口共用。

背景：正文题材标题经 ``summarizer._escape_markdown`` 输出（html.escape +
反斜杠转义 ASCII 标点 + 行首块标记转义），从正文读回题材名的地方不反转义就会
对不上原始名（12-31 资金承载覆盖率 ``飞行汽车\\(eVTOL\\)`` 3 对）。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ai import summarizer, theme_picker  # noqa: E402
from src.processing import (  # noqa: E402
    focus_history,
    focus_ledger,
    mainline_resolve,
    next_day,
    theme_verify,
    ths_stock_metrics,
)
from src.processing.theme_key import (  # noqa: E402
    normalize_theme_label,
    normalize_theme_name,
    unescape_markdown_label,
)

SAMPLE = [
    "飞行汽车(eVTOL)",
    "智算中心（AIDC）",
    "车联网(车路云)",
    "A&B(eVTOL)",
    "AI*硬件_算力[2026]#1",
]


def test_unescape_roundtrip_matches_escape_markdown():
    for name in SAMPLE:
        escaped = summarizer._escape_markdown(name)
        assert unescape_markdown_label(escaped) == name
        assert normalize_theme_label(escaped) == name


def test_escape_charset_roundtrip():
    for ch in "\\`*_{}[]()<>#!|&'\"":
        raw = f"前{ch}后"
        assert unescape_markdown_label(summarizer._escape_markdown(raw)) == raw


def test_block_start_escape_roundtrip():
    raw = "- 测试题材"
    assert unescape_markdown_label(summarizer._escape_markdown(raw)) == raw


def test_normalize_theme_name_unescapes_first():
    escaped = summarizer._escape_markdown("飞行汽车(eVTOL)")
    assert normalize_theme_name(escaped) == normalize_theme_name("飞行汽车(eVTOL)") == "飞行汽车"


def test_fold_helpers_treat_escaped_and_raw_alike():
    raw = "飞行汽车(eVTOL)"
    escaped = summarizer._escape_markdown(raw)
    assert summarizer._fold_concept(escaped) == summarizer._fold_concept(raw)
    assert next_day._fold(escaped) == next_day._fold(raw)
    assert theme_verify._fold(escaped) == theme_verify._fold(raw)
    assert theme_picker._fold(escaped) == theme_picker._fold(raw)
    assert ths_stock_metrics._fold_board_name(escaped) == ths_stock_metrics._fold_board_name(raw)
    assert mainline_resolve.norm(escaped) == mainline_resolve.norm(raw)
    assert focus_history._norm(escaped) == focus_history._norm(raw)
    assert focus_ledger._norm(escaped) == focus_ledger._norm(raw)
    assert focus_ledger._loose(escaped) == focus_ledger._loose(raw)


def test_compute_gate_metrics_reuses_shared_normalizer():
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import compute_gate_metrics as cgm  # noqa: PLC0415

    assert cgm.normalize_theme_label is normalize_theme_label
