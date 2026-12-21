# -*- coding: utf-8 -*-
"""每日请求预算计数器测试。"""

from __future__ import annotations

import json

import pytest

from src.processing import request_budget as rb


def test_consume_increments_and_persists(tmp_path):
    p = tmp_path / "budget.json"
    rb.consume("lianban", 2, path=p)
    rb.consume("lianban", 2, path=p)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["sources"]["lianban"]["count"] == 2
    assert doc["sources"]["lianban"]["limit"] == 2


def test_consume_blocks_over_limit(tmp_path):
    p = tmp_path / "budget.json"
    rb.consume("lianban", 1, path=p)
    with pytest.raises(rb.BudgetExceeded):
        rb.consume("lianban", 1, path=p)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["sources"]["lianban"]["count"] == 1


def test_sources_are_independent(tmp_path):
    p = tmp_path / "budget.json"
    rb.consume("lianban", 1, path=p)
    rb.consume("other", 1, path=p)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert set(doc["sources"]) == {"lianban", "other"}
