"""A50 期指收盘行。

新浪的 hf_ 报价只给现价和昨收，不给涨跌幅；而早报 09:45 跑时 A50 日盘已开，
现价是今天的价。所以改走日 K，取“日期早于今天”的最后两根。
这里验证的就是那个“早于今天”的界限——把它去掉，日内波动就会被当成隔夜涨跌。
"""

from datetime import date

from src.processing.overnight import parse_a50


def _kline(rows):
    body = ",".join(
        '{"date":"%s","open":"0","high":"0","low":"0","close":"%s"}' % (d, c)
        for d, c in rows
    )
    return "/*<script>location.href='//sina.com';</script>*/" + chr(10) + "var _=([" + body + "]);"


def test_a50_uses_previous_session_not_the_running_one():
    """当天那根是进行中的交易日，不能当收盘。"""
    text = _kline(
        [
            ("2026-12-04", "12734.000"),
            ("2026-12-07", "12660.000"),
            ("2026-12-08", "12645.000"),  # 当天，应被排除
        ]
    )
    row = parse_a50(text, date(2026, 12, 8))
    assert row["name"] == "A50期指"
    assert row["date"] == "12-07"
    assert row["close"] == 12660.0
    expected = (12660.0 - 12734.0) / 12734.0 * 100
    assert abs(row["pct"] - expected) < 1e-9


def test_a50_on_a_later_day_shifts_the_window():
    """到了 12-09，“昨夜”就应该是 12-08 那根。"""
    text = _kline(
        [
            ("2026-12-07", "12660.000"),
            ("2026-12-08", "12645.000"),
            ("2026-12-09", "12700.000"),
        ]
    )
    row = parse_a50(text, date(2026, 12, 9))
    assert row["date"] == "12-08"
    assert row["close"] == 12645.0


def test_a50_needs_two_sessions_to_compute_a_change():
    """只有一根时算不出涨跌，宁可不印也不拿 0 充数。"""
    text = _kline([("2026-12-07", "12660.000"), ("2026-12-08", "12645.000")])
    assert parse_a50(text, date(2026, 12, 8)) is None


def test_a50_returns_none_on_unparseable_payload():
    assert parse_a50("<html>404</html>", date(2026, 12, 8)) is None
    assert parse_a50("var _=();", date(2026, 12, 8)) is None


def test_merge_indices_prepends_a50_after_phlx():
    """A50 跟费城半导体一样从新浪补，但排在它后面。"""
    from src.ai.summarizer import _merge_indices

    brief = [{"name": "纳指100", "pct": "-1.64%"}]
    sina = [
        {"name": "费城半导体", "pct": -3.96},
        {"name": "纳指100", "pct": -1.64},
        {"name": "A50期指", "pct": -0.58},
    ]
    out = _merge_indices(brief, sina)
    assert [r["name"] for r in out] == ["费城半导体", "A50期指", "纳指100"]


def test_merge_indices_does_not_duplicate_a50():
    """早盘页自己带了 A50 就不补，否则一行两个 A50。"""
    from src.ai.summarizer import _merge_indices

    brief = [{"name": "A50期指", "pct": "-0.50%"}]
    out = _merge_indices(brief, [{"name": "A50期指", "pct": -0.58}])
    assert len(out) == 1
    assert out[0]["pct"] == "-0.50%"
