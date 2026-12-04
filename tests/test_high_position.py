# -*- coding: utf-8 -*-
"""60 \u65e5\u9ad8\u70b9\u7684\u4e09\u79cd\u8bfb\u6cd5\u3002

\u65e7\u6587\u6848\u300c\u65b0\u9ad8 +6.8%\u300d\u4f1a\u88ab\u8bfb\u6210\u300c\u8ddd\u65b0\u9ad8\u8fd8\u5dee 6.8%\u300d\uff1b\u300c+0.0%\u300d\u66fe\u5370\u6210\u300c\u65b0\u9ad8 +0.0%\u300d\uff0c
\u50cf\u4e00\u4e2a\u6ca1\u610f\u4e49\u7684\u6570\u5b57\u3002
"""
from scripts.lianban_extra import high_position


def test_breakout_reads_as_above_prior_high():
    assert high_position("+6.8%") == "\u9ad8\u4e8e\u524d\u9ad8 +6.8%"
    assert high_position("+6.8%", long=False) == "\u9ad8\u4e8e\u524d\u9ad8 +6.8%"


def test_flat_prints_as_new_high():
    assert high_position("+0.0%") == "\u521b 60 \u65e5\u65b0\u9ad8"
    assert high_position("+0.0%", long=False) == "\u521b 60 \u65e5\u65b0\u9ad8"


def test_below_high_keeps_distance_prefix_only_in_prose():
    assert high_position("-1.1%") == "\u8ddd\u9ad8\u70b9 -1.1%"
    assert high_position("-1.1%", long=False) == "-1.1%"


def test_empty_stays_empty():
    assert high_position("") == ""
    assert high_position(None) == ""
