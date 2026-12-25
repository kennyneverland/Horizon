# -*- coding: utf-8 -*-
import json
from pathlib import Path

from src.processing import ths_stock_metrics as sm


def _w(p: Path, date: str, stocks: dict, source: str = "ths"):
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{date}.json").write_text(json.dumps({"source": source, "stocks": stocks}), encoding="utf-8")


def test_d5_accumulates_five_ths_days(tmp_path):
    base = tmp_path / "stock_flow"
    for d, v in [("2026-12-21", 1.0), ("2026-12-22", 2.0), ("2026-12-23", 3.0), ("2026-12-24", 4.0)]:
        _w(base, d, {"600000": {"y_net": v}})
    sm.save_stock_flow_ths(str(tmp_path), "2026-12-25", {"600000": {"y_net": 5.0}, "000001": {"y_net": 0.5}})
    doc = json.loads((base / "2026-12-25.json").read_text(encoding="utf-8"))
    assert doc["source"] == "ths"
    assert doc["stocks"]["600000"]["d5_net"] == 15.0
    assert doc["stocks"]["000001"]["d5_net"] is None


def test_d5_missing_one_day_stays_none(tmp_path):
    base = tmp_path / "stock_flow"
    for d in ["2026-12-21", "2026-12-22", "2026-12-24"]:
        _w(base, d, {"600000": {"y_net": 1.0}})
    sm.save_stock_flow_ths(str(tmp_path), "2026-12-25", {"600000": {"y_net": 1.0}})
    doc = json.loads((base / "2026-12-25.json").read_text(encoding="utf-8"))
    assert doc["stocks"]["600000"]["d5_net"] is None


def test_post_market_uses_ths_not_eastmoney():
    src = (Path(__file__).resolve().parents[1] / "scripts" / "post_market.py").read_text(encoding="utf-8")
    assert "fetch_stock_flow_ths" in src
    assert "fetch_stock_flow_eastmoney" not in src


def test_d5_ignores_non_ths_history(tmp_path):
    base = tmp_path / "stock_flow"
    for d in ["2026-12-21", "2026-12-22", "2026-12-24"]:
        _w(base, d, {"600000": {"y_net": 1.0}})
    _w(base, "2026-12-23", {"600000": {"y_net": 9.0}}, source="eastmoney")
    sm.save_stock_flow_ths(str(tmp_path), "2026-12-25", {"600000": {"y_net": 1.0}})
    doc = json.loads((base / "2026-12-25.json").read_text(encoding="utf-8"))
    assert doc["stocks"]["600000"]["d5_net"] is None
