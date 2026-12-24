# -*- coding: utf-8 -*-
"""2026-12-24：预算按「一趟」计，列表页撞预算按正常收工。

背景：第 67 号 03:51 跑完记满 40/40 并提交，68/69 号同一天开局读到 40/40，
在列表页就被拦下、退出码 1。
"""

from __future__ import annotations

import json
import sys

import pytest

from src.processing import request_budget as rb


def test_same_run_accumulates_and_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "101")
    p = tmp_path / "budget.json"
    rb.consume("lianban", 2, path=p)
    rb.consume("lianban", 2, path=p)
    with pytest.raises(rb.BudgetExceeded):
        rb.consume("lianban", 2, path=p)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["run_id"] == "101"
    assert doc["sources"]["lianban"]["count"] == 2


def test_new_run_resets_counter(tmp_path, monkeypatch):
    p = tmp_path / "budget.json"
    monkeypatch.setenv("GITHUB_RUN_ID", "101")
    rb.consume("lianban", 2, path=p)
    rb.consume("lianban", 2, path=p)
    # 换一趟（新的 run id）：从 0 开始，不被上一趟记满的 40/40 拦住
    monkeypatch.setenv("GITHUB_RUN_ID", "102")
    rb.consume("lianban", 2, path=p)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["run_id"] == "102"
    assert doc["sources"]["lianban"]["count"] == 1


def test_listing_budget_exceeded_returns_zero(tmp_path, monkeypatch):
    import scripts.build_theme_pool as btp

    out = tmp_path / "pool.json"
    out.write_text(
        json.dumps({"themes": {"A": {"members": []}}}, ensure_ascii=False), encoding="utf-8"
    )
    before = out.read_text(encoding="utf-8")
    exc_cls = btp._budget_module().BudgetExceeded

    def boom(url):
        raise exc_cls("lianban 本趟请求预算已用尽（40/40）")

    monkeypatch.setattr(btp, "fetch", boom)
    monkeypatch.setattr(sys, "argv", ["build_theme_pool.py", "--out", str(out), "--batch", "2"])
    rc = btp.main()
    assert rc == 0
    assert out.read_text(encoding="utf-8") == before


def test_listing_other_error_still_returns_one(tmp_path, monkeypatch):
    import scripts.build_theme_pool as btp

    out = tmp_path / "pool.json"
    out.write_text(json.dumps({"themes": {}}, ensure_ascii=False), encoding="utf-8")

    def boom(url):
        raise OSError("connection reset")

    monkeypatch.setattr(btp, "fetch", boom)
    monkeypatch.setattr(sys, "argv", ["build_theme_pool.py", "--out", str(out), "--batch", "2"])
    rc = btp.main()
    assert rc == 1
