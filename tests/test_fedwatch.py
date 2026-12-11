"""F5 Fed Rate Monitor 解析口径。

2026-12-11 的真实缺陷：页面有 8 张会议卡片，初版按整页正则扫，把 8 张卡的区间行
混在一起，``4.00 - 4.25`` 重复出现 8 次。这里用截自真实页面的结构钉住三件事：
只取第一张卡、``—`` 不补 0、结构认不出时留空而不是错拼。
"""

from __future__ import annotations

from src.processing import fedwatch


def _card(meeting: str, rows: str, updated: str = "Dec 10, 2026 11:35PM EST") -> str:
    return (
        '<div class="cardWrapper">\n'
        '<input type="checkbox" class="displayNone cardOpener" name="checkbox_0">\n'
        '<div class="fedRateTblWrap">\n'
        '<span class="fedMeeting">Meeting Time:</span>\n'
        f"<i>{meeting}</i>\n"
        '<table class="fedRateTbl">\n<thead><tr>'
        "<th></th><th>Now</th><th>Previous Day</th><th>Previous Week</th>"
        "</tr></thead>\n<tbody>\n"
        f"{rows}"
        "</tbody>\n</table>\n"
        f'<div class="fedUpdate">Updated: {updated} </div>\n'
        "</div>\n</div>\n\n"
    )


_ROW_NEAR = (
    '<tr><td class="left">4.00 - 4.25</td><td>26.1%</td><td>26.1%</td><td>22.6%</td></tr>\n'
    '<tr><td class="left">4.25 - 4.50</td><td>73.9%</td><td>73.9%</td><td>73.8%</td></tr>\n'
    '<tr><td class="left">4.50 - 4.75</td><td>—</td><td>—</td><td>3.6%</td></tr>\n'
)

_ROW_NEXT = (
    '<tr><td class="left">4.00 - 4.25</td><td>10.4%</td><td>10.4%</td><td>8.1%</td></tr>\n'
    '<tr><td class="left">4.25 - 4.50</td><td>45.1%</td><td>45.1%</td><td>44.0%</td></tr>\n'
    '<tr><td class="left">4.50 - 4.75</td><td>44.5%</td><td>44.5%</td><td>47.9%</td></tr>\n'
)

PAGE = (
    "<html><body>\n"
    + _card("Jan 27, 2027 01:00PM ET", _ROW_NEAR)
    + _card("Mar 17, 2027 02:00PM ET", _ROW_NEXT)
    + _card("Apr 28, 2027 02:00PM ET", _ROW_NEXT)
    + "</body></html>\n"
)


def test_parse_takes_only_first_card():
    """8 张卡片混扫时 4.00-4.25 会重复；只取第一张就不会。"""
    data = fedwatch.parse(PAGE)

    assert data["meeting"] == "Jan 27, 2027 01:00PM ET"
    assert data["updated"] == "Dec 10, 2026 11:35PM EST"
    assert [it["range"] for it in data["items"]] == ["4.00 - 4.25", "4.25 - 4.50"]
    assert [it["pct"] for it in data["items"]] == [26.1, 73.9]


def test_parse_skips_dash_without_filling_zero():
    """``—`` 是当日无定价，按缺失处理，不进 items。"""
    data = fedwatch.parse(PAGE)

    ranges = [it["range"] for it in data["items"]]
    assert "4.50 - 4.75" not in ranges
    assert all(it["pct"] is not None for it in data["items"])


def test_parse_keeps_prev_week_for_reference():
    """前一周列留着，渲染层要写「较上周」时才有依据。"""
    data = fedwatch.parse(PAGE)

    near = {it["range"]: it for it in data["items"]}
    assert near["4.00 - 4.25"]["prev_week"] == 22.6
    assert near["4.25 - 4.50"]["prev_week"] == 73.8


def test_parse_returns_empty_when_structure_unrecognized():
    """认不出卡片结构就留空，不拿整页去凑。"""
    data = fedwatch.parse("<html><body>no table here</body></html>")

    assert data["items"] == []
    assert data["meeting"] == ""


def test_parse_falls_back_to_meeting_headings_without_card_wrapper():
    """改版去掉 cardWrapper 时，按会议标题切段仍只取第一段。"""
    page = PAGE.replace('class="cardWrapper"', 'class="somethingElse"')

    data = fedwatch.parse(page)

    assert data["meeting"] == "Jan 27, 2027 01:00PM ET"
    assert [it["pct"] for it in data["items"]] == [26.1, 73.9]


def test_parse_strips_tags_inside_cells():
    """单元格里包 span 时按文本取，不把标签当值。"""
    rows = (
        '<tr><td class="left"><span>4.00 - 4.25</span></td>'
        "<td><span>26.1%</span></td><td><span>26.1%</span></td>"
        "<td><span>22.6%</span></td></tr>\n"
    )
    page = _card("Jan 27, 2027 01:00PM ET", rows)

    data = fedwatch.parse(page)

    assert data["items"] == [
        {"range": "4.00 - 4.25", "pct": 26.1, "prev_day": 26.1, "prev_week": 22.6}
    ]


def test_fetch_sorts_by_numeric_floor():
    """区间排序按下限数值，``10.00`` 不能排到 ``9.00`` 前面那种字符串错序。"""
    rows = (
        '<tr><td class="left">4.75 - 5.00</td><td>5.0%</td><td>5.0%</td><td>4.0%</td></tr>\n'
        '<tr><td class="left">4.25 - 4.50</td><td>30.0%</td><td>30.0%</td><td>31.0%</td></tr>\n'
        '<tr><td class="left">4.50 - 4.75</td><td>65.0%</td><td>65.0%</td><td>65.0%</td></tr>\n'
    )
    page = _card("Jan 27, 2027 01:00PM ET", rows)

    data = fedwatch.parse(page)
    data["items"].sort(key=lambda x: fedwatch._floor(x["range"]))

    assert [it["range"] for it in data["items"]] == [
        "4.25 - 4.50",
        "4.50 - 4.75",
        "4.75 - 5.00",
    ]


def test_fetch_returns_none_when_both_paths_fail(monkeypatch):
    """两级取数都失败时返回 None，让调用方走降级，不抛异常。"""
    monkeypatch.setattr(fedwatch, "_fetch_html_urllib", lambda timeout: None)
    monkeypatch.setattr(fedwatch, "_fetch_html_playwright", lambda timeout=45.0: None)

    assert fedwatch.fetch_fedwatch() is None


def test_fetch_uses_playwright_when_urllib_blocked(monkeypatch):
    """云端 urllib 403（3 字节空体）时改走浏览器，这条是这次落地的由头。"""
    monkeypatch.setattr(fedwatch, "_fetch_html_urllib", lambda timeout: "")
    monkeypatch.setattr(fedwatch, "_fetch_html_playwright", lambda timeout=45.0: PAGE)

    data = fedwatch.fetch_fedwatch()

    assert data is not None
    assert data["source"] == "investing"
    assert data["meeting"] == "Jan 27, 2027 01:00PM ET"
    assert [it["pct"] for it in data["items"]] == [26.1, 73.9]


def test_fetch_rejects_page_without_table(monkeypatch):
    """拿到 200 但页面里没有概率表（登录墙/改版）也算失败，不印半句。"""
    monkeypatch.setattr(fedwatch, "_fetch_html_urllib", lambda timeout: "<html>blocked</html>")
    monkeypatch.setattr(
        fedwatch, "_fetch_html_playwright", lambda timeout=45.0: "<html>blocked</html>"
    )

    assert fedwatch.fetch_fedwatch() is None
