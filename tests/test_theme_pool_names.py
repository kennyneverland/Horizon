# -*- coding: utf-8 -*-
"""\u9898\u6750\u6c60\u7684\u540d\u5b57\u5f52\u6b63\u4e0e\u5b8c\u6574\u6027\u53e3\u5f84\u3002

\u9875\u9762\u540d\u5355\u91cc\u6df7\u7740\u300c\u8fdc \u671b \u8c37\u300d\u300cXD\u9a6c\u77ff\u80a1\u300d\u300c\u7279 \u529b\uff21\u300d\uff1b\u58f0\u660e\u6570\u6bd4\u540d\u5355\u591a\u51fa\u7684\u90a3\u51e0\u53ea\u5e38\u5e38\u662f\r
\u67e5\u4e0d\u5230\u4ee3\u7801\u7684\u7968\u3002\u4e24\u4ef6\u4e8b\u90fd\u4f1a\u8ba9\u9898\u6750\u6c38\u8fdc\u7b97\u6b8b\u7f3a\u3001\u6bcf\u665a\u767d\u8017\u914d\u989d\u3002
"""
from scripts.build_theme_pool import _display_name, _member, is_incomplete, merge


def test_display_name_strips_dividend_prefix_only():
    assert _display_name("XD\u9a6c\u77ff\u80a1") == "\u9a6c\u77ff\u80a1"
    assert _display_name("\u8fdc \u671b \u8c37") == "\u8fdc\u671b\u8c37"
    assert _display_name("\u7279 \u529b\uff21") == "\u7279\u529b\uff21"
    # ST/N/C \u662f\u8eab\u4efd\uff0c\u4e0d\u80fd\u5f53\u884c\u60c5\u6807\u8bb0\u62b9\u6389
    assert _display_name("ST\u80a1\u4efd") == "ST\u80a1\u4efd"
    assert _display_name("N\u6cf0\u745e") == "N\u6cf0\u745e"


def test_member_keeps_raw_name_only_when_differs():
    row = _member("\u8fdc \u671b \u8c37", "002161", 3)
    assert row == {"name": "\u8fdc\u671b\u8c37", "code": "002161", "rank": 3, "raw_name": "\u8fdc \u671b \u8c37", "norm": "\u8fdc\u671b\u8c37"}
    clean = _member("\u5b81\u5fb7\u65f6\u4ee3", "300750", None)
    assert "raw_name" not in clean and clean["norm"] == "\u5b81\u5fb7\u65f6\u4ee3"


def test_member_norm_drops_st_prefix():
    assert _member("*ST\u534e\u4e1a", "600000", None)["norm"] == "\u534e\u4e1a"


def test_merge_puts_ranked_first_and_uses_listed_spelling():
    rows = merge(["\u8fdc\u671b\u8c37", "\u5b81\u5fb7\u65f6\u4ee3"], [("002161", "\u8fdc \u671b \u8c37"), ("300750", "\u5b81\u5fb7\u65f6\u4ee3")])
    assert [r["code"] for r in rows] == ["002161", "300750"]
    assert rows[0]["rank"] == 1 and rows[1]["rank"] == 2
    assert rows[0]["name"] == "\u8fdc\u671b\u8c37" and rows[0]["raw_name"] == "\u8fdc \u671b \u8c37"


def test_incomplete_counts_unresolved_as_known():
    # \u65b0\u6750\u6599 293 \u58f0\u660e\u3001291 \u6210\u5458\uff0c\u5dee\u7684\u4e24\u53ea\u5728 unresolved \u2192 \u5df2\u7b97\u9f50
    assert not is_incomplete({"total": 293, "members": [0] * 291, "unresolved": ["\u745e\u5c14\u7ade\u8fbe", "\u4e00\u8bfa\u5a01"]})
    # \u540c\u6837\u662f 291/293\uff0c\u4f46\u6ca1\u6709 unresolved \u8bb0\u5f55 \u2192 \u4ecd\u7b97\u6b8b\u7f3a
    assert is_incomplete({"total": 293, "members": [0] * 291})
    # \u53ea\u8865\u4e86\u4e00\u53ea\uff0c\u8fd8\u5dee\u4e00\u53ea
    assert is_incomplete({"total": 293, "members": [0] * 291, "unresolved": ["\u4e00\u8bfa\u5a01"]})
    # \u6ca1\u58f0\u660e\u6570\u3001\u7a7a entry \u90fd\u4e0d\u7b97\u6b8b\u7f3a
    assert not is_incomplete(None)
    assert not is_incomplete({"total": 0, "members": []})
