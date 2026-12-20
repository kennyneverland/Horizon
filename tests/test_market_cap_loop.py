# -*- coding: utf-8 -*-
import json
from src.processing import market_cap_loop as m


def test_band_of():
    assert m.band_of(10) == "small"
    assert m.band_of(50) == "mid"
    assert m.band_of(200) == "large"
    assert m.band_of(None) is None
    assert m.band_of(0) is None


def test_compute_bands_and_sort(tmp_path, monkeypatch):
    ledger = tmp_path / "2026-12.jsonl"
    doc = {
        "date": "2026-12-18",
        "model": {"mainline": [{"theme": "T", "stocks": [
            {"name": "A", "code": "000001", "float_mv": 30},
            {"name": "B", "code": "000002", "float_mv": 100},
            {"name": "C", "code": "000003", "float_mv": 500},
        ]}]},
        "verify": {"checked_on": "2026-12-19", "verdicts": [{"hit": True, "stocks": [
            {"name": "A", "code": "000001", "pct": 10.0, "limit_up": True},
            {"name": "B", "code": "000002", "pct": 2.0, "limit_up": False},
            {"name": "C", "code": "000003", "pct": -1.0, "limit_up": False},
        ]}]},
    }
    ledger.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setattr(m, "LEDGER_GLOB", str(tmp_path / "*.jsonl"))
    monkeypatch.setattr(m, "BANDS_PATH", tmp_path / "bands.json")
    out = m.compute_bands(20)
    assert out["total_n"] == 3
    assert out["bands"]["small"]["n"] == 1
    assert out["bands"]["small"]["limit_up_rate"] == 100.0
    assert out["bands"]["mid"]["avg_pct"] == 2.0
    rows = [{"stocks": [
        {"name": "C", "float_mv": 500}, {"name": "A", "float_mv": 30}, {"name": "B", "float_mv": 100},
    ]}]
    m.sort_stocks(rows, {"small": 1.5, "mid": 1.0, "large": 0.5})
    assert [s["name"] for s in rows[0]["stocks"]] == ["A", "B", "C"]
    assert rows[0]["stocks"][0]["band_weight"] == 1.5
