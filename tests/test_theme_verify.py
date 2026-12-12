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
    # 桥通不通只看 hits：state 还受动作词表影响，那是另一套口径。
    # 「CPO 出货量超预期」匹配上了，但没有动作词，判 none 是对的，不是桥断了。
    assert tv.verify_theme("光模块", [], [{"title": "CPO 出货量超预期", "summary": ""}])["hits"]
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
    # 2026-12-08 起行内不再挂三态标签：读者不再看到满屏〔今日无相关新闻〕
    assert "〔" not in block
    # 三态集中到消息面：利好与利空各一行，只写题材与新闻要点
    assert "**今日有利好新闻**：1 个题材（光刻机（胶）" in block
    assert "**今日有利空新闻**：1 个题材（芯片" in block
    assert "详细信息请下滑阅读新闻正文。" in block
    # 不再按个股分组，也不再有「共覆盖 N 只」这句统计
    assert "共覆盖" not in block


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


def test_generic_suffix_is_stripped():
    """盘面叫法带「概念」「板块」，新闻只写词根。不剥掉，这类题材永远零命中。"""
    assert "机器人" in tv._theme_keys("机器人概念")
    assert "电网" in tv._theme_keys("电网概念")
    # 剥完的「机器人」要能接上别名桥，命中只写「人形机器人」的标题
    # 剥完的「机器人」接上别名桥，命中只写「人形机器人」的标题
    assert tv._matches("机器人概念", [], "摩根大通预计美国人形机器人2030年产量达40万台")
    # 带动作词的才算新增事实（「预计」这类只算报道，判 none 是对的）
    row = tv.verify_theme("机器人概念", [], [{"title": "某公司人形机器人产线量产下线", "summary": ""}])
    assert row["state"] == tv.STATE_NEW
    # 剥完只剩一串英文缩写的不成键：「AI概念」不许退化成满屏的「ai」
    assert "ai" not in tv._theme_keys("AI概念")


def test_scrape_noise_is_not_evidence():
    """抓取失败的摘要只剩站点提示语，不许拿它当利空证据。

    2026-12-08 早报就这样把「通信」判成利空：命中的是「友情提示：慎点图片…
    本文作为讨论」，跟着进了观察点，读者看到的是一条不存在的利空。
    """
    noise = [
        {
            "title": "（友情提示：慎点图片，来自原文） 本文作为讨论，下面为文章大概的总结",
            "summary": "某公司因违规被立案调查",
        }
    ]
    row = tv.verify_theme("通信", ["电科网安"], noise)
    assert row["state"] == tv.STATE_NONE
    assert row["hits"] == []

def test_over_expectation_counts_as_increment():
    """「超预期」不是动词，但确实是一条新事实，得算增量（2026-12-08 补）。"""
    assert tv.is_increment("CPO 出货量超预期")
    assert tv.is_increment("大超预期")


def test_below_expectation_stays_adverse():
    """补了「超预期」不能把反向的也带成增量：adverse 先判。"""
    assert not tv.is_increment("出货量低于预期")
    assert not tv.is_increment("业绩不及预期")
    assert tv.adverse_hit("业绩不及预期")
