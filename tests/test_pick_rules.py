# -*- coding: utf-8 -*-
"""早报取股第 4、5 步：护栏剔除与 gain10 重排。"""

from src.processing import pick_rules


def test_a_ticker_with_no_data_keeps_its_place_and_earns_no_tag():
    """K 线取不到（501、网络错误）不是「10 日数据不足」，不该打那个标。

    标错的代价是读者以为这只票上市不久，而它可能只是当天行情接口 501。
    """
    names = ["甲（600000）", "乙（600001）"]
    out = pick_rules.order(names, {"甲（600000）": None}, frozenset())
    assert out == names


def test_short_history_is_tagged_because_it_would_otherwise_read_as_flat():
    """上市不满 11 根 K 线：不打标会被当成涨幅 0 混在中间。"""
    out = pick_rules.order(
        ["甲（600000）"], {"甲（600000）": {"short_history": True}}, frozenset()
    )
    assert out == ["甲（600000）" + pick_rules.SHORT_TAG]


def test_scored_names_sort_ahead_of_the_untagged_ones():
    stages = {
        "甲（600000）": {"gain10_num": 5.0, "gain10_ok": True, "limit_up": False},
        "乙（600001）": None,
        "丙（600002）": {"gain10_num": 20.0, "gain10_ok": True, "limit_up": False},
    }
    out = pick_rules.order(
        ["甲（600000）", "乙（600001）", "丙（600002）"], stages, frozenset()
    )
    assert out == ["丙（600002）", "甲（600000）", "乙（600001）"]
