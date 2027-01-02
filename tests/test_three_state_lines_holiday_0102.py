# -*- coding: utf-8 -*-
"""2027-01-02：三态样本只收 A 股交易日，休市日早报档案（2027-01-01 元旦）与周末档案不进样本。"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import three_state_lines as tsl  # noqa: E402


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False))


def test_holiday_and_weekend_theme_verify_skipped(tmp_path, monkeypatch, capsys):
    tv = tmp_path / "data" / "theme_verify"
    for day, dist in [
        ("2026-12-26", {"new": 1, "none": 0, "adverse": 0}),   # 周六
        ("2026-12-31", {"new": 1, "none": 2, "adverse": 0}),   # 交易日
        ("2027-01-01", {"new": 0, "none": 2, "adverse": 0}),   # 元旦休市
        ("2027-01-04", {"new": 2, "none": 1, "adverse": 0}),   # 交易日
    ]:
        _write(tv / ("%s.json" % day), {"date": day, "distribution": dist})
    monkeypatch.setattr(tsl, "ROOT", tmp_path)
    assert tsl.main() == 0
    doc = json.loads((tmp_path / "data" / "gate_metrics" / "three_state_lines.json").read_text(encoding="utf-8"))
    assert [d["date"] for d in doc["days"]] == ["2026-12-31", "2027-01-04"]
    assert doc["sample_days"] == 2
    assert doc["skipped_non_session_dates"] == ["2026-12-26", "2027-01-01"]
    assert [r["date"] for r in doc["rolling"]] == ["2026-12-31", "2027-01-04"]
    assert all(r["window_days"] <= 2 for r in doc["rolling"])
    out = capsys.readouterr().out
    assert "跳过休市日档案 2026-12-26, 2027-01-01" in out


def test_fallback_news_pool_skips_non_session(tmp_path, monkeypatch):
    _write(tmp_path / "data" / "focus_themes" / "2026-12-30.json", {"buckets": {"主线": [{"theme": "机器人", "stocks": []}]}})
    _write(tmp_path / "data" / "news_pool" / "2026-12-31.json", {"items": [{"title": "机器人新品发布", "excerpt": "x"}]})
    _write(tmp_path / "data" / "news_pool" / "2027-01-01.json", {"items": [{"title": "机器人新品发布", "excerpt": "x"}]})
    monkeypatch.setattr(tsl, "ROOT", tmp_path)
    assert tsl.main() == 0
    doc = json.loads((tmp_path / "data" / "gate_metrics" / "three_state_lines.json").read_text(encoding="utf-8"))
    assert [d["date"] for d in doc["days"]] == ["2026-12-31"]
    assert doc["skipped_non_session_dates"] == ["2027-01-01"]
