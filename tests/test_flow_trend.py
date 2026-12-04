# -*- coding: utf-8 -*-
"""\u677f\u5757\u8d44\u91d1\u8fde\u7eed\u5929\u6570\u4e0e\u52a0\u901f\u5ea6\u3002

\u8fde\u7eed\u5929\u6570\u5199\u9519\u4e00\u5929\uff0c\u6a21\u578b\u5c31\u4f1a\u628a\u300c\u4e00\u5929\u51c0\u6d41\u51fa\u300d\u5199\u6210\u300c\u6301\u7eed\u6d41\u51fa\u300d\uff1b\u7f3a\u6570\u636e\u7684\u65e5\u5b50\u88ab\u5f53\u6210 0\uff0c\u53c8\u4f1a\u628a\u4e2d\u65ad\u5199\u6210\u53cd\u5411\u3002
"""
from scripts.post_market import _flow_trend


def day(date, inflow=None, outflow=None):
    return {
        "date": date,
        "board_in": [{"name": k, "amount": v} for k, v in (inflow or {}).items()],
        "board_out": [{"name": k, "amount": v} for k, v in (outflow or {}).items()],
    }


def test_three_days_inflow_with_acceleration():
    hist = [
        day("d1", {"\u534a\u5bfc\u4f53": 30.0}),
        day("d2", {"\u534a\u5bfc\u4f53": 20.0}),
        day("d3", {"\u534a\u5bfc\u4f53": 10.0}),
    ]
    row = _flow_trend(hist)["boards"][0]
    assert row["in_streak"] == 3
    assert row["out_streak"] == 0
    assert row["net_accel"] == 10.0
    assert row["series"] == [30.0, 20.0, 10.0]


def test_missing_yesterday_breaks_acceleration_not_as_zero():
    hist = [
        day("d1", {"\u534a\u5bfc\u4f53": 30.0}),
        day("d2", {}),
        day("d3", {"\u534a\u5bfc\u4f53": 10.0}),
    ]
    row = _flow_trend(hist)["boards"][0]
    assert row["series"] == [30.0, None, 10.0]
    assert row["in_streak"] == 1
    assert row["net_accel"] is None
    assert row["absent_days"] == 1


def test_reversal_counts_one_day_only():
    hist = [
        day("d1", outflow={"\u5316\u5de5": -5.0}),
        day("d2", {"\u5316\u5de5": 10.0}),
        day("d3", {"\u5316\u5de5": 20.0}),
    ]
    row = _flow_trend(hist)["boards"][0]
    assert row["out_streak"] == 1
    assert row["in_streak"] == 0
    assert row["net_accel"] == -15.0


def test_count_reports_real_days():
    hist = [day("d1", {"A": 1.0}), day("d2", {"A": 2.0})]
    out = _flow_trend(hist)
    assert out["count"] == 2
    assert out["days"] == ["d1", "d2"]
