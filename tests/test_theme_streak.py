# -*- coding: utf-8 -*-
"""题材连续强度：概念口径（C）的接管与去重。

盯三件事：
  · 有成员表 + 涨停代码时，题材走概念口径，m 由「成分股 ∩ 涨停」算，
    不看 lianban 当天有没有把它归类；
  · 行业口径算不出 C，字段必须留空，不能拿行业占比冒充；
  · 别名去重只在概念已覆盖时生效，避免同一批票以两个口径各出现一次。
"""

from __future__ import annotations

from src.processing.theme_streak import compute_streaks

CODES = ["00000%d" % i for i in range(1, 11)]


def _members():
    return {
        "concepts": {
            "量子科技": {
                "member_count": len(CODES),
                "members": [{"code": c, "name": "票" + c} for c in CODES],
            }
        }
    }


def _doc(date, themes, limit_up=59):
    return {
        "date": date,
        "kpi": {"limit_up": limit_up, "_themes": themes},
        "strength_all": [],
    }


def test_concept_scan_ignores_lianban_classification():
    """lianban 当天没归类量子，概念侧照样能算出 8 家涨停（C=80%）。"""
    docs = [_doc("2026-12-10", [])]
    pools = {"2026-12-10": set(CODES[:8])}
    res = compute_streaks(
        docs,
        members_doc=_members(),
        theme_map={"量子科技": "量子科技"},
        limit_up_pools=pools,
    )
    rows = [s for s in res["streaks"] if s["caliber"] == "concept"]
    assert len(rows) == 1
    row = rows[0]
    assert row["concept"] == "量子科技"
    assert row["latest_limit_up"] == 8
    assert row["concept_members"] == 10
    assert row["latest_in_concept_rate"] == 80.0
    assert row["level"] == "resonance"


def test_mapped_theme_not_duplicated_as_industry():
    """能映射到概念的题材，不再以行业口径重复出现。"""
    docs = [_doc("2026-12-10", [{"name": "数字经济(量子科技)", "limit_up": 6}])]
    pools = {"2026-12-10": set(CODES[:6])}
    res = compute_streaks(
        docs,
        members_doc=_members(),
        theme_map={"数字经济(量子科技)": "量子科技"},
        limit_up_pools=pools,
    )
    names = [s["name"] for s in res["streaks"]]
    assert names == ["量子科技"]
    assert res["streaks"][0]["caliber"] == "concept"


def test_dedupe_alias_removed_when_concept_covers():
    """「数字经济」是量子的别名且概念已有数据时，行业条目被去重。"""
    docs = [_doc("2026-12-10", [{"name": "数字经济", "limit_up": 8}])]
    pools = {"2026-12-10": set(CODES[:8])}
    res = compute_streaks(
        docs,
        members_doc=_members(),
        theme_map={"量子科技": "量子科技"},
        dedupe_map={"数字经济": "量子科技"},
        limit_up_pools=pools,
    )
    assert [s["name"] for s in res["streaks"]] == ["量子科技"]


def test_without_pools_falls_back_to_industry():
    """没有涨停代码就不硬算 C：回落行业口径，C 字段留空。"""
    docs = [_doc("2026-12-10", [{"name": "量子科技", "limit_up": 6}])]
    res = compute_streaks(
        docs,
        members_doc=_members(),
        theme_map={"量子科技": "量子科技"},
        limit_up_pools={},
    )
    rows = res["streaks"]
    assert len(rows) == 1
    assert rows[0]["caliber"] == "industry"
    assert rows[0]["latest_in_concept_rate"] is None
    assert rows[0]["latest_share_pct"] > 0


def test_concept_watch_breaks_below_threshold():
    """跌破 5% 的那天断掉连续，观察线以上的天数才是 days。"""
    docs = [
        _doc("2026-12-09", []),
        _doc("2026-12-10", []),
    ]
    pools = {
        "2026-12-09": set(CODES[:8]),   # C=80%，共振
        "2026-12-10": set(CODES[:1]),   # C=10%，比例够但家数不足 -> 观察
    }
    res = compute_streaks(
        docs,
        members_doc=_members(),
        theme_map={"量子科技": "量子科技"},
        limit_up_pools=pools,
    )
    row = [s for s in res["streaks"] if s["caliber"] == "concept"][0]
    assert row["days"] == 2
    assert row["level"] == "watch"
    assert row["series"][-1]["level"] == "watch"
