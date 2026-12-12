# -*- coding: utf-8 -*-
"""成员表时间字段：每块自记 fetched_at，顶层只作汇总。

2026-12-12 盘点发现的问题：成员表是「一次抓一个概念」攒出来的，顶层
fetched_at 只有一个值，补录时不同步刷新就出现「字段说 12-11、note 说
12-12 补过」这种不可信记录。这一组用例锁住修复后的行为。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from build_ths_members import upsert_concept  # noqa: E402


def _members(n: int) -> list:
    return [{"code": f"{600000 + i}.SH", "name": f"股{i}", "strength": None, "desc": ""} for i in range(n)]


def test_first_concept_sets_top_level():
    doc = {"schema": 1, "concepts": {}}
    upsert_concept(doc, "乳业", _members(3), "2026-12-10")
    assert doc["concepts"]["乳业"]["fetched_at"] == "2026-12-10"
    assert doc["fetched_at"] == "2026-12-10"


def test_top_level_follows_latest_block():
    doc = {"schema": 1, "concepts": {}}
    upsert_concept(doc, "乳业", _members(3), "2026-12-10")
    upsert_concept(doc, "猪肉", _members(2), "2026-12-12")
    assert doc["fetched_at"] == "2026-12-12"
    # 老块保留自己的日期，不被新块覆盖
    assert doc["concepts"]["乳业"]["fetched_at"] == "2026-12-10"


def test_old_block_stamp_survives_even_if_written_later():
    """先写新日期、再写旧日期的块，顶层不能被拉回旧值。"""
    doc = {"schema": 1, "concepts": {}}
    upsert_concept(doc, "猪肉", _members(2), "2026-12-12")
    upsert_concept(doc, "乳业", _members(3), "2026-12-10")
    assert doc["fetched_at"] == "2026-12-12"


def test_upsert_returns_previous_block():
    doc = {"schema": 1, "concepts": {}}
    upsert_concept(doc, "乳业", _members(3), "2026-12-10")
    old = upsert_concept(doc, "乳业", _members(5), "2026-12-12")
    assert old["member_count"] == 3
    assert doc["concepts"]["乳业"]["member_count"] == 5
    assert doc["concepts"]["乳业"]["fetched_at"] == "2026-12-12"


def test_source_filled_once():
    doc = {"schema": 1, "concepts": {}}
    upsert_concept(doc, "乳业", _members(1), "2026-12-10")
    assert doc["source"] == "ths_ifind"
