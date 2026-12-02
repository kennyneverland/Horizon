"""2028 年休市表：只有元旦一天，而且是惯例预填。

2028-01-01 是周六，元旦按近年做法放 1/1—1/3，落在工作日的只有 1/3（周一）。
其余六段依赖农历与调休，等国办 2028 年放假通知（预计 2027 年 11—12 月）再补。
这一条钉住的是「预填要能被认出来」：``PROVISIONAL_DAYS`` 里必须留着它，通知
发布后逐条核对完再从那里删掉。
"""

from __future__ import annotations

import src.processing.market_calendar as calendar


# --- market_calendar：2028 元旦是按惯例预填的 ------------------------------


def test_2028_new_year_is_prefilled_as_closed():
    """2028-01-01 是周六，元旦放 1/1—1/3，落在工作日的只有 1/3（周一）。"""
    assert calendar.reason("2028-01-03") == "元旦"
    assert calendar.known("2028-01-03") is True


def test_2028_prefill_is_marked_provisional():
    """预填的日期单独标出来：通知发布后要逐条核对，不能当成已确认的事实。"""
    assert "2028-01-03" in calendar.PROVISIONAL_DAYS
    assert "2027-10-01" not in calendar.PROVISIONAL_DAYS


def test_2028_prev_trading_day_skips_the_prefilled_holiday():
    """2028-01-04（周二）的上一交易日是 2027-12-31，不是被预填的 1/3。

    这条是 2028 表为空的直接后果：不预填时 ``_prev_trading_day`` 会返回
    20280103，拿一个休市日当基线，比较整个偏一天。
    """
    import src.processing.opening as opening

    assert opening._prev_trading_day("20280104") == "20271231"
