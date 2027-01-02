# -*- coding: utf-8 -*-
"""2027-01-03：theme_aliases 写方的「对齐到当前索引名 + 同名词去重」验收。

口径见 src/processing/theme_alias.py 的 normalize_groups。
"""
import json
from pathlib import Path

from src.processing import theme_alias
from scripts import build_theme_aliases as builder


INDEX = {"IT服务", "定增预案", "包装印刷", "包装材料", "汽车", "汽车零部件", "半导体", "芯片概念"}


def test_align_roman_suffix_and_rename():
    assert theme_alias.align_theme_name("IT服务Ⅱ", INDEX) == "IT服务"
    assert theme_alias.align_theme_name("IT服务Ⅲ", INDEX) == "IT服务"
    assert theme_alias.align_theme_name("增发预案指数", INDEX) == "定增预案"
    assert theme_alias.align_theme_name("昨日涨停", INDEX) == ""
    assert theme_alias.align_theme_name("", INDEX) == ""


def test_normalize_drops_missing_theme_groups():
    groups = [
        {"themes": ["昨日涨停"], "terms": ["昨日涨停_含一字"], "w": 1.0, "source": "auto"},
        {"themes": ["人工智能"], "terms": ["AI"], "w": 0.9, "source": "manual"},
    ]
    out, rep = theme_alias.normalize_groups(groups, INDEX)
    assert out == []
    assert len(rep["dropped_theme_missing"]) == 2


def test_normalize_realigns_theme_then_drops_self_term():
    groups = [
        {"themes": ["IT服务Ⅱ"], "terms": ["IT服务Ⅲ"], "w": 1.0, "source": "auto"},
        {"themes": ["增发预案指数"], "terms": ["定增预案"], "w": 1.0, "source": "auto"},
    ]
    out, rep = theme_alias.normalize_groups(groups, INDEX)
    assert out == []
    assert ["IT服务Ⅱ", "IT服务"] in rep["aligned"]
    assert ["增发预案指数", "定增预案"] in rep["aligned"]
    assert len(rep["dropped_term_same_name"]) == 2
    assert len(rep["dropped_empty"]) == 2


def test_normalize_dedupes_other_theme_name_as_term():
    # 汽车 ← 汽车零部件、包装印刷 ← 包装材料 都是「另一题材的正名」，去重后整组丢弃
    groups = [
        {"themes": ["汽车"], "terms": ["汽车零部件"], "w": 1.0, "source": "auto"},
        {"themes": ["包装印刷"], "terms": ["包装材料"], "w": 1.0, "source": "auto"},
        {"themes": ["半导体"], "terms": ["光刻胶", "晶圆"], "w": 0.9, "source": None},
    ]
    out, rep = theme_alias.normalize_groups(groups, INDEX)
    assert [g["themes"] for g in out] == [["半导体"]]
    assert out[0]["terms"] == ["光刻胶", "晶圆"]
    assert len(rep["dropped_term_same_name"]) == 2


def test_normalize_merges_same_theme_weight_source():
    groups = [
        {"themes": ["半导体"], "terms": ["晶圆"], "w": 1.0, "source": None},
        {"themes": ["半导体"], "terms": ["晶圆", "流片"], "w": 1.0, "source": None},
        {"themes": ["半导体"], "terms": ["封测"], "w": 0.8, "source": None},
    ]
    out, _ = theme_alias.normalize_groups(groups, INDEX)
    assert len(out) == 2
    assert out[0]["terms"] == ["晶圆", "流片"]


def test_build_document_without_index_keeps_old_behaviour():
    doc = builder.build_document({}, {"甲题材": {"1", "2"}, "乙题材": {"1", "2"}}, "t")
    assert "normalized" not in doc["generated"]
    doc2 = builder.build_document({}, {"甲题材": {"1", "2"}}, "t", index_names={"甲题材"})
    assert doc2["generated"]["normalized"]["index_names"] == 1


def test_committed_aliases_clean_against_current_index():
    root = Path(__file__).resolve().parent.parent
    names = theme_alias.load_index_names(root / "data" / "theme_index.json.gz.b64")
    if not names:
        return
    doc = json.loads((root / "data" / "theme_aliases.json").read_text(encoding="utf-8"))
    groups = doc.get("groups") or []
    assert groups
    for g in groups:
        for theme in g.get("themes") or []:
            assert theme in names, theme
        for term in g.get("terms") or []:
            assert term not in g.get("themes", []), (g["themes"], term)
            assert term not in names, (g["themes"], term)


def test_normalize_mapping_aligns_and_dedupes():
    mapping = {
        # 键不在索引 → 丢
        "芯片": ["半导体"],
        "昨日涨停": ["昨日涨停_含一字"],
        # 值是另一题材正名 → 去重；去完无值 → 丢键
        "汽车": ["汽车零部件"],
        "包装印刷": ["包装材料"],
        # 值不是索引题材名 → 保留
        "半导体": ["芯片"],
        # 旧名对齐后等于键 → 去重
        "增发预案指数": ["定增预案"],
        # 旧名对齐成索引名，键本身就在索引
        "软件开发": ["垂直应用软件"],
    }
    out = theme_alias.normalize_mapping(mapping, INDEX)
    assert out == {"半导体": ["芯片"]}
