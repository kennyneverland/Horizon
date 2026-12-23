# -*- coding: utf-8 -*-
"""zt_pool 落盘与留痕字段的单测。"""

import json

from src.processing import zt_pool

EASTMONEY_ROW = {
    "c": "300123",
    "n": "某票",
    "zdp": 10.01,
    "hs": 12.5,
    "fund": 88000000,
    "fbt": "09:31:02",
    "zbc": 1,
    "lbc": 2,
    "hybk": "计算机",
}


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_save_writes_source_and_fetched_at(tmp_path):
    n = zt_pool.save([EASTMONEY_ROW], "2026-12-11", tmp_path, source="eastmoney")
    assert n == 1
    doc = _read(tmp_path / "2026-12-11.json")
    assert doc["date"] == "2026-12-11"
    assert doc["source"] == "eastmoney"
    assert doc["fetched_at"]  # 缺省取写入时刻，不能为空
    assert len(doc["rows"]) == 1


def test_save_without_source_omits_field(tmp_path):
    """空 source 不落字段——历史文件没有来源记录，不拿推断值回填。"""
    zt_pool.save([EASTMONEY_ROW], "2026-12-11", tmp_path)
    doc = _read(tmp_path / "2026-12-11.json")
    assert "source" not in doc
    assert doc["fetched_at"]


def test_save_explicit_fetched_at(tmp_path):
    zt_pool.save(
        [EASTMONEY_ROW],
        "2026-12-11",
        tmp_path,
        source="eastmoney",
        fetched_at="2026-12-11T18:40:00",
    )
    doc = _read(tmp_path / "2026-12-11.json")
    assert doc["fetched_at"] == "2026-12-11T18:40:00"


def test_save_dedupes_repeated_rows(tmp_path):
    """东财 pool 会返回完全重复的记录，不去重会把家数吹胀。"""
    n = zt_pool.save([EASTMONEY_ROW, dict(EASTMONEY_ROW)], "2026-12-11", tmp_path)
    assert n == 1


def test_save_maps_short_fields(tmp_path):
    zt_pool.save([EASTMONEY_ROW], "2026-12-11", tmp_path)
    row = _read(tmp_path / "2026-12-11.json")["rows"][0]
    assert row["code"] == "300123"
    assert row["name"] == "某票"
    assert row["turnover"] == 12.5
    assert row["seal_amount"] == 88000000
    assert row["open_times"] == 1
    assert row["boards"] == 2


def test_save_empty_returns_zero_and_writes_nothing(tmp_path):
    assert zt_pool.save([], "2026-12-11", tmp_path) == 0
    assert zt_pool.save([EASTMONEY_ROW], "", tmp_path) == 0
    assert list(tmp_path.glob("*.json")) == []


def test_save_drops_row_without_name(tmp_path):
    assert zt_pool.save([{"c": "300123"}], "2026-12-11", tmp_path) == 0


def test_industry_fallback_reads_landed_ths_members():
    from src.processing import ths_finance

    hit = ths_finance.lookup_industries_from_members(["000010", "002501", "603196", "999999"])
    assert hit == {"000010": "建筑装饰", "002501": "工业金属", "603196": "服装家纺"}
