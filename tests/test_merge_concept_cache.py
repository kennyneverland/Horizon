# -*- coding: utf-8 -*-
"""\u6982\u5ff5\u7f13\u5b58\u5199\u8fdb\u4ed3\u5e93\u7d22\u5f15\u524d\u7684\u683c\u5f0f\u5f52\u4e00\u3002

\u4e0b\u6e38\u628a concepts \u9879\u5f53\u4e09\u5143\u7ec4\u7528\uff08\u540d\u79f0\u3001\u5173\u8054\u80a1\u3001\u63cf\u8ff0\uff09\uff0c\u7f13\u5b58\u53ea\u5b58\u4e86\u4e24\u5143\u7ec4\uff1b
\u5bf9\u9f50\u9519\u4e86\u4f1a\u8ba9 why \u5b57\u6bb5\u62ff\u5230\u4e0d\u662f\u516c\u53f8\u539f\u6587\u7684\u4e1c\u897f\u3002
"""
from scripts.merge_concept_cache import normalise


def test_two_element_becomes_three_with_empty_peers():
    row = normalise({"name": "\u6df1\u632f\u4e1aA", "concepts": [["\u6df1\u5733\u56fd\u4f01\u6539\u9769", "\u516c\u53f8\u5b9e\u9645\u63a7\u5236\u4eba"]]})
    assert row["concepts"] == [["\u6df1\u5733\u56fd\u4f01\u6539\u9769", "", "\u516c\u53f8\u5b9e\u9645\u63a7\u5236\u4eba"]]


def test_three_element_keeps_description():
    row = normalise({"name": "x", "concepts": [["\u82af\u7247", "\u4e2d\u82af\u56fd\u9645", "\u4e3b\u8425\u96c6\u6210\u7535\u8def"]]})
    assert row["concepts"] == [["\u82af\u7247", "", "\u4e3b\u8425\u96c6\u6210\u7535\u8def"]]


def test_string_and_empty_items_are_dropped():
    row = normalise({"name": "x", "concepts": ["\u50a8\u80fd", "", ["", "\u63cf\u8ff0"]]})
    assert row["concepts"] == [["\u50a8\u80fd", "", ""]]


def test_non_dict_entry_yields_nothing():
    assert normalise(None) == {}
    assert normalise({"name": "x", "concepts": []}) == {"name": "x", "concepts": []}
