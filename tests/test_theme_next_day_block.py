# -*- coding: utf-8 -*-
"""隔日回验接晚报固定块的守卫测试。

锁三件事：
1. 渲染块只做排版：放大／未放大／无法判断三组都点名，不写「另有」，不出现读者看不懂的词；
2. 缺数据整块不印；
3. post_market._theme_next_day 能从昨日 analysis + 今日 zt_pool 生成并落盘。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

import scripts.post_market as _post_market  # noqa: F401 - 先把 scripts/ 加进 sys.path
from scripts.post_market_page import _theme_next_day_html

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


def test_render_block_names_all_three_groups():
    payload = {
        "theme_next_day": {
            "analysis_date": "2026-12-14",
            "rows": [
                {"theme": "新能源", "verdict": "amplified", "next_limit_up": 8, "prev_limit_up": 4},
                {"theme": "电子", "verdict": "flat", "next_limit_up": 3, "prev_limit_up": 4},
                {"theme": "量子科技", "verdict": "flat", "next_limit_up": 0, "prev_limit_up": 4},
                {"theme": "虚拟人", "verdict": "absent", "next_limit_up": 0, "prev_limit_up": 0},
            ],
        }
    }
    html = _theme_next_day_html(payload)
    assert "<h2>昨日早报未选题材回顾</h2>" in html
    assert "12-14 早报" in html
    assert "未选入的 4 个题材" in html
    assert "走强 1 个" in html
    assert "新能源（今天 8 家涨停，昨天 4 家）" in html
    assert "没有继续走强 2 个" in html
    assert "电子（今天 3 家涨停，昨天 4 家）" in html
    assert "量子科技（今天 0 家涨停，昨天 4 家）" in html
    assert "暂无法判断 1 个" in html
    assert "虚拟人" in html
    assert "另有" not in html
    for word in ("台账", "分母", "三类", "样本", "口径", "验证", "放大", "漏报", "校准", "阈值", "早报名单"):
        assert word not in html, word


def test_render_block_missing_data_is_omitted():
    assert _theme_next_day_html({}) == ""
    assert _theme_next_day_html({"theme_next_day": {}}) == ""
    assert _theme_next_day_html({"theme_next_day": {"rows": []}}) == ""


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
