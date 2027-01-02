# -*- coding: utf-8 -*-
"""2027-01-03：is_laggard_broken 每日落盘（laggard_broken.save_day）验收。"""
import json

from src.processing import laggard_broken


def _bars(closes):
    rows = []
    for i, c in enumerate(closes):
        rows.append(["2026-12-%02d" % (i + 1), c, c, c, c])
    return rows


def _setup(tmp_path, last_day="2026-12-31"):
    closes = [10.0] * 21
    closes[-1] = 8.0  # 收盘 < MA20 且当日跌超 3%
    bars = {"000001": _bars(closes), "000002": _bars(closes), "000003": _bars(closes)}
    for code, rows in bars.items():
        rows[-1][0] = last_day
    pool = {
        "themes": {
            "甲题材": {
                "members": [
                    {"code": "000001", "name": "A", "rank": 6},
                    {"code": "000002", "name": "B", "rank": 7},
                    {"code": "000003", "name": "C", "rank": 1},
                ]
            }
        }
    }
    (tmp_path / "data/theme_pool").mkdir(parents=True)
    (tmp_path / "data/theme_pool/pool.json").write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data/theme_pool/members_60d.json").write_text(
        json.dumps({"built_at": "2027-01-02T00:46:25+08:00", "bars": bars}), encoding="utf-8"
    )
    return tmp_path


def test_save_day_writes_lf_file_and_is_idempotent(tmp_path):
    root = _setup(tmp_path)
    result = laggard_broken.save_day("2026-12-31", root=root)
    assert result is not None
    assert result["state_counts"] == {"True": 1, "False": 0, "数据不足": 0}
    out = root / "data/laggard_broken/2026-12-31.json"
    assert out.exists()
    raw = out.read_bytes()
    assert b"\r\n" not in raw
    first = raw
    again = laggard_broken.save_day("2026-12-31", root=root)
    assert again is not None and out.read_bytes() == first
    assert result["source"]["bars_built_at"] == "2027-01-02T00:46:25+08:00"


def test_save_day_skips_when_bars_not_covering_date(tmp_path):
    root = _setup(tmp_path)
    assert laggard_broken.save_day("2027-01-04", root=root) is None
    assert not (root / "data/laggard_broken/2027-01-04.json").exists()


def test_save_day_defaults_to_latest_bar_date(tmp_path):
    root = _setup(tmp_path)
    result = laggard_broken.save_day(None, root=root)
    assert result is not None and result["date"] == "2026-12-31"
