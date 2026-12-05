# -*- coding: utf-8 -*-
"""反哺核验的守卫用例。

锁住四件事：晚报自己引过的新闻不能当增量（C6）；新事实与利空各归其位；
个股只看票名、不被整条线的新闻带着判成有增量（C5）；每条结论必须带推翻条件（C3）。
"""
from src.processing import theme_verify as tv


def _a(title, summary=""):
    return {"title": title, "summary": summary}


BRIEF = {
    "date": "2026-12-04",
    "buckets": {
        "主线": [{"theme": "算力租赁", "role": "主攻", "stocks": ["中科曙光"]}],
        "潜伏": [{"theme": "固态电池", "role": "", "stocks": []}],
    },
    "cited_news": [
        {"time": "12:22", "title": "国常会部署算力基础设施建设", "source": "东财"}
    ],
}


def test_dedup_drops_article_already_cited():
    kept, dropped = tv.dedup_against_brief(
        [_a("国常会部署算力基础设施建设")], BRIEF["cited_news"]
    )
    assert kept == []
    assert dropped and dropped[0]["similarity"] >= 0.8


def test_dedup_keeps_new_story():
    kept, dropped = tv.dedup_against_brief(
        [_a("某公司中标 12 亿智算中心项目")], BRIEF["cited_news"]
    )
    assert len(kept) == 1
    assert dropped == []


def test_verify_brief_cited_only_is_none():
    """只剩晚报自己引过的那条时，必须判无新消息——这是 C6。"""
    result = tv.verify_brief(BRIEF, [_a("国常会部署算力基础设施建设")])
    row = result["rows"][0]
    assert row["theme"] == "算力租赁"
    assert row["state"] == tv.STATE_NONE
    assert row["conclusion"] == "待观察"
    assert row["falsify"]


def test_verify_brief_new_and_adverse():
    row = tv.verify_brief(BRIEF, [_a("某公司中标 12 亿算力租赁项目")])["rows"][0]
    assert row["state"] == tv.STATE_NEW
    assert row["conclusion"] == "成立"

    row = tv.verify_brief(BRIEF, [_a("算力租赁项目被立案调查")])["rows"][0]
    assert row["state"] == tv.STATE_ADVERSE
    assert row["conclusion"] == "转弱"


def test_verify_stock_ignores_theme_text():
    """个股只看票名：整条线的新闻不该让个股判成有增量（C5）。"""
    row = tv.verify_stock("中科曙光", [_a("算力租赁板块集体上涨")])
    assert row["name"] == "中科曙光"
    assert row["state"] == tv.STATE_NONE

    row = tv.verify_stock("中科曙光", [_a("中科曙光中标 3 亿订单")])
    assert row["state"] == tv.STATE_NEW


def test_title_similarity_bounds():
    assert tv.title_similarity("同一标题", "同一标题") == 1.0
    assert tv.title_similarity("", "x") == 0.0
