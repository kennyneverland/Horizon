# -*- coding: utf-8 -*-
"""2026-12-23 活跃档「刚动」：ST／追高／高位硬闸门与 full_members 成员校验。"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("post_market", ROOT / "scripts" / "post_market.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)


def _read(stocks):
    return {"focus": {"活跃": [{"theme": "量子科技", "stocks": stocks}]}}


def test_drop_st_and_chasing_active():
    read = _read([
        {"name": "*ST测试", "role": ""},
        {"name": "二连板", "board": "2连板", "tag": "2连板"},
        {"name": "十日过热", "gain10": "+20.0%", "gain60": "+10.0%", "from_high": "-20.0%"},
        {"name": "六十日过热", "gain10": "+5.0%", "gain60": "+40.0%", "from_high": "-20.0%"},
        {"name": "贴近高点", "gain10": "+5.0%", "gain60": "+10.0%", "from_high": "-2.0%"},
        {"name": "首板合格", "board": "首板", "tag": "首板"},
        {"name": "非涨停合格", "today": "+5.2%", "gain10": "+8.0%", "gain60": "+12.0%", "from_high": "-20.0%"},
    ])
    pm._drop_st_and_chasing_focus({}, read)
    names = [s["name"] for s in read["focus"]["活跃"][0]["stocks"]]
    assert names == ["首板合格", "非涨停合格"]


def test_st_dropped_in_other_buckets():
    read = {"focus": {"主线": [{"theme": "x", "stocks": [{"name": "ST退市"}, {"name": "正常股"}]}]}}
    pm._drop_st_and_chasing_focus({}, read)
    assert [s["name"] for s in read["focus"]["主线"][0]["stocks"]] == ["正常股"]


def test_full_members_allowed_by_member_check():
    payload = {"theme_watch": [{"theme": "量子科技", "members": [{"name": "涨停股"}],
                               "full_members": [{"name": "补位股", "source": "ths_full"}]}]}
    read = _read([{"name": "补位股"}, {"name": "非成员"}])
    pm._drop_nonmember_focus(payload, read)
    assert [s["name"] for s in read["focus"]["活跃"][0]["stocks"]] == ["补位股"]


@pytest.mark.parametrize("text,expected", [("首板", False), ("3连板", True), ("2天1板", False), ("3天2板", True), ("", False)])
def test_boards_at_least_two(text, expected):
    assert pm._boards_at_least_two(text) is expected


def test_st_name_detection():
    assert pm._is_st_name("*ST测试")
    assert pm._is_st_name("ST 测试")
    assert not pm._is_st_name("正常股")
