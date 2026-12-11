# -*- coding: utf-8 -*-
"""同源概念合并：从属概念不再单独出条目，v3 影子点保留 merged_into 标记。

背景：人形机器人 502 只与机器人概念 1234 只交集 434 只（占前者 86.5%），
两条线都在成员表里时会把同一次抱团各报一遍。合并表让从属概念只留影子点。
"""

from __future__ import annotations

from src.processing.theme_streak import compute_streaks

PRIMARY = "人形机器人"
SECONDARY = "机器人概念"
N = 30          # 满足 v3 的 N >= 20
M_HIT = 12      # 每个概念 12 家涨停：C=40%（v2 共振）、enr 远高于 2 倍
MARKET_TOTAL = 59


def _codes(prefix):
    return ["%s%05d" % (prefix, i) for i in range(N)]


def _members():
    return {
        "concepts": {
            PRIMARY: {
                "member_count": N,
                "members": [{"code": c, "name": "票" + c} for c in _codes("1")],
            },
            SECONDARY: {
                "member_count": N,
                "members": [{"code": c, "name": "票" + c} for c in _codes("2")],
            },
        }
    }


def _doc(date):
    return {"date": date, "kpi": {"limit_up": MARKET_TOTAL, "_themes": []}, "strength_all": []}


def _pools(date="2026-12-10"):
    """全市场 59 家涨停：两个概念各命中 12 家，其余 35 家不属于任何概念。"""
    hit = set(_codes("1")[:M_HIT]) | set(_codes("2")[:M_HIT])
    rest = {"9%05d" % i for i in range(MARKET_TOTAL - len(hit))}
    return {date: hit | rest}


def _run(**kw):
    return compute_streaks(
        [_doc("2026-12-10")],
        members_doc=_members(),
        limit_up_pools=_pools(),
        **kw,
    )


def test_secondary_concept_not_reported_when_merged():
    """传了合并表：概念条目只剩主口径一条。"""
    res = _run(concept_merge={SECONDARY: {"primary": PRIMARY}})
    names = [s["name"] for s in res["streaks"] if s["caliber"] == "concept"]
    assert names == [PRIMARY]


def test_secondary_concept_keeps_v3_shadow_point():
    """从属概念的 v3 影子点保留，并带 merged_into；主口径不带。"""
    res = _run(concept_merge={SECONDARY: {"primary": PRIMARY}})
    shadow = {s["name"]: s for s in res.get("shadow_v3") or []}
    assert SECONDARY in shadow, shadow.keys()
    assert shadow[SECONDARY]["merged_into"] == PRIMARY
    assert shadow[SECONDARY]["level_v3"] != "none"
    assert shadow[PRIMARY]["merged_into"] is None


def test_without_merge_both_reported():
    """对照组：不传合并表时两条线各出一次，证明去重不是无条件少报。"""
    res = _run()
    names = sorted(s["name"] for s in res["streaks"] if s["caliber"] == "concept")
    assert names == sorted([PRIMARY, SECONDARY])


def test_merge_table_loaded_from_repo_data():
    """仓库里的合并表能被加载器读出来，且主口径指向人形机器人。"""
    from src.processing.ths_members import load_concept_merge

    table = load_concept_merge()
    assert SECONDARY in table
    assert table[SECONDARY]["primary"] == PRIMARY
    # 主口径不能自己映射到自己，否则会把自己也跳过
    assert PRIMARY not in table
