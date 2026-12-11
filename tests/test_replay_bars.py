# -*- coding: utf-8 -*-
"""回验脚本的三条线：命中／误报／漏报的判定口径不能随手改。

盯四件事：
  · 三条线的家数口径固定为 8 / 4 / 12（M_FLOOR 及其 0.5、1.5 倍）；
  · 观察日后续走强只记「观察后走强」，**不算漏报**——当天读者已经看见它了；
  · 宽概念（N > 150）与缺数据日不产生任何一条判定；
  · 汇总只统计回验视野完整的判定日，窗口末尾不足 T+5 的不计入分母。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import replay_ths_members as R  # noqa: E402


def _rec(**kw):
    base = {
        "date": "2026-12-03",
        "has_data": True,
        "m": 16,
        "n": 117,
        "c": 0.1368,
        "level": "resonance",
        "wide": False,
        "complete": True,
        "max_next_m": 12,
        "max_next_date": "2026-12-04",
        "next_m": 12,
        "next_date": "2026-12-04",
    }
    base.update(kw)
    return base


def test_bars_are_eight_four_twelve():
    assert R.BAR_HIT == 8
    assert R.BAR_FALSE == 4
    assert R.BAR_MISS == 12


def test_resonance_with_follow_through_is_hit():
    flags = R.classify(_rec(level="resonance", max_next_m=9))
    assert flags["hit"] is True
    assert flags["false_alarm"] is False


def test_resonance_halving_next_day_is_false_alarm():
    flags = R.classify(_rec(level="resonance", next_m=4, max_next_m=4))
    assert flags["false_alarm"] is True
    assert flags["hit"] is False


def test_none_then_surge_is_miss():
    flags = R.classify(_rec(level="none", m=3, max_next_m=12))
    assert flags["miss"] is True


def test_watch_then_surge_is_not_miss():
    """观察日已在页面上出现，后续走强不算漏报。"""
    flags = R.classify(_rec(level="watch", m=6, c=0.0513, max_next_m=13))
    assert flags["watch_strong"] is True
    assert flags["miss"] is False


def test_wide_and_missing_days_never_classified():
    wide = R.classify(_rec(wide=True, max_next_m=57))
    missing = R.classify({"date": "2026-12-01", "has_data": False})
    for flags in (wide, missing):
        assert flags == {
            "hit": False,
            "false_alarm": False,
            "miss": False,
            "watch_strong": False,
        }


def test_summary_skips_incomplete_tail_days():
    """窗口末尾不足 T+5 的共振日不进汇总，否则会被算成未命中。"""
    item = {
        "concept": "量子科技",
        "n_members": 117,
        "wide": False,
        "records": [
            _rec(date="2026-12-03", complete=True, level="resonance", max_next_m=12),
            _rec(
                date="2026-12-04",
                complete=False,
                level="resonance",
                max_next_m=1,
                next_m=1,
            ),
            _rec(date="2026-12-07", complete=True, level="none", m=2, c=0.017, max_next_m=2),
        ],
    }
    rows = R.summarize([item])
    assert len(rows) == 1
    row = rows[0]
    assert row["resonance_days"] == 1
    assert row["hit"] == 1
    assert row["none_days"] == 1
    assert row["miss"] == 0


def test_summary_skips_wide_concept():
    item = {"concept": "人形机器人", "n_members": 502, "wide": True, "records": []}
    assert R.summarize([item]) == []
