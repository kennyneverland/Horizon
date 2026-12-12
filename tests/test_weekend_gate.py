"""周末不出报的主闸：放在 horizon 入口，生成与推送之前。

2026-12-12 周六 09:46 仍收到早报。查下来只有 workflow 收尾的 stamp_build_marker
判周日，而文字版推送在 ``uv run horizon`` 里就发出去了，收尾闸管不到。这里锁住
入口这道闸：周六、周日都不出报，回补与重跑用 ``--allow-weekend`` 放行。
"""

from __future__ import annotations

import datetime as dt

from src.main import _weekend_notice

CST = dt.timezone(dt.timedelta(hours=8))


def test_weekday_passes():
    assert _weekend_notice(dt.datetime(2026, 12, 11, 9, 30, tzinfo=CST), allow_weekend=False) == ""


def test_saturday_and_sunday_are_blocked():
    sat = _weekend_notice(dt.datetime(2026, 12, 12, 9, 30, tzinfo=CST), allow_weekend=False)
    sun = _weekend_notice(dt.datetime(2026, 12, 13, 9, 30, tzinfo=CST), allow_weekend=False)
    assert "周六" in sat and "不出报" in sat
    assert "周日" in sun and "不出报" in sun


def test_allow_weekend_lets_a_backfill_through():
    """回补与重跑不能被自己挡住。"""
    assert (
        _weekend_notice(dt.datetime(2026, 12, 12, 9, 30, tzinfo=CST), allow_weekend=True) == ""
    )
