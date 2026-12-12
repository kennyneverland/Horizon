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


# ── 口径 v3：规模无关的富集判据 ────────────────────────────────────


def _flat_concept(n):
    """n 只成分股的概念；代码取 000000..，便于和涨停码直接对齐。"""
    return {
        "schema": 1,
        "concepts": {
            "测试概念": {
                "ths_name": "测试概念",
                "members": [
                    {"code": f"{i:06d}.SZ", "name": f"票{i}", "strength": None}
                    for i in range(n)
                ],
            }
        },
    }


def _stat(n, m, market_total):
    """n 只成分股里 m 只涨停、全市场 market_total 家涨停时的一份统计。"""
    hit = {f"{i:06d}" for i in range(m)}
    other = {f"9{i:05d}" for i in range(max(0, market_total - m))}
    return tm.concept_stats("测试概念", _flat_concept(n), hit | other)


class TestV3ScaleFree:
    def test_enrichment_is_scale_free(self):
        # 同样是 10% 的概念内涨停率，小概念和大概念的富集倍数应相同
        small = _stat(50, 5, 100)
        large = _stat(500, 50, 100)
        assert small["enrichment"] == pytest.approx(large["enrichment"], rel=1e-3)

    def test_enrichment_value(self):
        st = _stat(100, 10, 100)
        # 10% 除以全市场涨停率
        assert st["enrichment"] == pytest.approx(
            0.10 / (100 / tm.S_MARKET), rel=1e-3
        )

    def test_z_grows_with_sample_size(self):
        # 同样比例，样本越大越显著——这正是 C 线看不见的那半个维度
        assert _stat(500, 50, 100)["z_score"] > _stat(50, 5, 100)["z_score"]

    def test_stats_expose_universe(self):
        assert _stat(100, 10, 100)["market_universe"] == tm.S_MARKET

    def test_zero_market_total_leaves_none(self):
        st = tm.concept_stats("测试概念", _flat_concept(100), set())
        assert st["enrichment"] is None
        assert st["z_score"] is None


class TestJudgeV3:
    def test_resonance_on_real_quantum_day(self):
        # 12-09 量子科技：n=117、m=12、全市场 53 家
        assert tm.judge_v3(_stat(117, 12, 53))["level"] == tm.LEVEL_RESONANCE

    def test_parking_day_is_not_resonance(self):
        # 11-27 大盘普涨 304 家涨停、量子 10 家：富集只有 1.5 倍，是搭车不是共振
        verdict = tm.judge_v3(_stat(117, 10, 304))
        assert verdict["level"] == tm.LEVEL_WATCH

    def test_wide_concept_now_visible(self):
        # 人形机器人 11-30：n=502、m=57、全市场 226 家。
        # v2 因 N > N_MAX_FOR_C 直接不适用，v3 判得出共振。
        assert tm.judge_v3(_stat(502, 57, 226))["level"] == tm.LEVEL_RESONANCE

    def test_small_concept_rejected(self):
        verdict = tm.judge_v3(_stat(10, 3, 100))
        assert verdict["level"] == tm.LEVEL_NONE
        assert "样本不足" in verdict["reason"]

    def test_two_limit_up_rejected(self):
        verdict = tm.judge_v3(_stat(117, 2, 53))
        assert verdict["level"] == tm.LEVEL_NONE
        assert "绝对家数" in verdict["reason"]

    def test_missing_members(self):
        assert tm.judge_v3({"matched": 0, "member_count": 0})["level"] == tm.LEVEL_NONE

    def test_zero_market_total(self):
        st = tm.concept_stats("测试概念", _flat_concept(117), set())
        assert tm.judge_v3(st)["level"] == tm.LEVEL_NONE

    def test_v2_judge_is_independent(self):
        # 两套判据物理独立：12-10 量子 v2 观察、v3 共振，互不影响
        st = _stat(117, 6, 59)
        assert tm.judge(st)["level"] == tm.LEVEL_WATCH
        assert tm.judge_v3(st)["level"] == tm.LEVEL_RESONANCE

    def test_v3_carries_raw_readings(self):
        verdict = tm.judge_v3(_stat(117, 12, 53))
        assert verdict["m"] == 12
        assert verdict["n"] == 117
        assert verdict["enr"] > 10
        assert verdict["z"] > 10


class TestAlias:
    """alias 只做「题材名 -> 题材池当期叫法」，与 map 的职责分开。"""

    def test_missing_file_returns_empty(self, tmp_path):
        assert tm.load_alias(tmp_path / "nope.json") == {}

    def test_reads_alias_key(self, tmp_path):
        p = tmp_path / "m.json"
        p.write_text(json.dumps({"alias": {"机场": "航空机场"}}, ensure_ascii=False),
                     encoding="utf-8")
        assert tm.load_alias(p) == {"机场": "航空机场"}

    def test_ignores_map_key(self, tmp_path):
        # 只有 map 时不能把同花顺概念名当成题材池叫法返回
        p = tmp_path / "m.json"
        p.write_text(json.dumps({"map": {"机场": "机场"}}, ensure_ascii=False),
                     encoding="utf-8")
        assert tm.load_alias(p) == {}

    def test_resolve_pool_key(self):
        alias = {"机场": "航空机场"}
        assert tm.resolve_pool_key("机场", alias) == "航空机场"
        assert tm.resolve_pool_key(" 旅游 ", alias) == "旅游"
        assert tm.resolve_pool_key("机场", None) == "机场"
        assert tm.resolve_pool_key("", alias) == ""

