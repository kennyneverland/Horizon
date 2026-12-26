# -*- coding: utf-8 -*-
"""资金承载标注：只记指标，不改入选与排序。"""

from src.processing.member_profile import (
    CARRY_BUSINESS,
    CARRY_FUNDS,
    carry_mark,
    carry_marks,
)


def test_a_named_business_carries_the_theme():
    assert carry_mark("芯片设计61.0%、封装测试20.0%") == CARRY_BUSINESS


def test_the_residual_bucket_alone_is_funds():
    """「其他90.0%」说不出做什么生意，留在题材里靠的是资金，不是主营。"""
    assert carry_mark("其他90.0%") == CARRY_FUNDS


def test_a_thin_named_share_is_funds():
    assert carry_mark("IDC租赁12.0%、其他88.0%") == CARRY_FUNDS


def test_the_threshold_itself_stays_business():
    """恰好压线不算资金：判据是「低于」，不是「不高于」。"""
    assert carry_mark("算力服务30.0%、其他70.0%") == CARRY_BUSINESS


def test_a_missing_profile_is_unknown_not_funds():
    """画像是取不到，不是主营小——不能拿缺数据当成「靠资金」。"""
    assert carry_mark("") == ""
    assert carry_mark("   ") == ""
    assert carry_marks(["旋极信息（300324）"], {}) == {}


def test_marks_keep_the_order_they_were_given():
    members = ["甲（000001）", "乙（000002）", "丙（000003）"]
    profiles = {
        "甲（000001）": "芯片设计61.0%",
        "乙（000002）": "其他90.0%",
        "丙（000003）": "IDC租赁12.0%、其他88.0%",
    }
    marks = carry_marks(members, profiles)
    assert list(marks) == members
    assert marks == {
        "甲（000001）": CARRY_BUSINESS,
        "乙（000002）": CARRY_FUNDS,
        "丙（000003）": CARRY_FUNDS,
    }


def test_carry_suffix_is_shown_only_for_funds():
    from src.ai.summarizer import _carry_suffix

    theme = {"carry": {"甲（000001）": "主营", "乙（000002）": "资金"}}
    assert _carry_suffix(theme, "甲") == ""
    assert _carry_suffix(theme, "乙") == "（主营无对应，属资金承载）"
    assert _carry_suffix(theme, "丙") == ""
