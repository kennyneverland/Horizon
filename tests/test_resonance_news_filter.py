"""共振的新闻侧只收事实性新闻。

2026-12-10 晚报两处误收：数字经济（量子科技）拿「A股收评：…量子科技概念逆势
走强」当催化，旅游拿「虎牙因提供危害社会公德内容网络表演被没收…」当催化——前者
是盘面复盘，后者是正文里带了一个「旅游」的无关新闻。两条都不该进共振。
"""

from __future__ import annotations

from src.processing.resonance import match_news


def _item(title, excerpt="", day="2026-12-10"):
    return {"date": day, "title": title, "excerpt": excerpt, "url": "", "source": ""}


def test_market_recap_title_is_not_resonance():
    items = [_item("A股收评：创业板指缩量跌超1%，量子科技概念逆势走强")]
    assert match_news(items, "数字经济(量子科技)") == []


def test_excerpt_hit_only_is_dropped():
    items = [_item("虎牙因提供危害社会公德内容网络表演被没收违法所得", "涉及旅游直播业务")]
    assert match_news(items, "旅游") == []


def test_factual_title_still_matches():
    items = [_item("工信部印发工业互联网平台培育方案")]
    hits = match_news(items, "工业互联网")
    assert len(hits) == 1
    assert hits[0]["in_title"] is True


def test_theme_name_in_title_counts_as_full():
    items = [_item("量子科技再获政策支持")]
    hits = match_news(items, "数字经济(量子科技)")
    assert hits and hits[0]["in_title"] is True
