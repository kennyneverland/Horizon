# -*- coding: utf-8 -*-
"""2026-12-23 早报题材行下的板块数据行（删盘面回执/盘面晚报关注后）。"""
import json

from src.ai import summarizer


def _seed(tmp_path):
    d = tmp_path / "market_history"
    d.mkdir(parents=True)
    (d / "2026-12-22.json").write_text(json.dumps({
        "strength_all": [{"name": "机器人概念", "pct": -1.49, "net": -258.16}],
        "lines": [{"line": "机器人", "today": 8, "streak": 10}],
        "board_flow": {
            "source": "lianban",
            "concept": [{"name": "机器人概念", "net": -231.11, "net_5d": -609.78}],
            "industry": [],
        },
    }, ensure_ascii=False), encoding="utf-8")
    o = tmp_path / "opening"
    o.mkdir()
    (o / "20261223.json").write_text(json.dumps({
        "concepts": {"all": [{"n": "机器人概念", "p": -0.40}]},
    }, ensure_ascii=False), encoding="utf-8")


def test_sector_line_full(tmp_path):
    _seed(tmp_path)
    line = summarizer._sector_line(
        {"name": "机器人概念", "board": {"date": "20261222"}}, root=str(tmp_path), today="20261223"
    )
    assert "昨日 -1.49%" in line and "今日 09:45 -0.40%" in line
    assert "昨日主线（连续 10 天）" in line
    assert "昨日主力净额 -231.11 亿（第三方口径）" in line
    assert "5 日主力净额 -609.78 亿（第三方口径）" in line


def test_sector_line_missing_is_dash(tmp_path):
    line = summarizer._sector_line(
        {"name": "算力租赁", "board": {"date": "20261222"}}, root=str(tmp_path), today="20261223"
    )
    assert "昨日 —" in line and "今日 09:45 —" in line
    assert "昨日未进主线" in line
    assert "昨日主力净额 —" in line and "5 日主力净额 —" in line


def test_sector_line_fallback_ths_label(tmp_path):
    d = tmp_path / "market_history"
    d.mkdir(parents=True)
    (d / "2026-12-22.json").write_text(json.dumps({
        "strength_all": [{"name": "机器人概念", "pct": -1.49, "main_force_net": 3.2}],
    }, ensure_ascii=False), encoding="utf-8")
    o = tmp_path / "opening"
    o.mkdir()
    (o / "20261223.json").write_text(json.dumps({
        "concepts": {"all": [{"n": "机器人概念", "p": -0.40}]},
    }, ensure_ascii=False), encoding="utf-8")
    line = summarizer._sector_line(
        {"name": "机器人概念", "board": {"date": "20261222"}}, root=str(tmp_path), today="20261223"
    )
    assert "昨日主力净额 +3.20 亿（同花顺）" in line


def _seed_board(tmp_path, board_flow):
    d = tmp_path / "market_history"
    d.mkdir(parents=True)
    (d / "2026-12-22.json").write_text(json.dumps({
        "strength_all": [{"name": "机器人概念", "pct": -1.49}],
        "board_flow": board_flow,
    }, ensure_ascii=False), encoding="utf-8")
    o = tmp_path / "opening"
    o.mkdir()
    (o / "20261223.json").write_text(json.dumps({
        "concepts": {"all": [{"n": "机器人概念", "p": -0.40}]},
    }, ensure_ascii=False), encoding="utf-8")
    return summarizer._sector_line(
        {"name": "机器人概念", "board": {"date": "20261222"}}, root=str(tmp_path), today="20261223"
    )


def test_sector_line_missing_source_labels_third(tmp_path):
    line = _seed_board(tmp_path, {
        "concept": [{"name": "机器人概念", "net": -1.0, "net_5d": -2.0}],
    })
    assert "昨日主力净额 -1.00 亿（第三方口径）" in line
    assert "5 日主力净额 -2.00 亿（第三方口径）" in line


def test_sector_line_eastmoney_label(tmp_path):
    line = _seed_board(tmp_path, {
        "source": "eastmoney",
        "concept": [{"name": "机器人概念", "net": -1.0, "net_5d": -2.0}],
    })
    assert "5 日主力净额 -2.00 亿（东方财富）" in line
    assert "连板网" not in line
