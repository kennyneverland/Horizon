from src.ai import summarizer
from src.processing import next_day


def test_board_line_has_date_and_sample():
    theme = {"board": {"n": 4, "priced": 4, "up": 0, "median": -0.83, "date": "2026-12-17"}}
    line = summarizer._board_line(theme)
    assert "2026-12-17 收盘，本组 4 只" in line
    assert "0/4 上涨" in line


def test_sanitize_signal_removes_false_first_board():
    marks = {"百利电气": 1}
    text = next_day._sanitize_signal(
        "诺禾致源（首板）若走强；百利电气（首板）（首板）若发酵",
        ["诺禾致源", "百利电气"], marks,
    )
    assert "诺禾致源（首板）" not in text
    assert "百利电气（首板）（首板）" not in text
    assert "百利电气（首板）" in text


def test_cross_keeps_omitted_note_for_blocked_theme():
    doc = {
        "_source_date": "2026-12-17",
        "buckets": {"活跃": [{"theme": "算力", "signal": "证通电子（首板）若走强", "stocks": [{"name": "证通电子", "tag": "首板"}]}]},
    }
    result = next_day.cross(doc, ["算力"], today="2026-12-18", blocked={"证通电子"})
    assert result["rows"] == []
    assert result["omitted"][0]["theme"] == "算力"
    rendered = next_day.render_matrix(result)
    assert "未承接说明" in rendered


def test_dedupe_line_names_section():
    seen = {}
    first = {"name": "机器人", "members": ["甲"]}
    second = {"name": "机器人", "members": ["甲", "乙"]}
    assert summarizer._dedupe_line(first, seen, 1, "科技·AI应用") == ""
    summarizer._remember_theme(first, seen, 1, "科技·AI应用")
    line = summarizer._dedupe_line(second, seen, 2, "中国股市")
    assert "见「科技·AI应用」第 1 条" in line
