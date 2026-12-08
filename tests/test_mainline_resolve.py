# -*- coding: utf-8 -*-
"""The board renames its rows daily; these lock the resolution to that."""

import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.processing import mainline_resolve as mr


def snap(rows):
    """A snapshot with one date, the way mainline.py reads it."""
    return {"dates": ["12-07"], "lines": {r: {"12-07": n} for r, n in rows.items()}}


def test_norm_drops_bracket_and_suffix():
    assert mr.norm("\u673a\u5668\u4eba\u6982\u5ff5") == "\u673a\u5668\u4eba"
    assert mr.norm("PCB\u6982\u5ff5") == "PCB"
    assert mr.norm("\u6570\u5b57\u7ecf\u6d4e(\u91cf\u5b50\u79d1\u6280)") == "\u6570\u5b57\u7ecf\u6d4e"
    assert mr.norm("") == ""


def test_norm_keeps_a_name_that_is_only_a_suffix():
    # \u300c\u6982\u5ff5\u300d\u5b57\u9762\u4e0a\u5c31\u662f\u4e00\u4e2a\u9898\u6750\u540d\u65f6\u4e0d\u80fd\u88ab\u5241\u7a7a
    assert mr.norm("\u6982\u5ff5") == "\u6982\u5ff5"


def test_buckets_are_not_rows():
    rows = mr.today_rows(snap({"\u7b97\u529b": 2, "\u672a\u5f52\u7c7b": 6, "\u4e8b\u4ef6\u9a71\u52a8": 2}))
    assert rows == ["\u7b97\u529b"]


def test_name_tier_matches_a_pool_theme_to_a_renamed_row():
    # \u77e9\u9635\u5199\u300c\u6570\u5b57\u7ecf\u6d4e(\u91cf\u5b50\u79d1\u6280)\u300d\uff0c\u9898\u6750\u6c60\u5199\u300c\u6570\u5b57\u7ecf\u6d4e\u300d\uff1b\u4e0d\u80fd\u56e0\u4e3a\u5e26\u62ec\u53f7\u5c31\u65ad\u6389
    res = mr.resolve(snap({"\u6570\u5b57\u7ecf\u6d4e(\u91cf\u5b50\u79d1\u6280)": 6}), {}, ["\u6570\u5b57\u7ecf\u6d4e"])
    assert res["\u6570\u5b57\u7ecf\u6d4e"]["line"] == "\u6570\u5b57\u7ecf\u6d4e(\u91cf\u5b50\u79d1\u6280)"
    assert res["\u6570\u5b57\u7ecf\u6d4e"]["via"] == "name"


def test_prior_only_applies_to_rows_the_board_still_uses():
    # \u300c\u5149\u4f0f\u300d\u6302\u5728\u77e9\u9635\u4eca\u5929\u6ca1\u6709\u7684\u884c\u4e0a\uff0c\u4e0d\u80fd\u51ed\u7a7a\u7ed9\u5b83\u52a0\u6743
    prior = {"lines": {"\u5149\u4f0f": ["\u5149\u4f0f\u7535\u6c60"], "\u7b97\u529b": ["\u6db2\u51b7\u670d\u52a1\u5668"]}}
    res = mr.resolve(snap({"\u7b97\u529b": 2}), prior)
    assert "\u5149\u4f0f\u7535\u6c60" not in res
    assert res["\u6db2\u51b7\u670d\u52a1\u5668"]["line"] == "\u7b97\u529b"
    assert res["\u6db2\u51b7\u670d\u52a1\u5668"]["via"] == "prior"


def test_name_beats_prior():
    # \u4e24\u5c42\u90fd\u80fd\u8bf4\u901a\u65f6\u53d6\u53ef\u76f4\u63a5\u6838\u5bf9\u7684\u90a3\u4e2a
    prior = {"lines": {"\u917f\u9152": ["\u767d\u9152"]}}
    res = mr.resolve(snap({"\u917f\u9152": 4}), prior, ["\u917f\u9152"])
    assert res["\u917f\u9152"]["via"] == "name"
    assert res["\u767d\u9152"]["via"] == "prior"


def test_alias_recovers_board_wording_no_rule_finds():
    res = mr.resolve(snap({"\u917f\u9152": 4}), {}, [], {"\u917f\u9152": ["\u767d\u9152"]})
    assert res["\u767d\u9152"]["via"] == "alias"
    assert res["\u767d\u9152"]["line"] == "\u917f\u9152"


def test_alias_to_an_absent_row_is_ignored():
    res = mr.resolve(snap({"\u7b97\u529b": 2}), {}, [], {"\u917f\u9152": ["\u767d\u9152"]})
    assert res == {}


def test_empty_snapshot_resolves_nothing():
    assert mr.resolve({}, {"lines": {"\u7b97\u529b": ["\u6db2\u51b7\u670d\u52a1\u5668"]}}, ["\u6db2\u51b7\u670d\u52a1\u5668"]) == {}


def test_lines_for_gives_the_shape_theme_weight_expects():
    res = mr.resolve(snap({"\u7b97\u529b": 2}), {"lines": {"\u7b97\u529b": ["\u6db2\u51b7\u670d\u52a1\u5668"]}})
    assert mr.lines_for(res) == {"\u6db2\u51b7\u670d\u52a1\u5668": ["\u7b97\u529b"]}


def test_verify_flags_a_theme_count_above_its_row():
    # \u884c\u53ea\u6709 2 \u5bb6\uff0c\u9898\u6750\u5374\u8bf4\u81ea\u5df1 4 \u5bb6\uff1a\u8fd9\u6761\u8fb9\u4e0d\u53ef\u80fd\u5bf9
    res = {"\u767d\u9152": {"line": "\u917f\u9152", "via": "alias"}}
    found = mr.verify(res, snap({"\u917f\u9152": 2}), {"\u767d\u9152": 4})
    assert len(found) == 1
    assert found[0]["verdict"] == "exceeds_row"


def test_verify_records_an_exact_match_as_weak_evidence():
    res = {"\u767d\u9152": {"line": "\u917f\u9152", "via": "alias"}}
    found = mr.verify(res, snap({"\u917f\u9152": 4}), {"\u767d\u9152": 4})
    assert found[0]["verdict"] == "equal"


def test_verify_returns_nothing_without_counts():
    res = {"\u767d\u9152": {"line": "\u917f\u9152", "via": "alias"}}
    assert mr.verify(res, snap({"\u917f\u9152": 4}), None) == []


def test_coverage_counts_by_tier():
    res = {
        "a": {"line": "\u7b97\u529b", "via": "name"},
        "b": {"line": "\u7b97\u529b", "via": "prior"},
        "c": {"line": "\u7b97\u529b", "via": "prior"},
    }
    cov = mr.coverage(res, 100)
    assert cov["themes"] == 3
    assert cov["ratio"] == pytest.approx(0.03)
    assert cov["by_via"] == {"name": 1, "prior": 2}


def test_coverage_of_an_empty_pool_does_not_divide_by_zero():
    assert mr.coverage({}, 0)["ratio"] == 0.0


def test_real_snapshot_keeps_buckets_out_of_the_weight():
    """On the real 12-07 board \u672a\u5f52\u7c7b and \u4e8b\u4ef6\u9a71\u52a8 carry counts."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "mainline_snapshot.json")
    if not os.path.exists(path):
        pytest.skip("no snapshot")
    doc = json.load(io.open(path, encoding="utf-8"))
    rows = mr.today_rows(doc)
    for bucket in mr.PSEUDO_LINES:
        assert bucket not in rows


def test_alias_beats_prior():
    # 人确认过的边不能被表里自动猜的覆盖
    prior = {"lines": {"其他行": ["房地产"]}}
    res = mr.resolve(snap({"地产链": 2, "其他行": 1}), prior, [],
                     {"地产链": ["房地产"]})
    assert res["房地产"]["via"] == "alias"
    assert res["房地产"]["line"] == "地产链"


def test_alias_rolls_the_pool_five_into_one_line():
    """地产链 is not a pool theme; the pool splits it into five."""
    five = ["产业地产", "商业地产", "房地产", "房地产开发", "房地产服务"]
    res = mr.resolve(snap({"地产链": 2}), {}, five, {"地产链": five})
    assert set(res) == set(five)
    assert all(hit["line"] == "地产链" for hit in res.values())


def test_shipped_alias_file_parses():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "mainline_alias.json")
    aliases = mr.load_aliases(path)
    assert "地产链" in aliases
    assert len(aliases["地产链"]) == 5


def test_shipped_alias_covers_tobacco_with_the_one_theme_the_pool_has():
    # 题材池里没有「烟草」，只有「电子烟」一个可挂的
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "mainline_alias.json")
    assert mr.load_aliases(path)["烟草制品"] == ["电子烟"]

def test_shipped_alias_covers_liquor_beyond_the_name_match():
    # 酿酒概念靠 name 层就能命中，剩下五个要靠别名表才能上卷
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "mainline_alias.json")
    liquor = mr.load_aliases(path)["酿酒"]
    assert set(liquor) == {"白酒", "啤酒", "啤酒概念", "其他酒类", "非白酒"}
    assert "酿酒概念" not in liquor

def test_missing_alias_file_is_empty_not_an_error():
    assert mr.load_aliases("data/does-not-exist.json") == {}
