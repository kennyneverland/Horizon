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


def test_theme_pool_loads_budget_without_src_package(tmp_path):
    """2026-12-22：theme-pool 工作流不装依赖，计数器不能走 src 包 import（会拉 pydantic）。"""
    import os
    import subprocess
    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parent.parent
    code = (
        "import importlib.abc, sys\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        if name == 'src.processing' or name.startswith('src.processing.'):\n"
        "            raise ModuleNotFoundError('No module named pydantic')\n"
        "sys.meta_path.insert(0, Block())\n"
        "import scripts.build_theme_pool as b\n"
        "b._budget_consume('lianban', 40, note='t')\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo)
    r = subprocess.run([sys.executable, "-c", code], cwd=str(tmp_path), env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    doc = json.loads((tmp_path / "data" / "request_budget.json").read_text(encoding="utf-8"))
    assert doc["sources"]["lianban"]["count"] == 1
    assert doc["sources"]["lianban"]["limit"] == 40
