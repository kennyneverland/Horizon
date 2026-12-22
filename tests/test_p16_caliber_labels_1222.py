# -*- coding: utf-8 -*-
"""12-22 晚报审计 P1-6：断档行标第三方信源口径，兑现行标同花顺概念口径。"""
from __future__ import annotations

import json

import scripts.post_market  # noqa: F401
from scripts.post_market import _matrix_lines
from scripts.post_market_page import render_html
from src.processing import focus_ledger


PAYLOAD = {
    "date": "2026-12-22",
    "kpi": {"date": "2026-12-22"},
    "matrix": {
        "dates": ["2026-12-22"],
        "day": {},
        "lines": [
            {
                "line": "数字经济",
                "today": 0,
                "prev": 1,
                "delta1": -1,
                "delta3": -1,
                "streak": 0,
                "state": "",
            }
        ],
    },
}


def test_faded_row_marks_third_party_caliber_page():
    html = render_html(PAYLOAD, {}, "")
    assert "今日 0 家（第三方信源口径）" in html
    assert "今日 0 家 · 断档" not in html


def test_faded_row_marks_third_party_caliber_text():
    text = "\n".join(_matrix_lines(PAYLOAD))
    assert "今日 0 家（第三方信源口径）" in text


def test_verify_marks_ths_concept_caliber(monkeypatch, tmp_path):
    monkeypatch.setattr(focus_ledger, "_DIR", tmp_path)
    focus_ledger._upsert(
        {
            "date": "2026-12-21",
            "rule_version": 1,
            "model": {
                "主线": [
                    {
                        "theme": "数字经济",
                        "signal": "观察资金是否回流",
                        "stocks": [{"name": "圣龙股份", "role": ""}],
                        "shown": True,
                    }
                ]
            },
            "verify": None,
        }
    )
    payload = {
        "em_zt": [{"c": "603178", "n": "圣龙股份", "lbc": 1}],
        "matrix": {"lines": []},
        "extra": {"theme_members": []},
        "concepts": {"603178": {"concepts": [{"name": "数字经济"}]}},
    }
    focus_ledger.verify(payload, "2026-12-22")
    row = json.loads((tmp_path / "2026-12.jsonl").read_text(encoding="utf-8").splitlines()[0])
    verdict = row["verify"]["verdicts"][0]
    assert verdict["theme_zt_count"] == 1
    assert "同花顺概念口径：圣龙股份" in verdict["why"]
