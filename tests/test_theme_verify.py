# -*- coding: utf-8 -*-
"""三态回验：今日有利好新闻 / 今日新闻中性 / 今日有利空新闻。"""

from src.processing import next_day, theme_verify as tv

ARTICLES = [
    {"title": "光刻机国产化取得进展，某厂宣布量产", "summary": ""},
    {"title": "半导体板块回顾：一年来发生了什么", "summary": ""},
    {"title": "某芯片公司因违规被立案调查", "summary": ""},
]


def test_theme_keys_split_brackets():
    assert "光刻机" in tv._theme_keys("光刻机（胶）")
    # 括号内单字不成键：单字匹配会把不相干的标题拉进来
    assert "胶" not in tv._theme_keys("光刻机（胶）")
    # 但换掉末字得到的完整词要成键——新闻写「光刻胶」，不写「光刻机（胶）」
    assert "光刻胶" in tv._theme_keys("光刻机（胶）")


def test_alias_bridge_both_ways():
    # 晚报用盘面叫法、新闻用行业叫法
    assert tv.verify_theme("算力", [], [{"title": "某地智算中心开工", "summary": ""}])["state"] == tv.STATE_NEW
    assert tv.verify_theme("光模块", [], [{"title": "CPO 出货量超预期", "summary": ""}])["state"] == tv.STATE_NEW
    # 反方向同样通
    assert tv.verify_theme("CPO", [], [{"title": "光模块厂商扩产", "summary": ""}])["state"] == tv.STATE_NEW


def test_alias_does_not_match_unrelated():
    assert tv.verify_theme("储能", [], [{"title": "白酒动销平稳", "summary": ""}])["state"] == tv.STATE_NONE


def test_increment_wins_when_no_adverse():
    result = tv.verify_theme("光刻机（胶）", ["南大光电"], ARTICLES)
    assert result["state"] == tv.STATE_NEW
    assert result["hits"]


def test_no_news_is_none():
    assert tv.verify_theme("固态电池", [], ARTICLES)["state"] == tv.STATE_NONE


def test_retelling_is_not_increment():
    assert tv.verify_theme("半导体", [], ARTICLES)["state"] == tv.STATE_NONE


def test_adverse_beats_increment():
    result = tv.verify_theme("芯片", [], ARTICLES)
    assert result["state"] == tv.STATE_ADVERSE


def test_carrier_name_alone_can_match():
    article = [{"title": "南大光电扩产公告", "summary": ""}]
    assert tv.verify_theme("某题材", ["南大光电"], article)["state"] == tv.STATE_NEW


def test_cross_without_corpus_keeps_old_rows():
    doc = {"version": 1, "buckets": {"主线": [{"theme": "固态电池", "stocks": ["当升科技"]}]}}
    plain = next_day.cross(doc, [])
    assert "verify" not in plain["rows"][0]
    annotated = next_day.cross(doc, [], ARTICLES)
    assert annotated["rows"][0]["verify"]["state"] == tv.STATE_NONE


def test_render_marks_three_states():
    result = {
        "rows": [
            {"bucket": "主线", "theme": "光刻机（胶）", "badge": "3 家涨停", "stocks": [], "roles": [], "matched": [], "stories": 0},
            {"bucket": "活跃", "theme": "固态电池", "badge": "", "stocks": [], "roles": [], "matched": [], "stories": 0},
            {"bucket": "潜伏", "theme": "芯片", "badge": "", "stocks": [], "roles": [], "matched": [], "stories": 0},
        ],
        "fresh": [],
        "source_date": "2026-12-03",
        "gap_days": 1,
    }
    tv.annotate(result, ARTICLES)
    block = next_day.render_matrix(result)
    assert "〔今日有利好新闻〕" in block
    assert "〔今日新闻中性〕" in block or "〔今日无相关新闻〕" in block
    assert "〔今日有利空新闻〕" in block
    assert "〔〕内为今日新闻的回验" in block  # 表头固定用旧句，不随三态变化


def test_dump_writes_distribution(tmp_path):
    result = {
        "rows": [
            {"bucket": "主线", "theme": "光刻机（胶）", "matched": [], "verify": {"state": tv.STATE_NEW, "hits": [], "reason": ""}},
            {"bucket": "活跃", "theme": "固态电池", "matched": [], "verify": {"state": tv.STATE_NONE, "hits": [], "reason": ""}},
        ],
        "source_date": "2026-12-03",
    }
    path = tv.dump("2026-12-04", result, root=tmp_path)
    assert path and path.exists()
    assert tv.summarize(result) == {"new": 1, "none": 1, "adverse": 0}
