# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import resonance_shadow as rs  # noqa: E402


def test_call_model_missing_key_returns_meta(monkeypatch):
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    out, meta = rs._call_model([{"concept": "测试"}])
    assert out == {}
    assert meta["called"] is False
    assert "未配置" in meta["error"]


def test_main_records_model_called_false(tmp_path, monkeypatch):
    zt = tmp_path / "data" / "zt_pool"
    zt.mkdir(parents=True)
    (zt / "2026-12-25.json").write_text(
        json.dumps({"rows": []}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(rs, "ROOT", tmp_path)
    monkeypatch.setattr(rs, "load_members", lambda: {"concepts": {"测试概念": {"members": []}}})
    monkeypatch.setattr(rs, "limit_up_code_set", lambda rows: set())
    monkeypatch.setattr(
        rs,
        "concept_stats",
        lambda concept, members, codes: {
            "member_count": 100,
            "matched": 6,
            "in_concept_rate": 0.06,
            "market_total": 50,
        },
    )
    monkeypatch.setattr(
        rs, "_call_model", lambda items: ({}, {"called": False, "error": "DASHSCOPE_API_KEY 未配置"})
    )
    monkeypatch.setattr(sys, "argv", ["resonance_shadow.py", "--date", "2026-12-25"])
    assert rs.main() == 0
    doc = json.loads((tmp_path / "data" / "resonance_shadow" / "2026-12-25.json").read_text(encoding="utf-8"))
    assert doc["model_called"] is False
    assert doc["model_error"] == "DASHSCOPE_API_KEY 未配置"
    assert doc["items"][0]["model_called"] is False
    assert doc["items"][0]["model_verdict"] == "维持"
