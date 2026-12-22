# -*- coding: utf-8 -*-
"""2026-12-22 P1-12 候选数口径定稿：统计行与推送用「分析后」数，四个数写入 morning_history.counts。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_orchestrator_uses_analyzed_count_for_stat_line_and_webhook():
    src = (ROOT / "src" / "orchestrator.py").read_text(encoding="utf-8")
    assert "len(analyzed_items),\n                    language=lang," in src
    assert "all_items_count=len(analyzed_items)," in src
    assert "all_items_count=len(all_items)" not in src
    assert "fetched=len(all_items)," in src
    assert "merged=len(merged_items)," in src


def test_morning_history_persists_four_counts(tmp_path, monkeypatch):
    from src.processing import morning_history as mh

    class _Item:
        id = "1"
        title = "t"
        url = "u"
        metadata = {}

    monkeypatch.setattr(mh, "_source_label", lambda item: "src")
    monkeypatch.setattr(mh, "_profile_of", lambda item, default: default)
    monkeypatch.setattr(mh, "_score_of", lambda item: 1)
    path = mh.write_morning_history(
        [_Item()], tmp_path, today="2026-12-22", analyzed=595, fetched=613, merged=600
    )
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["counts"]["fetched"] == 613
    assert doc["counts"]["merged"] == 600
    assert doc["counts"]["analyzed"] == 595
    assert doc["counts"]["reported"] == 1
