# -*- coding: utf-8 -*-
"""2027-01-01：早报关联个股用前一交易日 stock_flow 落盘发布前日/前5日主力净额（同花顺口径）。"""
import json

from src.ai import summarizer
from src.processing import ths_stock_metrics as sm


def _write_flow(root, day, source="ths", stocks=None):
    d = root / "stock_flow"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.json").write_text(
        json.dumps({"date": day, "source": source, "stocks": stocks or {}}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_load_stock_flow_doc_requires_ths(tmp_path):
    _write_flow(tmp_path, "2026-12-23", source="eastmoney", stocks={"300324": {"y_net": 0.12, "d5_net": -0.34}})
    assert sm.load_stock_flow_doc(str(tmp_path), "20261223") is None
    _write_flow(tmp_path, "2026-12-23", source="ths", stocks={"300324": {"y_net": 0.12, "d5_net": -0.34}})
    doc = sm.load_stock_flow_doc(str(tmp_path), "20261223")
    assert doc and doc["source"] == "ths"
    assert sm.load_stock_flow_doc(str(tmp_path), "2026-12-24") is None


def test_stock_flow_metrics_values_and_missing(tmp_path):
    _write_flow(tmp_path, "2026-12-23", stocks={"300324": {"y_net": 0.12, "d5_net": -0.34}, "688256": {"y_net": None, "d5_net": None}})
    doc = sm.load_stock_flow_doc(str(tmp_path), "2026-12-23")
    m = sm.stock_flow_metrics(doc, "300324")
    assert m == {"main_force_net": 0.12, "main_force_net_5d": -0.34}
    assert sm.stock_flow_metrics(doc, "688256") == {"main_force_net": None, "main_force_net_5d": None}
    assert sm.stock_flow_metrics(doc, "000001") == {"main_force_net": None, "main_force_net_5d": None}
    assert sm.stock_flow_metrics(None, "300324") == {"main_force_net": None, "main_force_net_5d": None}


def test_stock_metric_rows_flow_bits_separate_from_model_bits(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {"300324": {"y_pct": 1.0, "gain60": 5.0}})
    monkeypatch.setattr(sm, "ensure_opening_quotes", lambda root, today, codes: {"300324": {"pct": 0.5}})
    _write_flow(tmp_path, "2026-12-23", stocks={"300324": {"y_net": 0.12, "d5_net": -0.34}})
    theme = {"name": "测试", "members": ["旋极信息(300324)"], "board": {"date": "20261223"}}
    rows = summarizer._stock_metric_rows(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    row = rows[0]
    assert all("主力净额" not in b for b in row["bits"])  # bits 只放涨跌幅与 60 日位置，主力净额单列 flow_bits
    assert row["flow_bits"] == ["前日主力净额 +0.12 亿（同花顺）", "前5日主力净额 -0.34 亿（同花顺）"]


def test_stock_lines_renders_flow_and_dash(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {})
    monkeypatch.setattr(sm, "ensure_opening_quotes", lambda root, today, codes: {})
    theme = {"name": "测试", "members": ["旋极信息(300324)"], "board": {"date": "20261223"}}
    lines = summarizer._stock_lines(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    assert "前日主力净额 —" in lines[1] and "前5日主力净额 —" in lines[1]
    _write_flow(tmp_path, "2026-12-23", stocks={"300324": {"y_net": 0.12, "d5_net": None}})
    lines = summarizer._stock_lines(theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224")
    assert "前日主力净额 +0.12 亿（同花顺）" in lines[1]
    assert "前5日主力净额 —" in lines[1]
