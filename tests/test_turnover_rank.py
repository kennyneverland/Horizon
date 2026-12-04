# -*- coding: utf-8 -*-
"""\u6210\u4ea4\u989d\u5206\u4f4d\u7a97\u53e3\u3002

\u4e00\u4e2a\u5b57\u6bb5\u7684\u5bf9\u9519\u4f1a\u76f4\u63a5\u628a\u300c\u7f29\u91cf\u300d\u5199\u6210\u300c\u653e\u91cf\u300d\uff0c\u6240\u4ee5\u7a97\u53e3\u957f\u5ea6\u4e0e\u5207\u7247\u4f4d\u7f6e\u90fd\u8981\u9489\u6b7b\u3002
"""
from scripts.lianban_extra import _rank_window


def test_uses_last_250_only():
    # \u524d 50 \u4e2a\u503c\u5f88\u5927\uff0c\u4e0d\u5e94\u8be5\u8ba1\u5165\u7a97\u53e3
    values = [9999.0] * 50 + [float(i) for i in range(1, 251)]
    out = _rank_window(values, 250.0)
    assert out["window"] == 250
    assert out["pct"] == 100.0


def test_short_history_reports_real_window():
    values = [float(i) for i in range(1, 201)]
    out = _rank_window(values, 100.0)
    assert out["window"] == 200
    assert out["pct"] == 50.0


def test_ignores_missing_values():
    values = [1.0, None, 2.0, None, 3.0]
    out = _rank_window(values, 2.0)
    assert out["window"] == 3
    assert out["pct"] == 66.7


def test_missing_today_yields_none():
    out = _rank_window([1.0, 2.0], None)
    assert out["pct"] is None
    assert out["window"] == 2
