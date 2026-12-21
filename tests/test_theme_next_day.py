# -*- coding: utf-8 -*-
"""题材次日盘面校验的单元测试。"""

from __future__ import annotations

import json

import pytest

from src.processing import theme_next_day as tnd


def _members(codes):
    return {"members": [{"code": c, "name": c} for c in codes]}


CONCEPT_MEMBERS = {"concepts": {"量子科技": _members(["600001", "600002", "600003", "600004"])}}
THEME_MAP = {
    "map": {"数字经济(量子科技)": "量子科技"},
    "alias": {"机场": "航空机场", "数字经济(量子科技)": "量子科技"},
    "width_note": {"cover": {"数字经济(量子科技)": {"tier": "main"}}},
}
POOL = {
    "themes": {
        "量子科技": _members(["600001", "600002"]),
        "航空机场": _members(["600010", "600011"]),
        "芯片概念": _members(["600020", "600021"]),
        "农业种植": _members(["600030"]),
    }
}


def _resolved(**kwargs):
    base = dict(
        concepts=CONCEPT_MEMBERS["concepts"],
        theme_map=THEME_MAP["map"],
        alias=THEME_MAP["alias"],
        pool=POOL["themes"],
    )
    base.update(kwargs)
    return base


class TestResolveMembers:
    def test_ths_concept_wins(self):
        r = tnd.resolve_members("数字经济(量子科技)", **_resolved())
        assert r["source"] == "ths"
        assert r["concept"] == "量子科技"
        assert r["board_members"] == 4
        # lianban 家数取题材池同名题材（量子科技 2 只），比值 4/2
        assert r["lianban_members"] == 2
        assert r["ratio"] == 2.0

    def test_composite_union(self):
        concepts = {"A": _members(["600001", "600002"]), "B": _members(["600002", "600003"])}
        composite = {"X": {"concepts": ["A", "B"], "note": "合成口径"}}
        r = tnd.resolve_members(
            "X", concepts=concepts, composite=composite,
            pool={"X": _members(["600001", "600002", "600003", "600004"])},
        )
        assert r["source"] == "ths"
        assert r["concept"] == "A+B"
        assert r["codes"] == {"600001", "600002", "600003"}
        assert r["board_members"] == 3
        assert r["ratio"] == 0.75

    def test_alias_resolves_pool_key(self):
        r = tnd.resolve_members("机场", **_resolved())
        assert r["source"] == "pool"
        assert r["pool_key"] == "航空机场"
        assert r["board_members"] == 2
        # 两侧同源，比值留空而不是印 1.0
        assert r["ratio"] is None

    def test_normalized_name_hits_pool(self):
        r = tnd.resolve_members("芯片", **_resolved())
        assert r["source"] == "pool"
        assert r["pool_key"] == "芯片概念"
        assert "归一化名" in r["note"]

    def test_unresolved_returns_empty(self):
        r = tnd.resolve_members("虚拟人", **_resolved())
        assert r["source"] == "unresolved"
        assert r["codes"] == set()
        assert r["board_members"] == 0
        assert r["lianban_members"] is None

    def test_theme_name_is_concept_itself(self):
        # 题材名直接就是成员表里的概念（人形机器人、DeepSeek应用、华为昇腾）：
        # 不经过 map 也要能取到成员，否则「题材在动、回验取空」。
        r = tnd.resolve_members("量子科技", **_resolved())
        assert r["source"] == "ths"
        assert r["concept"] == "量子科技"
        assert r["board_members"] == 4
        assert "题材名即成员表概念" in r["note"]

    def test_map_wins_over_self_name(self):
        # 名字本身在成员表，但 map 把它指向另一个概念时，仍以 map 为准
        concepts = {
            "甲概念": _members(["600100"]),
            "乙概念": _members(["600200", "600201"]),
        }
        r = tnd.resolve_members(
            "甲概念",
            concepts=concepts,
            theme_map={"甲概念": "乙概念"},
            alias={},
            pool={},
        )
        assert r["source"] == "ths"
        assert r["concept"] == "乙概念"
        assert r["board_members"] == 2

    def test_no_substring_matching(self):
        # 农业 与 农业种植 是不同物，不许包含匹配
        r = tnd.resolve_members("农业", **_resolved())
        assert r["source"] == "unresolved"
        assert r["codes"] == set()

    def test_empty_name(self):
        r = tnd.resolve_members("", **_resolved())
        assert r["source"] == "unresolved"
        assert r["note"] == "题材名为空"


    def test_alias_then_map_second_lookup(self):
        """原名没有映射、归一名有映射时，走归一名对应的板块口径。

        「算力」在 map 里没有条目，alias 把它归一到「算力概念」，
        而「算力概念」有映射。这样不必为历史叫法再写一条 map 条目——
        同一概念两个 key 迟早对不上。
        """
        r = tnd.resolve_members(
            "算力",
            concepts={"东数西算(算力)": _members(["600001", "600002", "600003"])},
            theme_map={"算力概念": "东数西算(算力)"},
            alias={"算力": "算力概念"},
            pool={"算力概念": _members(["600001", "600002"])},
        )
        assert r["source"] == "ths"
        assert r["concept"] == "东数西算(算力)"
        assert r["board_members"] == 3
        assert r["lianban_members"] == 2
        assert r["ratio"] == 1.5

    def test_original_name_mapping_wins_over_alias(self):
        """原名有映射时，不被归一名的映射覆盖。"""
        r = tnd.resolve_members(
            "机场",
            concepts={"机场": _members(["600001"]), "航空机场": _members(["600002"])},
            theme_map={"机场": "机场", "航空机场": "航空机场"},
            alias={"机场": "航空机场"},
            pool={"航空机场": _members(["600001", "600002"])},
        )
        assert r["concept"] == "机场"
        assert r["board_members"] == 1


class TestCheckOne:
    def _resolved_ths(self):
        return tnd.resolve_members("数字经济(量子科技)", **_resolved())

    def test_amplified_when_two_and_up(self):
        row = tnd.check_one(
            self._resolved_ths(),
            next_codes={"600001", "600002", "600003"},
            prev_codes={"600001"},
            market_total=60,
            tier="main",
        )
        assert row["next_limit_up"] == 3
        assert row["prev_limit_up"] == 1
        assert row["delta"] == 2
        assert row["verdict"] == tnd.VERDICT_AMPLIFIED
        assert row["in_main_reading"] is True
        # 两个分母不同：概念内涨停率用成员数，占比用全市场涨停
        assert row["in_concept_rate"] == pytest.approx(0.75)
        assert row["market_share"] == pytest.approx(0.05)

    def test_single_limit_up_is_flat(self):
        row = tnd.check_one(
            self._resolved_ths(), next_codes={"600001"}, prev_codes=set(), market_total=60
        )
        assert row["next_limit_up"] == 1
        assert row["verdict"] == tnd.VERDICT_FLAT

    def test_same_as_prev_is_flat(self):
        row = tnd.check_one(
            self._resolved_ths(),
            next_codes={"600001", "600002"},
            prev_codes={"600001", "600002"},
            market_total=60,
        )
        assert row["delta"] == 0
        assert row["verdict"] == tnd.VERDICT_FLAT

    def test_missing_prev_day_leaves_delta_empty(self):
        # 没有前一日数据 ≠ 前一日零家涨停：差值与判定都不许按 0 处理
        row = tnd.check_one(
            self._resolved_ths(),
            next_codes={"600001", "600002"},
            prev_codes=None,
            market_total=60,
        )
        assert row["prev_limit_up"] is None
        assert row["delta"] is None
        assert row["verdict"] == tnd.VERDICT_AMPLIFIED

    def test_suspended_is_absent(self):
        row = tnd.check_one(
            self._resolved_ths(), next_codes={"600001"}, prev_codes=set(), tier="suspended"
        )
        assert row["verdict"] == tnd.VERDICT_ABSENT
        assert row["in_main_reading"] is False

    def test_insufficient_still_counts_but_not_in_main_reading(self):
        row = tnd.check_one(
            self._resolved_ths(),
            next_codes={"600001", "600002"},
            prev_codes=set(),
            market_total=60,
            tier="insufficient",
        )
        assert row["verdict"] == tnd.VERDICT_AMPLIFIED
        assert row["in_main_reading"] is False

    def test_reference_is_in_main_reading(self):
        row = tnd.check_one(
            self._resolved_ths(),
            next_codes={"600001", "600002"},
            prev_codes=set(),
            market_total=60,
            tier="reference",
        )
        assert row["in_main_reading"] is True

    def test_no_members_is_absent(self):
        r = tnd.resolve_members("虚拟人", **_resolved())
        row = tnd.check_one(r, next_codes={"600001"}, prev_codes=set())
        assert row["verdict"] == tnd.VERDICT_ABSENT


def _write_day(root, day, codes):
    d = root / "zt_pool"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.json").write_text(
        json.dumps({"date": day, "rows": [{"code": c, "name": c} for c in codes]},
                   ensure_ascii=False),
        encoding="utf-8",
    )


def _write_tables(root):
    (root / "ths_concept_members.json").write_text(
        json.dumps(CONCEPT_MEMBERS, ensure_ascii=False), encoding="utf-8")
    (root / "ths_theme_map.json").write_text(
        json.dumps(THEME_MAP, ensure_ascii=False), encoding="utf-8")
    (root / "pool.json").write_text(json.dumps(POOL, ensure_ascii=False), encoding="utf-8")


class TestCheckThemes:
    def _run(self, tmp_path, themes, prev="2026-12-10", nxt="2026-12-11"):
        _write_tables(tmp_path)
        _write_day(tmp_path, prev, ["600001", "600020"])
        _write_day(tmp_path, nxt, ["600001", "600002", "600020", "600021", "699999"])
        return tnd.check_themes(
            themes,
            nxt,
            prev_date=prev,
            zt_dir=tmp_path / "zt_pool",
            pool_path=tmp_path / "pool.json",
            map_path=tmp_path / "ths_theme_map.json",
            members_path=tmp_path / "ths_concept_members.json",
        )

    def test_distribution_and_totals(self, tmp_path):
        res = self._run(tmp_path, ["数字经济(量子科技)", "芯片"])
        assert res["market_total"] == 5
        assert res["prev_market_total"] == 2
        assert res["themes"] == 2
        assert res["distribution"][tnd.VERDICT_AMPLIFIED] == 2

    def test_aggregate_name_is_skipped(self, tmp_path):
        res = self._run(tmp_path, ["其他", "数字经济(量子科技)"])
        assert [r["theme"] for r in res["rows"]] == ["数字经济(量子科技)"]
        assert res["warnings"] == []

    def test_unresolved_goes_to_warnings(self, tmp_path):
        res = self._run(tmp_path, ["虚拟人"])
        assert res["distribution"][tnd.VERDICT_ABSENT] == 1
        assert any("虚拟人" in w for w in res["warnings"])

    def test_fallback_to_pool_is_reported(self, tmp_path):
        res = self._run(tmp_path, ["芯片"])
        assert res["rows"][0]["source"] == "pool"
        assert any("回退题材池" in w for w in res["warnings"])

    def test_missing_prev_pool_leaves_delta_none(self, tmp_path):
        _write_tables(tmp_path)
        _write_day(tmp_path, "2026-12-11", ["600001", "600002"])
        res = tnd.check_themes(
            ["数字经济(量子科技)"],
            "2026-12-11",
            prev_date="2026-12-04",  # 该日无涨停池文件
            zt_dir=tmp_path / "zt_pool",
            pool_path=tmp_path / "pool.json",
            map_path=tmp_path / "ths_theme_map.json",
            members_path=tmp_path / "ths_concept_members.json",
        )
        assert res["rows"][0]["prev_limit_up"] is None
        assert res["prev_market_total"] is None

    def test_tier_read_from_cover(self, tmp_path):
        res = self._run(tmp_path, ["数字经济(量子科技)"])
        assert res["rows"][0]["tier"] == "main"

    def test_dump_writes_payload(self, tmp_path):
        res = self._run(tmp_path, ["数字经济(量子科技)"])
        path = tnd.dump("2026-12-11", res, tmp_path / "out")
        assert path is not None and path.exists()
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert doc["date"] == "2026-12-11"
        assert doc["next_date"] == "2026-12-11"
        assert len(doc["rows"]) == 1


class TestGatedThemes:
    def test_reads_only_gated_rows(self, tmp_path):
        p = tmp_path / "20261214.jsonl"
        rows = [
            {"id": "a", "gated": True, "themes": ["量子科技", "旅游"]},
            {"id": "b", "gated": False, "themes": ["芯片"]},
            {"id": "c", "themes": ["机器人"]},
            {"id": "d", "gated": True, "themes": ["量子科技"]},
        ]
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                     encoding="utf-8")
        assert tnd.gated_themes(p) == ["量子科技", "旅游"]

    def test_missing_file_returns_empty(self, tmp_path):
        assert tnd.gated_themes(tmp_path / "nope.jsonl") == []


def test_benchmark_themes_resolve_from_shipped_tables():
    """三条基准样本必须能从仓库现表解析到（DeepSeek / 人形机器人 / 华为昇腾）。"""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    from src.processing import ths_members as th

    members_doc = th.load_members(root / "data" / "ths_concept_members.json")
    concepts = (members_doc or {}).get("concepts") or {}
    theme_map = th.load_theme_map(root / "data" / "ths_theme_map.json")
    alias = th.load_alias(root / "data" / "ths_theme_map.json")
    pool = tnd.load_pool(root / "data" / "theme_pool" / "pool.json")
    composite = th.load_composite(root / "data" / "ths_theme_map.json")
    r = tnd.resolve_members(
        "物理AI", concepts=concepts, theme_map=theme_map, alias=alias, pool=pool,
        composite=composite,
    )
    assert r["source"] == "ths", "物理AI"
    assert r["concept"] == "多模态AI+无人驾驶", "物理AI"
    assert r["board_members"] == 531, "物理AI"
    for name in ("DeepSeek应用", "人形机器人", "华为昇腾"):
        r = tnd.resolve_members(
            name, concepts=concepts, theme_map=theme_map, alias=alias, pool=pool
        )
        assert r["source"] == "ths", name
        assert r["concept"] == name, name
        assert r["board_members"] > 0, name
