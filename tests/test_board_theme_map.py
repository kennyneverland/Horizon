# -*- coding: utf-8 -*-
"""\u8d44\u91d1\u9762\u677f\u677f\u5757\u540d \u2192 \u8fde\u677f\u7f51\u9898\u6750\u7684\u5bf9\u7167\u3002

\u5b83\u51b3\u5b9a\u6a21\u578b\u80fd\u4e0d\u80fd\u628a\u300c\u677f\u5757\u6d41\u5165 188 \u4ebf\u300d\u5f53\u6210\u67d0\u6761\u9898\u6750\u7684\u8d44\u91d1\u8bc1\u636e\uff0c\u5bf9\u9519\u4e00\u5bf9\r
\u5c31\u4f1a\u8ba9\u8bfb\u8005\u628a\u4e24\u5957\u6570\u5b57\u5f53\u6210\u540c\u4e00\u4ef6\u4e8b\u3002\u6ca1\u5bf9\u7167\u7684\u677f\u5757\u5fc5\u987b\u5355\u5217\uff0c\u4e0d\u80fd\u9ed8\u9ed8\u4e22\u6389\u3002
"""
from scripts.post_market import _board_theme_map, _norm_board

CROSSWALK = {
    "by_theme": {
        "\u7535\u529b\u8bbe\u5907": [
            {"concept": "\u9502\u7535\u6c60\u6982\u5ff5", "hit": 83, "share": 0.33, "rev_share": 0.45},
            {"concept": "\u5149\u4f0f\u6982\u5ff5", "hit": 102, "share": 0.41, "rev_share": 0.62},
        ],
        "\u98df\u54c1\u996e\u6599": [{"concept": "\u767d\u9152\u6982\u5ff5", "hit": 27, "share": 0.231, "rev_share": 0.55}],
    }
}


def test_norm_board_strips_tail():
    assert _norm_board("\u767d\u9152\u6982\u5ff5") == "\u767d\u9152"
    assert _norm_board(" \u5149\u4f0f\u677f\u5757 ") == "\u5149\u4f0f"
    assert _norm_board("\u6982\u5ff5") == "\u6982\u5ff5"


def test_exact_match_keeps_share_order():
    trend = {"boards": [{"name": "\u9502\u7535\u6c60"}]}
    out = _board_theme_map(trend, CROSSWALK)
    assert out["count"] == 1
    row = out["matched"][0]
    assert row["how"] == "concept"
    assert row["themes"] == [{"theme": "\u7535\u529b\u8bbe\u5907", "share": 0.33, "hit": 83, "rev_share": 0.45, "tier": "partial"}]


def test_unmatched_is_listed_not_dropped():
    trend = {"boards": [{"name": "\u4fdd\u9669\u91cd\u4ed3"}, {"name": "\u767d\u9152\u6982\u5ff5"}]}
    out = _board_theme_map(trend, CROSSWALK)
    assert out["count"] == 1
    assert out["unmatched"] == ["\u4fdd\u9669\u91cd\u4ed3"]


def test_empty_crosswalk_yields_no_match():
    out = _board_theme_map({"boards": [{"name": "\u767d\u9152\u6982\u5ff5"}]}, {})
    assert out == {"count": 0, "tiers": {"strong": 0, "partial": 0, "weak": 0}, "matched": [], "unmatched": ["\u767d\u9152\u6982\u5ff5"]}


def test_weak_tier_counted():
    out = _board_theme_map({"boards": [{"name": "乳业"}]}, {"by_theme": {"食品饮料": [{"concept": "乳业概念", "hit": 8, "share": 0.12, "rev_share": 0.14}]}})
    assert out["tiers"] == {"strong": 0, "partial": 0, "weak": 1}
    assert out["matched"][0]["themes"][0]["tier"] == "weak"


def test_rev_share_rescues_low_share():
    out = _board_theme_map({"boards": [{"name": "白酒"}]}, CROSSWALK)
    assert out["matched"][0]["themes"][0]["tier"] == "strong"


def test_industry_layer_when_concept_misses():
    """概念层不中时落到行业层，how 标 industry。行业名带「行业」尾词也要能对上。"""
    trend = {"boards": [{"name": "煤炭行业"}]}
    crosswalk = {"by_theme": {}}
    industry = {"by_industry": {"煤炭开采": [
        {"theme": "煤炭", "hit": 10, "share": 0.8, "rev_share": 0.5},
    ]}}
    out = _board_theme_map(trend, crosswalk, industry=industry)
    assert out["count"] == 1
    row = out["matched"][0]
    assert row["how"] == "industry"
    assert row["themes"][0]["theme"] == "煤炭"
