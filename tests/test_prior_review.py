"""P0-7 第 3、4 条：晚报要回检自己前一日的判断，早报的开盘异动也要进来。

2026-12-10 之前整条链路没有「回检」：晚报写完观察点就不再回头看，早报的
开盘异动只停在事实呈现。这里守四件事：

1. 前一日的观察点读得到，早盘与收盘分两个键，口径不混；
2. 前一日没有结构化 watch 时整段不印——不是「今天没有回检」；
3. 三态之外的说法不进页面；
4. 拿不到早盘快照时，morning 留空，不拿收盘数顶替。
"""

from __future__ import annotations

import scripts.post_market as pm
from scripts.post_market_page import _recap_html


def test_no_prior_brief_means_no_recap(monkeypatch):
    monkeypatch.setattr(pm.next_day, "load", lambda day: None)
    assert pm._prior_watch_input({"kpi": {}}, "2026-12-10") == {}


def test_prior_brief_without_watch_is_skipped(monkeypatch):
    """老页面只有正文段落，没有结构化观察点：没有可回检的，不是没回检。"""
    monkeypatch.setattr(
        pm.next_day, "load", lambda day: {"buckets": {}, "watch": []}
    )
    assert pm._prior_watch_input({"kpi": {}}, "2026-12-10") == {}


def test_prior_watch_carries_both_windows(monkeypatch):
    monkeypatch.setattr(
        pm.next_day,
        "load",
        lambda day: {
            "_source_date": "2026-12-09",
            "watch": [
                {"if": "成交额低于3000亿", "then": "缩量阴跌", "metric": "成交额"}
            ],
        },
    )
    monkeypatch.setattr(
        pm.next_day,
        "opening_snapshot",
        lambda day: {
            "window": "09:50",
            "today": {
                "sealed_open": 23,
                "broken_open": 5,
                "max_board": 4,
                "top_boards": [{"name": "西安饮食", "lbc": 4}],
            },
        },
    )
    out = pm._prior_watch_input(
        {"kpi": {"limit_up": 53, "max_board": 5}}, "2026-12-10"
    )
    assert out["source_date"] == "2026-12-09"
    assert out["watch"][0]["if"] == "成交额低于3000亿"
    assert out["morning"]["sealed"] == 23
    assert out["morning"]["top_boards"][0]["name"] == "西安饮食"
    assert out["close"]["limit_up"] == 53


def test_missing_snapshot_leaves_morning_empty(monkeypatch):
    """早报当天没落快照时，不能拿收盘数冒充早盘。"""
    monkeypatch.setattr(
        pm.next_day, "load", lambda day: {"watch": [{"if": "x", "then": "y"}]}
    )
    monkeypatch.setattr(pm.next_day, "opening_snapshot", lambda day: None)
    out = pm._prior_watch_input({"kpi": {}}, "2026-12-10")
    assert out["morning"] == {}
    assert "close" in out


def test_recap_renders_the_three_verdicts():
    html = _recap_html(
        {
            "review": [
                {"if": "A", "then": "B", "verdict": "成立", "evidence": "早盘 23 只"},
                {"if": "C", "then": "D", "verdict": "未成立", "evidence": "收盘 53 只"},
                {"if": "E", "then": "F", "verdict": "无法判定", "evidence": ""},
            ]
        }
    )
    assert "昨日观点回检" in html
    assert "成立" in html and "未成立" in html and "无法判定" in html


def test_recap_drops_entries_without_a_verdict():
    """verdict 不在三态里的，宁可不印，也不印一条读者没法用的判断。"""
    html = _recap_html(
        {
            "review": [
                {"if": "A", "then": "B", "verdict": "", "evidence": "x"},
                {"if": "C", "then": "D", "verdict": "也许", "evidence": "y"},
            ]
        }
    )
    assert html == ""


def test_recap_is_empty_without_review():
    assert _recap_html({}) == ""
    assert _recap_html({"review": []}) == ""
