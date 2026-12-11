# -*- coding: utf-8 -*-
"""题材筹码质量聚合（theme_tape）的单元测试。

本模块只算不判，所以测试全部钉在两件事上：读数对不对、缺字段有没有被补成 0。
补 0 会让「没采到」看起来像「零换手 / 没炸板」，是这类聚合最容易出的假信号。
"""

from __future__ import annotations

import pytest

from src.processing import theme_tape as tt


def _row(code, **kw):
    row = {"code": code, "name": code.split(".")[0]}
    row.update(kw)
    return row


def _four():
    """四只涨停：3 板 1 只、2 板 1 只、首板 2 只，其中 2 只开过板。"""
    return [
        _row(
            "600001.SH",
            boards="3",
            amount=100.0,
            turnover="12.5",
            open_times="0",
            first_seal="09:35",
            seal_amount=50.0,
            float_mv=1000.0,
        ),
        _row(
            "600002.SH",
            boards="2",
            amount=80.0,
            turnover="9.0",
            open_times="1",
            first_seal="10:10",
            seal_amount=20.0,
            float_mv=1000.0,
        ),
        _row(
            "600003.SH",
            boards="1",
            amount=60.0,
            turnover="6.0",
            open_times="0",
            first_seal="13:40",
            seal_amount=10.0,
            float_mv=1000.0,
        ),
        _row(
            "600004.SH",
            boards="1",
            amount=40.0,
            turnover="4.0",
            open_times="2",
            first_seal="14:30",
            seal_amount=5.0,
            float_mv=1000.0,
        ),
    ]


CODES = {"600001", "600002", "600003", "600004"}


class TestSealMinutes:
    def test_market_open_is_zero(self):
        assert tt._seal_minutes("09:30") == 0

    def test_afternoon(self):
        assert tt._seal_minutes("14:57") == 327

    def test_no_colon(self):
        assert tt._seal_minutes("0935") == 5

    def test_garbage_returns_none(self):
        assert tt._seal_minutes("") is None
        assert tt._seal_minutes("abc") is None
        assert tt._seal_minutes(None) is None

    def test_out_of_range_hour(self):
        assert tt._seal_minutes("25:00") is None


class TestNum:
    def test_percent_suffix(self):
        assert tt._num("5.23%") == 5.23

    def test_plain_float(self):
        assert tt._num(5.23) == 5.23

    def test_missing(self):
        assert tt._num(None) is None
        assert tt._num("") is None


class TestAggregateEmpty:
    def test_no_rows(self):
        out = tt.aggregate([], {"600001"})
        assert out["m"] == 0
        assert out["boards_dist"] == {}
        for key in (
            "boards_max",
            "head_turnover",
            "tail_turnover",
            "head_amount",
            "open_times_mean",
            "first_seal_median",
            "seal_ratio_mean",
            "head_amount_share",
            "broken_ratio",
            "tail_head_ratio",
        ):
            assert out[key] is None, key

    def test_no_code_overlap(self):
        out = tt.aggregate([_row("600001.SH")], {"600999"})
        assert out["m"] == 0


class TestAggregate:
    def test_head_order_boards_then_amount(self):
        out = tt.aggregate(_four(), CODES)
        assert out["head_names"] == ["600001", "600002", "600003"]

    def test_boards(self):
        out = tt.aggregate(_four(), CODES)
        assert out["boards_max"] == 3
        assert out["boards_dist"] == {"1": 2, "2": 1, "3+": 1}

    def test_first_seal_median(self):
        out = tt.aggregate(_four(), CODES)
        # 5 / 40 / 250 / 300 分钟，偶数个取中间两个的均值
        assert out["first_seal_median"] == 145.0

    def test_seal_ratio_mean(self):
        out = tt.aggregate(_four(), CODES)
        # 5% / 2% / 1% / 0.5%
        assert out["seal_ratio_mean"] == pytest.approx(2.125, abs=0.01)

    def test_open_times_mean(self):
        out = tt.aggregate(_four(), CODES)
        assert out["open_times_mean"] == 0.75

    def test_head_amount_share(self):
        out = tt.aggregate(_four(), CODES)
        # 头部 100+80+60=240，全部 280
        assert out["head_amount_share"] == 0.857

    def test_broken_ratio(self):
        out = tt.aggregate(_four(), CODES)
        # 002 开 1 次、004 开 2 次 -> 2/4
        assert out["broken_ratio"] == 0.5

    def test_tail_head_ratio(self):
        out = tt.aggregate(_four(), CODES)
        # 头部换手 (12.5+9+6)/3=9.17，尾部 4.0
        assert out["tail_head_ratio"] == 0.44

    def test_head_amount_share_needs_all_amounts(self):
        rows = _four()
        rows[3]["amount"] = None
        out = tt.aggregate(rows, CODES)
        # 分母少一只就会把占比算虚高，正好读成「比实际更扩散」，宁可留空
        assert out["head_amount_share"] is None
        # 头部成交额本身仍按有值的算，不被这一条拖成 None
        assert out["head_amount"] == 240.0

    def test_broken_ratio_ignores_missing_open_times(self):
        rows = _four()
        for row in rows:
            row["open_times"] = None
        out = tt.aggregate(rows, CODES)
        assert out["broken_ratio"] is None
        assert out["open_times_mean"] is None

    def test_tail_head_ratio_none_without_tail(self):
        rows = _four()[:3]
        out = tt.aggregate(rows, {"600001", "600002", "600003"})
        assert out["tail_head_ratio"] is None

    def test_code_suffix_is_normalized(self):
        out = tt.aggregate([_row("600001", amount=10.0)], {"600001"})
        assert out["m"] == 1


class TestDeltaAndPeak:
    def test_delta_needs_two_points(self):
        assert tt.delta_vs_prev([{"m": 5}]) is None

    def test_delta(self):
        assert tt.delta_vs_prev([{"m": 12}, {"m": 6}]) == -6.0

    def test_delta_missing_field(self):
        assert tt.delta_vs_prev([{"m": None}, {"m": 6}]) is None

    def test_vs_peak(self):
        assert tt.vs_peak([{"m": 12}, {"m": 16}, {"m": 6}]) == 0.375

    def test_vs_peak_zero_peak(self):
        assert tt.vs_peak([{"m": 0}, {"m": 0}]) is None

    def test_vs_peak_single_point(self):
        assert tt.vs_peak([{"m": 6}]) is None
