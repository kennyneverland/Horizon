"""隔夜快讯：只验召回、去重、排序与降级，不联网。

挑选「哪条重要」是模型的事，这里不测判断，只测代码承诺的那几件事：
同事件合并、跨源在前、失败留空、候选编号连续。
"""

from __future__ import annotations

from datetime import datetime

import pytest

from src.processing import event_flash


def _row(minute: int, text: str, source: str) -> dict:
    return {
        "time": datetime(2026, 12, 11, 13, minute, 0),
        "text": text,
        "source": source,
    }


def test_same_event_from_three_sources_merges_into_one():
    """同一件事三家措辞不同，仍要并成一条，并记下命中源数。"""
    rows = [
        _row(37, "韩国KOSPI指数跌幅扩大至5%，SK海力士跌近8%，三星电子跌超5%。", "华尔街见闻"),
        _row(37, "韩国KOSPI指数跌幅扩大至5%，SK海力士跌近8%，三星电子跌超5%。", "新浪财经"),
        _row(37, "韩国KOSPI指数跌幅扩大至5%，SK海力士跌近8%，三星电子跌5.4%。", "金十"),
    ]
    clusters = event_flash.merge_clusters(rows)
    assert len(clusters) == 1
    assert len(clusters[0]["sources"]) == 3


def test_different_events_stay_apart():
    """两件不相干的事不能被合到一起——宁可多给模型两条，也不要吞掉一条。"""
    rows = [
        _row(13, "官员称，俄罗斯无人机袭击乌克兰第聂伯罗市，造成两人死亡。", "新浪财经"),
        _row(32, "原油系期货主力合约午后集体下跌，SC原油下跌3.45%，现报570.3元/桶。", "金十"),
    ]
    clusters = event_flash.merge_clusters(rows)
    assert len(clusters) == 2


def test_cross_source_ranks_before_single_source():
    """跨源命中排前面：这是唯一不靠词表的重要性信号。"""
    rows = [
        _row(50, "某公司发布公告称拟回购股份。", "新浪财经"),
        _row(10, "台湾加权指数收盘下跌2065.73点，跌幅5.31%。", "金十"),
        _row(10, "台交所加权股价指数收跌5.31%报36814.39点。", "华尔街见闻"),
    ]
    clusters = event_flash.merge_clusters(rows)
    assert len(clusters[0]["sources"]) == 2
    assert len(clusters[1]["sources"]) == 1


def test_merge_keeps_earliest_text():
    """同事件保留最早那条：首次报道信息量最大，后面多是补数字。"""
    rows = [
        _row(20, "以色列新任总理与美国总统通电话。", "新浪财经"),
        _row(30, "以色列新任总理与美国总统通电话，双方强调战略联盟。", "金十"),
    ]
    clusters = event_flash.merge_clusters(rows)
    assert len(clusters) == 1
    assert clusters[0]["time"].minute == 20


def test_overlap_flags_text_not_from_candidates():
    """校验函数要能把「候选里没有的句子」识别出来。"""
    candidate = "官员称，俄罗斯无人机袭击乌克兰第聂伯罗市，造成两人死亡。"
    same = "俄罗斯无人机袭击第聂伯罗，造成两人死亡"
    invented = "美联储宣布降息五十个基点，全球风险资产大涨"
    assert event_flash.overlap(same, candidate) > 0.10
    assert event_flash.overlap(invented, candidate) < 0.10


def test_clean_strips_html():
    assert event_flash._clean("<p>原油下跌 3.45%</p>") == "原油下跌 3.45%"


def test_short_truncates_with_ellipsis():
    long_text = "原油" * 80
    out = event_flash._short(long_text)
    assert len(out) <= event_flash._MAX_CHARS + 1
    assert out.endswith("…")


def test_all_sources_failing_returns_empty(monkeypatch):
    """三路全挂要留空，不是抛错、也不是编一条。"""

    def boom(cutoff):
        raise RuntimeError("network down")

    monkeypatch.setattr(event_flash, "_sina_items", boom)
    monkeypatch.setattr(event_flash, "_jin10_items", boom)
    monkeypatch.setattr(event_flash, "_wscn_items", boom)
    assert event_flash.fetch_event_flash(hours=3) == {}


def test_candidates_are_numbered_and_capped(monkeypatch):
    """候选要连续编号，模型按编号挑；条数受上限约束。"""
    rows = [
        _row(i % 60, f"第{i}条互不相同的快讯内容{i * 7}号。", "新浪财经")
        for i in range(30)
    ]
    monkeypatch.setattr(event_flash, "_sina_items", lambda cutoff: list(rows))
    monkeypatch.setattr(event_flash, "_jin10_items", lambda cutoff: [])
    monkeypatch.setattr(event_flash, "_wscn_items", lambda cutoff: [])

    brief = event_flash.fetch_event_flash(hours=3)
    assert brief["sources_ok"] == 3
    candidates = brief["candidates"]
    assert len(candidates) <= event_flash.MAX_CANDIDATES
    assert [c["i"] for c in candidates] == list(range(len(candidates)))
    assert all(c["time"] and c["text"] for c in candidates)


def test_partial_source_failure_still_returns(monkeypatch):
    """单源挂掉不影响另外两路，sources_ok 如实记 2。"""

    def boom(cutoff):
        raise RuntimeError("blocked")

    monkeypatch.setattr(event_flash, "_sina_items", boom)
    monkeypatch.setattr(
        event_flash, "_jin10_items",
        lambda cutoff: [_row(13, "俄罗斯无人机袭击乌克兰第聂伯罗，两人死亡。", "金十")],
    )
    monkeypatch.setattr(event_flash, "_wscn_items", lambda cutoff: [])

    brief = event_flash.fetch_event_flash(hours=3)
    assert brief["sources_ok"] == 2
    assert len(brief["candidates"]) == 1


# ---------------------------------------------------------------- 渲染一行

def _stub_overnight(monkeypatch):
    """把三路取数全部打桩成空，只留 event_note 一个变量。"""
    from src.ai import summarizer as sm

    async def _none(*args, **kwargs):
        return None

    monkeypatch.setattr(sm, "fetch_asia_open", _none)
    monkeypatch.setattr(sm, "fetch_overnight", _none)
    monkeypatch.setattr(sm.fedwatch, "fetch_fedwatch", lambda *a, **k: None)
    return sm


def test_event_note_renders_after_macro_lines(monkeypatch):
    """模型给了一句，就印成「隔夜要闻：…」，位置在因子与传导之后。"""
    import asyncio

    sm = _stub_overnight(monkeypatch)
    note = "俄罗斯无人机袭击乌克兰第聂伯罗，造成两人死亡"
    out = asyncio.run(
        sm.DailySummarizer()._overnight_block(
            sm.LABELS["zh"], {"indices": [], "mapping": []}, "2026-12-11", note
        )
    )
    assert f"隔夜要闻：{note}" in out


def test_empty_event_note_prints_nothing(monkeypatch):
    """没有值得写的事就不印，不留一个空标签。"""
    import asyncio

    sm = _stub_overnight(monkeypatch)
    out = asyncio.run(
        sm.DailySummarizer()._overnight_block(
            sm.LABELS["zh"], {"indices": [], "mapping": []}, "2026-12-11", ""
        )
    )
    assert "隔夜要闻" not in out


# ------------------------------------------------------------ 模型输出校验

CANDIDATES = [
    {"i": 0, "time": "13:13", "n": 1,
     "text": "官员称，俄罗斯无人机袭击乌克兰第聂伯罗市，造成两人死亡。"},
    {"i": 1, "time": "13:32", "n": 2,
     "text": "原油系期货主力合约午后集体下跌，SC原油下跌3.45%。"},
]


def test_validate_accepts_note_grounded_in_candidate():
    note = "俄罗斯无人机袭击乌克兰第聂伯罗，造成两人死亡"
    assert event_flash.validate_note(note, [0], CANDIDATES) == note


def test_validate_rejects_invented_note():
    """模型写出候选里没有的事，必须丢掉——宁可少一行，也不能编。"""
    invented = "美联储宣布降息五十个基点，全球风险资产大涨"
    assert event_flash.validate_note(invented, [0], CANDIDATES) == ""


def test_validate_rejects_out_of_range_index():
    assert event_flash.validate_note("俄罗斯无人机袭击第聂伯罗", [9], CANDIDATES) == ""
    assert event_flash.validate_note("俄罗斯无人机袭击第聂伯罗", [-1], CANDIDATES) == ""


def test_validate_rejects_bool_index():
    """``True`` 在 Python 里是 ``int``，不能让它当编号 1 用。"""
    assert event_flash.validate_note("俄罗斯无人机袭击第聂伯罗", [True], CANDIDATES) == ""


def test_validate_rejects_overlong_note():
    note = "俄罗斯无人机袭击第聂伯罗" * 10
    assert event_flash.validate_note(note, [0], CANDIDATES) == ""


def test_validate_rejects_empty_and_malformed():
    assert event_flash.validate_note("", [0], CANDIDATES) == ""
    assert event_flash.validate_note("俄罗斯无人机袭击第聂伯罗", [], CANDIDATES) == ""
    assert event_flash.validate_note("俄罗斯无人机袭击第聂伯罗", "0", CANDIDATES) == ""


def test_system_prompt_keeps_domestic_news_out():
    """隔夜那一行只讲外面的事，境内政策归新闻正文。

    2026-12-12 早报的隔夜要闻里出现了「国家医保局完成医保目录调整」——那是
    境内消息，读者在「隔夜外围」块下看到，会以为昨晚海外出了什么事。候选
    召回走源站标签（「宏观」本来就带国内政策），所以约束只能写在模型这层，
    不在召回层加词表——加词表会连「海外政策落地」一起误杀。
    """
    from src.ai.prompting.event_brief import EVENT_BRIEF_SYSTEM

    assert "只选境外的事" in EVENT_BRIEF_SYSTEM
    assert "医保目录" in EVENT_BRIEF_SYSTEM
