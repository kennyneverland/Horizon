# -*- coding: utf-8 -*-
"""隔日回验接晚报固定块的守卫测试。

锁三件事：
1. 读者版页面不再渲染「隔日回验」段落；
2. 内部数据仍由 post_market._theme_next_day 从昨日 analysis + 今日 zt_pool 生成并落盘。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

import scripts.post_market as _post_market  # noqa: F401 - 先把 scripts/ 加进 sys.path

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_theme_next_day", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_page_no_longer_renders_theme_next_day_section():
    source = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    assert "_theme_next_day_html" not in source
    assert "昨日早报未选题材回顾" not in source
    assert "隔日回验" not in source


def _members(codes):
    return {"members": [{"code": c, "name": c} for c in codes]}


def test_post_market_builds_and_dumps_from_yesterday_analysis(tmp_path, monkeypatch, post_market):
    (tmp_path / "data" / "analysis").mkdir(parents=True)
    (tmp_path / "data" / "zt_pool").mkdir(parents=True)
    (tmp_path / "data" / "theme_pool").mkdir(parents=True)
    (tmp_path / "data" / "analysis" / "20261214.jsonl").write_text(
        json.dumps({"id": "a", "gated": True, "themes": ["量子科技"]}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "zt_pool" / "2026-12-14.json").write_text(
        json.dumps({"date": "2026-12-14", "rows": [{"code": "600001", "name": "甲"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "data" / "zt_pool" / "2026-12-15.json").write_text(
        json.dumps(
            {"date": "2026-12-15", "rows": [
                {"code": "600001", "name": "甲"},
                {"code": "600002", "name": "乙"},
                {"code": "600003", "name": "丙"},
            ]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (tmp_path / "data" / "ths_concept_members.json").write_text(
        json.dumps({"concepts": {"量子科技": _members(["600001", "600002", "600003"])}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "data" / "ths_theme_map.json").write_text(
        json.dumps({"map": {}, "alias": {}, "width_note": {"cover": {}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "data" / "theme_pool" / "pool.json").write_text(
        json.dumps({"themes": {"量子科技": _members(["600001", "600002"])}}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    payload = {"matrix": {"dates": ["2026-12-15", "2026-12-14"]}}
    result = post_market._theme_next_day(payload, "2026-12-15")
    assert result["themes"] == 1
    assert result["analysis_date"] == "2026-12-14"
    assert result["source_analysis"] == "20261214"
    row = result["rows"][0]
    assert row["theme"] == "量子科技"
    assert row["verdict"] == "amplified"
    assert row["next_limit_up"] == 3
    assert row["prev_limit_up"] == 1
    dumped = tmp_path / "data" / "theme_next_day" / "2026-12-15.json"
    assert dumped.exists()
    doc = json.loads(dumped.read_text(encoding="utf-8"))
    assert doc["date"] == "2026-12-15"
    assert doc["rows"][0]["verdict"] == "amplified"


def test_post_market_skips_when_today_zt_pool_missing(tmp_path, monkeypatch, post_market):
    (tmp_path / "data" / "analysis").mkdir(parents=True)
    (tmp_path / "data" / "theme_pool").mkdir(parents=True)
    (tmp_path / "data" / "analysis" / "20261214.jsonl").write_text(
        json.dumps({"id": "a", "gated": True, "themes": ["量子科技"]}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "ths_concept_members.json").write_text(
        json.dumps({"concepts": {"量子科技": _members(["600001"])}}, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_path / "data" / "ths_theme_map.json").write_text(
        json.dumps({"map": {}, "alias": {}, "width_note": {"cover": {}}}, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_path / "data" / "theme_pool" / "pool.json").write_text(
        json.dumps({"themes": {"量子科技": _members(["600001"])}}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    payload = {"matrix": {"dates": ["2026-12-15", "2026-12-14"]}}
    assert post_market._theme_next_day(payload, "2026-12-15") == {}
    assert not (tmp_path / "data" / "theme_next_day").exists()
