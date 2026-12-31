# -*- coding: utf-8 -*-
"""2026-12-23 早报关联个股区方案第 3 条：每行一只 + 指标行。"""
import json

from src.ai import summarizer
from src.processing import ths_stock_metrics as sm


def test_parse_member():
    assert sm.parse_member("旋极信息(300324)（近 10 日走弱）") == ("旋极信息", "300324", "近 10 日走弱")
    assert sm.parse_member("寒武纪（688256）") == ("寒武纪", "688256", "")


def test_stock_lines_full(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {
        "300324": {"y_pct": -1.51, "gain60": 10.63, "new_high60": False, "high60_dist": -36.3}
    })
    o = tmp_path / "opening"
    o.mkdir()
    (o / "20261224.json").write_text(json.dumps({"stock_quotes": {"300324": {"pct": 1.23}}}), encoding="utf-8")
    f = tmp_path / "stock_flow"
    f.mkdir()
    (f / "2026-12-23.json").write_text(
        json.dumps({"source": "ths", "stocks": {"300324": {"y_net": 0.12, "d5_net": -0.34}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    theme = {"name": "测试", "members": ["旋极信息(300324)（近 10 日走弱）"],
             "board": {"date": "20261223", "lead": "旋极信息"},
             "stock_summaries": {"300324": "双轮驱动"}}
    lines = summarizer._stock_lines(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    assert lines[0] == "  - 旋极信息 300324（正主）（近 10 日走弱）"
    assert "昨日 -1.51%" in lines[1] and "今日 09:45 +1.23%" in lines[1]
    # 2027-01-01 用户要求：个股主力净额也上早报，按前交易日 stock_flow 落盘发布前日/前5日
    assert "前日主力净额 +0.12 亿（同花顺）" in lines[1]
    assert "前5日主力净额 -0.34 亿（同花顺）" in lines[1]
    assert "60 日 +10.63%" in lines[1] and "距 60 日高点 -36.30%" in lines[1]
    assert lines[1].endswith("双轮驱动")


def test_stock_lines_missing_is_dash(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {})
    theme = {"name": "测试", "members": ["寒武纪（688256）"], "board": {"date": "20261223"}}
    lines = summarizer._stock_lines(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    assert lines[0] == "  - 寒武纪 688256"
    assert "昨日 —" in lines[1] and "今日 09:45 —" in lines[1]
    assert "前日主力净额 —" in lines[1] and "前5日主力净额 —" in lines[1]
    assert "60 日 — · 距 60 日高点 —" in lines[1]


def test_stock_lines_new_high(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {
        "688256": {"y_pct": 2.0, "gain60": 88.0, "new_high60": True, "high60_dist": 0.0}
    })
    theme = {"name": "测试", "members": ["寒武纪（688256）"], "board": {"date": "20261223"}}
    lines = summarizer._stock_lines(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    assert "创 60 日新高" in lines[1]


def test_parse_quote_pct():
    text = 'quotebridge_v6_realhead_hs_300324_last({"items":{"199112":"-1.51","name":"旋极信息"}})'
    assert sm._parse_quote_pct(text) == -1.51
    assert sm._parse_quote_pct('{"items":{"199112":""}}') is None
    assert sm._parse_quote_pct(None) is None


def test_ensure_opening_quotes_fetches_and_writes(tmp_path, monkeypatch):
    o = tmp_path / "opening"
    o.mkdir()
    (o / "20261224.json").write_text(json.dumps({"date": "20261224", "stock_quotes": {"300324": {"pct": 1.23}}}), encoding="utf-8")
    monkeypatch.setattr(sm, "fetch_quote_many", lambda codes, today="": {"688256": {"pct": 2.5}})
    quotes = sm.ensure_opening_quotes(str(tmp_path), "20261224", ["300324", "688256"])
    assert quotes["300324"]["pct"] == 1.23 and quotes["688256"]["pct"] == 2.5
    doc = json.loads((o / "20261224.json").read_text(encoding="utf-8"))
    assert doc["stock_quotes"]["688256"]["pct"] == 2.5
    assert doc["stock_quotes_at"]


def test_stock_lines_fetches_missing_quote(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {
        "688256": {"y_pct": 2.0, "gain60": 88.0, "new_high60": True, "high60_dist": 0.0}
    })
    monkeypatch.setattr(sm, "fetch_quote_many", lambda codes, today="": {"688256": {"pct": 2.5}})
    o = tmp_path / "opening"
    o.mkdir()
    (o / "20261224.json").write_text(json.dumps({"date": "20261224"}), encoding="utf-8")
    theme = {"name": "测试", "members": ["寒武纪（688256）"], "board": {"date": "20261223"}}
    lines = summarizer._stock_lines(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    assert "今日 09:45 +2.50%" in lines[1]
