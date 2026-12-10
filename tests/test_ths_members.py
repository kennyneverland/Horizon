# -*- coding: utf-8 -*-
"""同花顺概念成员表与共振口径 v2 的单元测试。"""

from __future__ import annotations

import json

import pytest

from src.processing import ths_members as tm


def _doc(members):
    return {"schema": 1, "concepts": {"测试概念": {"ths_name": "测试概念", "members": members}}}


def _members(n, prefix="6000"):
    return [
        {"code": f"{prefix}{i:02d}.SH", "name": f"票{i}", "strength": None, "desc": ""}
        for i in range(n)
    ]


class TestJudge:
    def test_resonance_when_rate_and_floor_met(self):
        # 100 只成员、10 只涨停 -> C=10%、m=10
        st = {"matched": 10, "member_count": 100, "in_concept_rate": 0.10}
        assert tm.judge(st)["level"] == tm.LEVEL_RESONANCE

    def test_watch_when_rate_ok_but_count_below_floor(self):
        # 50 只成员、5 只涨停 -> C=10% 但 m=5 < 8
        st = {"matched": 5, "member_count": 50, "in_concept_rate": 0.10}
        verdict = tm.judge(st)
        assert verdict["level"] == tm.LEVEL_WATCH
        assert "家数不足" in verdict["reason"]

    def test_watch_between_thresholds(self):
        st = {"matched": 7, "member_count": 100, "in_concept_rate": 0.07}
        assert tm.judge(st)["level"] == tm.LEVEL_WATCH

    def test_none_below_watch(self):
        st = {"matched": 3, "member_count": 100, "in_concept_rate": 0.03}
        assert tm.judge(st)["level"] == tm.LEVEL_NONE

    def test_missing_members_returns_none(self):
        st = {"matched": 0, "member_count": 0, "in_concept_rate": 0.0}
        verdict = tm.judge(st)
        assert verdict["level"] == tm.LEVEL_NONE
        assert "成员表缺失" in verdict["reason"]

    def test_rate_boundary_is_inclusive(self):
        # 恰好 10% 应判共振，不应因浮点误差落到观察
        st = {"matched": 12, "member_count": 117, "in_concept_rate": 12 / 117}
        assert tm.judge(st)["level"] == tm.LEVEL_RESONANCE


class TestConceptStats:
    def test_two_denominators(self):
        doc = _doc(_members(100))
        codes = {f"6000{i:02d}" for i in range(10)} | {f"9999{i:02d}" for i in range(90)}
        st = tm.concept_stats("测试概念", doc, codes)
        assert st["member_count"] == 100
        assert st["matched"] == 10
        # C 用成员数做分母
        assert st["in_concept_rate"] == pytest.approx(0.10)
        # A 用全市场涨停做分母
        assert st["market_total"] == 100
        assert st["market_share"] == pytest.approx(0.10)

    def test_market_share_comparable_flag(self):
        doc = _doc(_members(100))
        small = {f"6000{i:02d}" for i in range(5)}
        st = tm.concept_stats("测试概念", doc, small)
        assert st["market_share_comparable"] is False
        big = {f"6000{i:02d}" for i in range(5)} | {f"9999{i:02d}" for i in range(80)}
        assert tm.concept_stats("测试概念", doc, big)["market_share_comparable"] is True
        # 边界锁在 M_STAR_DENOM=40：2/M >= 5% 等价于 M <= 40，40 是最后一档不可比
        edge = {f"6000{i:02d}" for i in range(5)} | {f"9999{i:02d}" for i in range(34)}
        assert tm.concept_stats("测试概念", doc, edge)["market_share_comparable"] is False
        edge_ok = {f"6000{i:02d}" for i in range(5)} | {f"9999{i:02d}" for i in range(35)}
        assert (
            tm.concept_stats("测试概念", doc, edge_ok)["market_share_comparable"] is True
        )

    def test_unknown_concept_returns_zero(self):
        st = tm.concept_stats("不存在的概念", _doc(_members(10)), {"600000"})
        assert st["member_count"] == 0
        assert st["matched"] == 0
        assert st["in_concept_rate"] == 0.0

    def test_levels_filter_by_strength(self):
        members = _members(10)
        members[0]["strength"] = "core"
        members[1]["strength"] = "nominal"
        doc = _doc(members)
        codes = {"600000", "600001"}
        assert tm.concept_stats("测试概念", doc, codes, levels=("core",))["matched"] == 1
        assert tm.concept_stats("测试概念", doc, codes)["matched"] == 2


class TestCodeNorm:
    def test_suffixes_stripped(self):
        assert tm._norm_code("688027.SH") == "688027"
        assert tm._norm_code("000555.SZ") == "000555"
        assert tm._norm_code("920640.BJ") == "920640"
        assert tm._norm_code("600000") == "600000"
        assert tm._norm_code(None) == ""

    def test_limit_up_code_set_from_rows(self):
        rows = [{"code": "600000"}, {"code": "000001"}, {"code": ""}, {}]
        assert tm.limit_up_code_set(rows) == {"600000", "000001"}


class TestLoading:
    def test_missing_members_file_returns_empty(self, tmp_path):
        doc = tm.load_members(tmp_path / "nope.json")
        assert doc["concepts"] == {}

    def test_missing_theme_map_returns_empty(self, tmp_path):
        assert tm.load_theme_map(tmp_path / "nope.json") == {}

    def test_theme_map_roundtrip(self, tmp_path):
        p = tmp_path / "map.json"
        p.write_text(json.dumps({"map": {"量子科技": "量子科技"}}, ensure_ascii=False), encoding="utf-8")
        m = tm.load_theme_map(p)
        assert tm.resolve_concept("量子科技", m) == "量子科技"
        assert tm.resolve_concept("量子通信", m) is None

    def test_real_members_file_loads(self):
        doc = tm.load_members()
        block = doc["concepts"].get("量子科技")
        if not block:
            pytest.skip("本地无成员表")
        assert block["member_count"] == len(block["members"])
        assert block["member_count"] > 100
        assert all(m["strength"] is None for m in block["members"])
