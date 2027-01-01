# -*- coding: utf-8 -*-
"""2027-01-01：休市日早报不回填命中率，让上一交易日那份按次一交易日收盘回填。

背景：01-01 元旦按计划出版了早报，留下 data/morning_history/2027-01-01.json（无 eval）。
01-04 晚报的早报命中率回填一次只取最新一份未回填档案，会把这份休市日早报按 01-04
收盘回填，并把 12-31 那份挤到 01-05（基准日错位一天）。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import morning_eval as me  # noqa: E402


def _write(tmp_path, day, evaluated=False):
    doc = {"date": day, "items": []}
    if evaluated:
        doc["eval"] = {"as_of": day}
    p = tmp_path / f"{day}.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return p


def test_is_session_skips_weekday_holiday_and_weekend():
    assert me._is_session("2026-12-31") is True
    assert me._is_session("2027-01-04") is True
    assert me._is_session("2027-01-01") is False  # 元旦，周五
    assert me._is_session("2027-01-02") is False  # 周六


def test_pending_skips_holiday_brief_so_previous_day_is_backfilled(tmp_path):
    files = [
        _write(tmp_path, "2026-12-30", evaluated=True),
        _write(tmp_path, "2026-12-31"),
        _write(tmp_path, "2027-01-01"),
    ]
    targets = me._pending(files, "2027-01-04")
    assert [p.stem for p in targets] == ["2026-12-31"]
    # 01-04 当晚只回填 12-31 这一份，按 01-04 收盘；01-01 那份不入选
    assert me._pending(files, "2027-01-05")[0].stem == "2026-12-31"


def test_pending_keeps_evaluated_files_out(tmp_path):
    files = [_write(tmp_path, "2026-12-31", evaluated=True)]
    assert me._pending(files, "2027-01-04") == []
