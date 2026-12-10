# -*- coding: utf-8 -*-
"""快照按交易日归档：主文件每次覆盖，回放得靠这份留档。"""

import json

from src.processing import mainline


def test_snapshot_is_archived_under_its_trading_day(tmp_path):
    target = tmp_path / "mainline_snapshot.json"
    mainline._archive_snapshot(target, '{"dates":["12-08"]}', "12-08")
    archive = tmp_path / "mainline_snapshot_12-08.json"
    assert archive.read_text(encoding="utf-8") == '{"dates":["12-08"]}'


def test_the_first_copy_of_a_day_is_kept(tmp_path):
    """同一天多次 refresh 只留第一次：先写进来的那份才是开盘时的样子。"""
    target = tmp_path / "mainline_snapshot.json"
    mainline._archive_snapshot(target, "first", "12-08")
    mainline._archive_snapshot(target, "second", "12-08")
    assert (tmp_path / "mainline_snapshot_12-08.json").read_text(encoding="utf-8") == "first"


def test_a_snapshot_without_a_date_writes_nothing(tmp_path):
    mainline._archive_snapshot(tmp_path / "mainline_snapshot.json", "x", "")
    assert list(tmp_path.glob("mainline_snapshot_*.json")) == []

def test_refresh_writes_the_archive_itself(tmp_path, monkeypatch):
    """归档不是只有 helper：refresh 真跑一遍，落盘得带上日期那份。"""
    snapshot = {
        "built": "12-10",
        "dates": ["12-10", "12-09"],
        "totals": {"12-10": 1, "12-09": 0},
        "lines": {"量子科技": {"12-10": 1, "12-09": 0}},
    }
    monkeypatch.setattr(mainline, "fetch_listing", lambda *a, **k: "<html></html>")
    monkeypatch.setattr(mainline, "parse_mainline", lambda page: dict(snapshot))
    try:
        mainline.refresh(tmp_path)
    finally:
        mainline.reset_state()
    archived = tmp_path / "mainline_snapshot_12-10.json"
    assert json.loads(archived.read_text(encoding="utf-8"))["dates"] == ["12-10", "12-09"]
