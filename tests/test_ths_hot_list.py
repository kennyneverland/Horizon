# -*- coding: utf-8 -*-
"""同花顺热榜取数模块的单测（纯解析逻辑，不联网）。"""

from src.processing import ths_hot_list as hl


# ── hot_tag 解析 ──────────────────────────────────────────────
def test_parse_continuous_tag():
    r = hl.parse_hot_tag("连续41天上榜")
    assert r["streak_days"] == 41
    assert r["window_days"] == 41
    assert r["hits"] == 41
    assert r["presence"] == hl.PRESENCE_PERSISTENT


def test_parse_continuous_short_is_recurring():
    # 连续 3 天不到 5 天线，不算「持续在榜」
    r = hl.parse_hot_tag("连续3天上榜")
    assert r["streak_days"] == 3
    assert r["presence"] == hl.PRESENCE_RECURRING


def test_parse_frequent_tag():
    r = hl.parse_hot_tag("10天9次上榜")
    assert r["window_days"] == 10
    assert r["hits"] == 9
    assert r["streak_days"] is None
    assert r["presence"] == hl.PRESENCE_PERSISTENT


def test_parse_frequent_low_ratio_is_recurring():
    r = hl.parse_hot_tag("10天3次上榜")
    assert r["window_days"] == 10
    assert r["hits"] == 3
    assert r["presence"] == hl.PRESENCE_RECURRING


def test_parse_frequent_short_window_is_recurring():
    # 3天2次 = 67%，但窗口短于 5 天，两次就能刷满比例，不算持续
    r = hl.parse_hot_tag("3天2次上榜")
    assert r["window_days"] == 3
    assert r["hits"] == 2
    assert r["presence"] == hl.PRESENCE_RECURRING


def test_parse_frequent_five_days():
    r = hl.parse_hot_tag("5天4次上榜")
    assert r["window_days"] == 5
    assert r["hits"] == 4
    assert r["presence"] == hl.PRESENCE_PERSISTENT


def test_parse_missing_tag_is_emerging():
    for raw in (None, "", "   "):
        r = hl.parse_hot_tag(raw)
        assert r["streak_days"] is None
        assert r["window_days"] is None
        assert r["hits"] is None
        assert r["presence"] == hl.PRESENCE_EMERGING


def test_parse_unknown_tag_keeps_text():
    r = hl.parse_hot_tag("昨日上榜")
    assert r["presence"] == hl.PRESENCE_RECURRING
    assert r["unparsed"] == "昨日上榜"


# ── 涨停家数 ──────────────────────────────────────────────────
def test_parse_limit_up():
    assert hl.parse_limit_up("4家涨停") == 4
    assert hl.parse_limit_up("13家涨停") == 13
    assert hl.parse_limit_up(None) is None
    assert hl.parse_limit_up("") is None
    assert hl.parse_limit_up("无") is None


# ── 行整理 ────────────────────────────────────────────────────
def _raw(**kw):
    base = {
        "code": "885462",
        "name": "乳业",
        "order": 1,
        "hot_rank_chg": 0,
        "hot_tag": "5天4次上榜",
        "tag": "4家涨停",
        "rise_and_fall": 2.7169,
        "rate": "228565.5",
    }
    base.update(kw)
    return base


def test_normalize_row_full():
    r = hl.normalize_row(_raw())
    assert r["name"] == "乳业"
    assert r["code"] == "885462"
    assert r["order"] == 1
    assert r["heat"] == 228565.5  # 字符串要转 float
    assert r["change_pct"] == 2.7169
    assert r["limit_up_count"] == 4
    assert r["presence"] == hl.PRESENCE_PERSISTENT


def test_normalize_row_missing_fields():
    r = hl.normalize_row({"name": "某概念"})
    assert r["code"] is None
    assert r["order"] is None
    assert r["heat"] is None
    assert r["change_pct"] is None
    assert r["limit_up_count"] is None
    assert r["presence"] == hl.PRESENCE_EMERGING


def test_normalize_row_bad_numeric():
    r = hl.normalize_row(_raw(rate="--", rise_and_fall=None))
    assert r["heat"] is None
    assert r["change_pct"] is None


# ── 快照与排序语义 ────────────────────────────────────────────
def _rows():
    return [
        hl.normalize_row(_raw(name="乳业", order=1, hot_tag="5天4次上榜")),
        hl.normalize_row(
            _raw(name="DeepSeek概念", order=4, hot_tag=None, tag="13家涨停")
        ),
        hl.normalize_row(_raw(name="人形机器人", order=2, hot_tag="连续41天上榜")),
    ]


def test_build_snapshot_keeps_order_not_presence():
    """落盘必须保持同花顺原榜序，不能按 presence 重排。"""
    snap = hl.build_snapshot(_rows(), [], fetched_at="2026-12-11T17:00:00")
    assert [r["name"] for r in snap["concept"]] == ["乳业", "人形机器人", "DeepSeek概念"]
    assert snap["fetched_at"] == "2026-12-11T17:00:00"
    assert snap["industry"] == []


def test_sort_key_prefers_persistent():
    rows = _rows()
    ranked = sorted(rows, key=hl.sort_key)
    # 持续在榜排在首次上榜之前；同档内按 order
    assert ranked[-1]["name"] == "DeepSeek概念"
    assert [r["name"] for r in ranked[:2]] == ["乳业", "人形机器人"]


def test_compare_top_n_does_not_drop_emerging():
    """按 order 取前 N：首次上榜的概念不能因排序被挤出候选。"""
    snap = hl.build_snapshot(_rows(), [])
    members = {"concepts": {"人形机器人": {"member_count": 502}}}
    cmp = hl.compare_with_members(snap, members, top_n=3)
    names = [r["name"] for r in cmp["covered"] + cmp["missing"]]
    assert "DeepSeek概念" in names
    assert cmp["covered_n"] == 1
    assert cmp["missing_n"] == 2


def test_compare_top_n_truncates_by_order():
    snap = hl.build_snapshot(_rows(), [])
    cmp = hl.compare_with_members(snap, {"concepts": {}}, top_n=2)
    # order 1、2 入选，order 4 被截掉
    assert [r["name"] for r in cmp["missing"]] == ["乳业", "人形机器人"]


def test_compare_carries_hot_fields():
    snap = hl.build_snapshot(_rows(), [])
    cmp = hl.compare_with_members(snap, {"concepts": {}}, top_n=3)
    by_name = {r["name"]: r for r in cmp["missing"]}
    assert by_name["DeepSeek概念"]["hot_tag"] is None
    assert by_name["DeepSeek概念"]["presence"] == hl.PRESENCE_EMERGING
    assert by_name["DeepSeek概念"]["limit_up_count"] == 13


def test_fetch_rejects_unknown_kind():
    try:
        hl.fetch_hot_list("sector")
    except ValueError:
        return
    raise AssertionError("未知类型应抛 ValueError")
