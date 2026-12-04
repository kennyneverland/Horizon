# -*- coding: utf-8 -*-
"""\u9898\u6750\u2194\u6982\u5ff5\u5bf9\u7167\u8868\u7684\u5171\u73b0\u8ba1\u7b97\u3002

\u8fd9\u5f20\u8868\u76f4\u63a5\u7ed9\u6a21\u578b\u5f53\u300c\u8fd9\u4e24\u4e2a\u540d\u5b57\u662f\u4e0d\u662f\u540c\u4e00\u6761\u7ebf\u300d\u7684\u4f9d\u636e\uff0c\u7b97\u9519\u4e00\u5bf9\u5c31\u4f1a\u8ba9\u5b83\u628a\u4e24\u5957\u6570\u5b57
\u5f53\u6210\u540c\u4e00\u4ef6\u4e8b\u3002\u9608\u503c\u8fc7\u4e0e\u4e0d\u8fc7\u90fd\u8981\u9489\u4f4f\u3002
"""
from scripts.build_theme_crosswalk import concept_codes, rank_pairs, theme_members


def test_hit_share_and_reverse_share():
    pairs = rank_pairs(
        {"A": {"1", "2", "3", "4"}},
        {"X": {"1", "2", "3", "5"}},
        min_hit=3,
        min_share=0.1,
    )
    assert len(pairs) == 1
    row = pairs[0]
    assert row["hit"] == 3
    assert row["share"] == 0.75
    assert row["rev_share"] == 0.75
    assert row["sample"] == ["1", "2", "3"]


def test_below_min_hit_is_dropped():
    assert rank_pairs({"A": {"1", "2", "3", "4"}}, {"X": {"1", "2"}}, min_hit=3, min_share=0.1) == []


def test_below_min_share_is_dropped():
    big = {str(i) for i in range(1, 21)}
    assert rank_pairs({"A": big}, {"X": {"1", "2", "3"}}, min_hit=3, min_share=0.2) == []


def test_sorted_by_hit_then_share_and_trimmed():
    pairs = rank_pairs(
        {"A": {"1", "2", "3", "4"}, "B": {"1", "2", "3"}},
        {"X": {"1", "2", "3", "4"}, "Y": {"1", "2", "3"}},
        min_hit=3,
        min_share=0.1,
        top=2,
    )
    assert len(pairs) == 2
    assert (pairs[0]["theme"], pairs[0]["concept"]) == ("A", "X")


def test_concept_codes_accepts_both_shapes():
    index = {
        "600000": {"name": "\u6d66\u53d1\u94f6\u884c", "concepts": ["\u5c0f\u7c73\u6982\u5ff5", ["\u82af\u7247", "\u63cf\u8ff0"]]},
        "meta": {"built": "x"},
        "bad": {"concepts": ["\u5e9f\u5f03"]},
    }
    out = concept_codes(index)
    assert out == {"\u5c0f\u7c73\u6982\u5ff5": {"600000"}, "\u82af\u7247": {"600000"}}


def test_theme_members_skips_codeless():
    pool = {"themes": {"A": {"members": [{"name": "x", "code": "1"}, {"name": "y", "code": ""}]}}}
    assert theme_members(pool) == {"A": {"1"}}
