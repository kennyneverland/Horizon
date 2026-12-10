"""共振的新闻侧要过类型闸门，且只有整词命中才算证据。

2026-12-10 两处被读者点名的误判：
  · 数字经济（量子科技）拿「A股收评…量子科技概念逆势走强」当催化——盘面播报；
    改成只认标题后它换成「量子科技板块首只翻倍股出炉！龙头已五连板」，仍是
    盘面播报。换了一条、病没变，说明病在「标题里有题材名就算共振」这个判定上。
  · 旅游拿「虎牙因…被没收违法所得」当催化——标题里根本没有「旅游」，是正文命中。

所以判定拆成三件事：只认标题、剔除盘面播报与机构评级观点、整词命中才算 full。
"""

from __future__ import annotations

import json

from src.processing.resonance import build_resonance, classify_news, match_news


def _item(title, excerpt="", day="2026-12-10", url=""):
    return {"date": day, "title": title, "excerpt": excerpt, "url": url, "source": ""}


def _streak(name, days=3, up=6, share=10, rel=1.5):
    return {
        "key": name,
        "name": name,
        "days": days,
        "latest_limit_up": up,
        "latest_share_pct": share,
        "latest_board_pct": 2.0,
        "latest_board_pct_rel": rel,
    }


def _pool(tmp_path, titles):
    pool = tmp_path / "news_pool"
    pool.mkdir()
    (pool / "2026-12-10.json").write_text(
        json.dumps(
            {"date": "2026-12-10", "items": [_item(t) for t in titles]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return pool


# ── 类型闸门 ──────────────────────────────────────────────
def test_market_recap_is_panel():
    assert classify_news("A股收评：创业板指缩量跌超1%，量子科技概念逆势走强") == "panel"
    assert classify_news("A股异动丨量子科技概念强势，神州信息等多股涨停") == "panel"


def test_limit_up_leader_board_is_panel():
    # 读者第二次看到的就是这一条：标题里没有「收评」这类栏目名，
    # 但它仍然只是「谁涨了多少」，不是发生了什么。
    assert classify_news("量子科技板块首只翻倍股出炉！龙头已五连板") == "panel"


def test_rating_view_is_rating():
    assert classify_news("瑞银维持NetApp中性评级，目标价从171美元上调至180美元") == "rating"
    assert classify_news("摩根大通预计美国人形机器人2030年产量达40万台") == "rating"


def test_policy_title_is_fact_even_with_panel_word():
    # 「活跃资本市场」含盘面词「活跃」，但它是政策，不能因为盘面词丢掉。
    assert classify_news("证监会部署活跃资本市场，提出六方面举措") == "fact"


def test_order_title_is_fact_even_with_limit_up_word():
    assert classify_news("神州信息中标量子骨干网项目，股价涨停") == "fact"


# ── 命中强度 ──────────────────────────────────────────────
def test_panel_news_is_not_matched_at_all():
    items = [_item("量子科技板块首只翻倍股出炉！龙头已五连板")]
    assert match_news(items, "数字经济(量子科技)") == []


def test_bracket_name_counts_as_full():
    items = [_item("量子科技再获政策支持")]
    hits = match_news(items, "数字经济(量子科技)")
    assert hits and hits[0]["match_kind"] == "full"


def test_core_word_hit_is_loose():
    items = [_item("芯片级抗量子安全底座来了，国内已有公司跑通底层固件")]
    hits = match_news(items, "量子科技")
    assert hits and hits[0]["match_kind"] == "loose"


def test_excerpt_only_hit_is_dropped():
    items = [_item("虎牙因提供危害社会公德内容网络表演被没收违法所得", "涉及旅游直播业务")]
    assert match_news(items, "旅游") == []


# ── 共振结论 ──────────────────────────────────────────────
def test_loose_only_does_not_make_resonance(tmp_path):
    pool = _pool(tmp_path, ["芯片级抗量子安全底座来了，国内已有公司跑通底层固件"])
    res = build_resonance({"date": "2026-12-10", "streaks": [_streak("量子科技")]}, pool)
    assert res["counts"]["resonated"] == 0
    assert res["counts"]["strong_only"] == 1
    # 相关新闻要留出来给读者看，不能当成「候选池里没有」。
    assert res["strong_only"][0]["news_related"]


def test_full_hit_makes_resonance(tmp_path):
    pool = _pool(tmp_path, ["量子科技再获政策支持"])
    res = build_resonance(
        {"date": "2026-12-10", "streaks": [_streak("量子科技")]}, pool
    )
    assert res["counts"]["resonated"] == 1
    assert res["resonated"][0]["news_count"] == 1


def test_recap_does_not_make_resonance(tmp_path):
    pool = _pool(tmp_path, ["A股收评：创业板指缩量跌超1%，量子科技概念逆势走强"])
    res = build_resonance(
        {"date": "2026-12-10", "streaks": [_streak("量子科技")]}, pool
    )
    assert res["counts"]["resonated"] == 0


# ── 方向 ──────────────────────────────────────────────────
def test_direction_words():
    from src.processing.resonance import news_direction

    assert news_direction("手机存储芯片合约价近两年首跌") == "down"
    assert news_direction("台积电、三星暂停部分中国客户的先进制程车规芯片项目") == "down"
    assert news_direction("奥迪未来几年将再裁员12500人") == "down"
    assert news_direction("博通上季芯片营收接近翻倍再创新高") == "up"
    assert news_direction("工信部印发量子科技产业发展规划") == "flat"
    assert news_direction("营收增长但毛利率下滑") == "mixed"


def test_negative_news_alone_is_conflict_not_resonance(tmp_path):
    pool = _pool(tmp_path, ["彭博社：手机存储芯片合约价近两年首跌"])
    res = build_resonance({"date": "2026-12-10", "streaks": [_streak("芯片")]}, pool)
    assert res["counts"]["resonated"] == 0
    assert res["counts"]["strong_only"] == 1
    assert res["strong_only"][0]["news_conflict"] is True


def test_negative_news_does_not_count_as_evidence(tmp_path):
    pool = _pool(
        tmp_path,
        ["博通上季芯片营收接近翻倍再创新高", "手机存储芯片合约价近两年首跌"],
    )
    res = build_resonance({"date": "2026-12-10", "streaks": [_streak("芯片")]}, pool)
    row = res["resonated"][0]
    assert row["news_count"] == 1
    assert row["news_down_count"] == 1
    assert "首跌" in row["news_down"][0]["title"]
