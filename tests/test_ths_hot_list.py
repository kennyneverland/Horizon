# -*- coding: utf-8 -*-
"""同花顺热榜取数模块的单测（纯解析逻辑，不联网）。

判据是「新鲜度」：上榜历史越短越值得看。方向别搞反——
连续 41 天在榜是老面孔，不是加分项。
"""

from src.processing import ths_hot_list as hl


# ── hot_tag 解析：age_days 与新鲜度 ───────────────────────────
def test_parse_continuous_long_is_stale():
    r = hl.parse_hot_tag("连续41天上榜")
    assert r["streak_days"] == 41
    assert r["age_days"] == 41
    assert r["presence"] == hl.PRESENCE_STALE


def test_parse_continuous_short_is_fresh():
    r = hl.parse_hot_tag("连续3天上榜")
    assert r["age_days"] == 3
    assert r["presence"] == hl.PRESENCE_FRESH


def test_parse_very_long_streak_is_stale():
    # 连续 985 天 ≈ 榜单存在起就在，对共振没有信号
    r = hl.parse_hot_tag("连续985天上榜")
    assert r["age_days"] == 985
    assert r["presence"] == hl.PRESENCE_STALE


def test_parse_frequent_short_window_is_fresh():
    r = hl.parse_hot_tag("5天4次上榜")
    assert r["window_days"] == 5
    assert r["hits"] == 4
    assert r["age_days"] == 5
    assert r["presence"] == hl.PRESENCE_FRESH


def test_parse_frequent_mid_window_is_warming():
    r = hl.parse_hot_tag("10天9次上榜")
    assert r["age_days"] == 10
    assert r["presence"] == hl.PRESENCE_WARMING


def test_parse_frequent_window_boundary():
    # 20 天仍在升温档，21 天转常态
    assert hl.parse_hot_tag("20天3次上榜")["presence"] == hl.PRESENCE_WARMING
    assert hl.parse_hot_tag("21天5次上榜")["presence"] == hl.PRESENCE_STALE


def test_parse_missing_tag_is_fresh():
    for raw in (None, "", "   "):
        r = hl.parse_hot_tag(raw)
        assert r["age_days"] is None
        assert r["streak_days"] is None
        assert r["presence"] == hl.PRESENCE_FRESH


def test_parse_unknown_tag_keeps_text():
    r = hl.parse_hot_tag("昨日上榜")
    assert r["unparsed"] == "昨日上榜"
    assert r["age_days"] is None


# ── 涨停家数 ──────────────────────────────────────────────────
def test_parse_limit_up():
    assert hl.parse_limit_up("4家涨停") == 4
    assert hl.parse_limit_up("13家涨停") == 13
    assert hl.parse_limit_up(None) is None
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
    assert r["heat"] == 228565.5
    assert r["change_pct"] == 2.7169
    assert r["limit_up_count"] == 4
    assert r["age_days"] == 5
    assert r["presence"] == hl.PRESENCE_FRESH


def test_normalize_row_missing_fields():
    r = hl.normalize_row({"name": "某概念"})
    assert r["code"] is None
    assert r["heat"] is None
    assert r["age_days"] is None
    assert r["presence"] == hl.PRESENCE_FRESH


def test_normalize_row_bad_numeric():
    r = hl.normalize_row(_raw(rate="--", rise_and_fall=None))
    assert r["heat"] is None
    assert r["change_pct"] is None


# ── 排序语义 ──────────────────────────────────────────────────
def _rows():
    return [
        hl.normalize_row(_raw(name="乳业", order=1, hot_tag="5天4次上榜")),
        hl.normalize_row(
            _raw(name="DeepSeek概念", order=4, hot_tag=None, tag="13家涨停")
        ),
        hl.normalize_row(_raw(name="人形机器人", order=2, hot_tag="连续41天上榜")),
        hl.normalize_row(_raw(name="半导体", order=3, hot_tag="连续985天上榜")),
    ]


def test_sort_key_prefers_fresh_over_stale():
    """新鲜度优先：首次上榜 > 5天4次 > 连续41天 > 连续985天。"""
    ranked = [r["name"] for r in sorted(_rows(), key=hl.sort_key)]
    assert ranked == ["DeepSeek概念", "乳业", "人形机器人", "半导体"]


def test_stale_is_not_priority():
    """方向回归：长期霸榜必须排在新上榜之后，不能反过来。"""
    rows = [
        hl.normalize_row(_raw(name="老面孔", order=1, hot_tag="连续349天上榜")),
        hl.normalize_row(_raw(name="新面孔", order=9, hot_tag="3天2次上榜")),
    ]
    ranked = [r["name"] for r in sorted(rows, key=hl.sort_key)]
    assert ranked[0] == "新面孔"


def test_build_snapshot_keeps_order_not_presence():
    """落盘保持同花顺原榜序：Top N 的语义是热度前 N，不能被重排。"""
    snap = hl.build_snapshot(_rows(), [], fetched_at="2026-12-11T17:00:00")
    assert [r["name"] for r in snap["concept"]] == [
        "乳业",
        "人形机器人",
        "半导体",
        "DeepSeek概念",
    ]


def test_compare_top_n_does_not_drop_fresh():
    snap = hl.build_snapshot(_rows(), [])
    members = {"concepts": {"人形机器人": {"member_count": 502}}}
    cmp = hl.compare_with_members(snap, members, top_n=4)
    names = [r["name"] for r in cmp["covered"] + cmp["missing"]]
    assert "DeepSeek概念" in names
    assert cmp["covered_n"] == 1
    assert cmp["missing_n"] == 3


def test_compare_top_n_truncates_by_order():
    snap = hl.build_snapshot(_rows(), [])
    cmp = hl.compare_with_members(snap, {"concepts": {}}, top_n=2)
    assert [r["name"] for r in cmp["missing"]] == ["乳业", "人形机器人"]


def test_compare_carries_freshness_fields():
    snap = hl.build_snapshot(_rows(), [])
    cmp = hl.compare_with_members(snap, {"concepts": {}}, top_n=4)
    by_name = {r["name"]: r for r in cmp["missing"]}
    assert by_name["DeepSeek概念"]["presence"] == hl.PRESENCE_FRESH
    assert by_name["DeepSeek概念"]["age_days"] is None
    assert by_name["DeepSeek概念"]["limit_up_count"] == 13
    assert by_name["半导体"]["presence"] == hl.PRESENCE_STALE


def test_fetch_rejects_unknown_kind():
    try:
        hl.fetch_hot_list("sector")
    except ValueError:
        return
    raise AssertionError("未知类型应抛 ValueError")
