# -*- coding: utf-8 -*-
"""第四批第 12 项：美股映射随池更新工具。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "_sync_us_movers_map", ROOT / "scripts" / "sync_us_movers_map.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write(path: Path, doc) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _pool():
    return {
        "themes": {
            "消费电子": {"retired": False},
            "正常题材": {"retired": False},
            "已下架题材": {"retired": True},
            "集成电路制造": {"retired": False},
        }
    }


def test_report_marks_rename_candidate_and_retired():
    mod = _load()
    mapping = {
        "map": {
            "aapl": ["旧消费电子", "已下架题材", "无候选旧名"],
            "msft": ["正常题材"],
        }
    }
    report = mod.build_report(
        mapping,
        _pool(),
        {"contains": [{"short": "旧消费电子", "long": "消费电子"}]},
        {},
    )
    assert report["stale_count"] == 3
    rows = {x["theme"]: x for x in report["stale"]}
    rename = rows["旧消费电子"]
    assert rename["status"] == "rename_candidate"
    assert rename["red"] is False
    assert rename["candidates"][0]["name"] == "消费电子"
    assert "名称包含" in rename["candidates"][0]["reason"]
    assert rows["已下架题材"]["status"] == "retired"
    assert rows["已下架题材"]["red"] is True
    assert rows["无候选旧名"]["status"] == "retired"
    assert rows["无候选旧名"]["red"] is True
    assert rows["无候选旧名"]["candidates"] == []


def test_concept_overlap_candidate():
    mod = _load()
    mapping = {"map": {"aapl": ["半导体"]}}
    report = mod.build_report(
        mapping,
        _pool(),
        {},
        {
            "by_theme": {
                "集成电路制造": [
                    {"concept": "半导体", "share": 0.62, "hit": 12},
                    {"concept": "半导体", "share": 0.2, "hit": 2},
                ]
            }
        },
    )
    row = report["stale"][0]
    assert row["status"] == "rename_candidate"
    assert row["candidates"][0]["name"] == "集成电路制造"
    assert "62%" in row["candidates"][0]["reason"]


def test_apply_decisions_renames_drops_and_dedupes():
    mod = _load()
    mapping = {
        "_note": "keep",
        "updated": "2026-12-08",
        "map": {
            "aapl": ["旧消费电子", "已下架题材"],
            "msft": ["旧消费电子", "正常题材"],
            "tsla": ["已下架题材"],
        },
    }
    report = mod.build_report(
        mapping,
        _pool(),
        {"contains": [{"short": "旧消费电子", "long": "消费电子"}]},
        {},
    )
    active, _ = mod._pool_sets(_pool())
    new_mapping, applied, remaining = mod.apply_decisions(
        mapping,
        report,
        {
            "旧消费电子": {"action": "rename", "to": "消费电子"},
            "已下架题材": {"action": "drop"},
        },
        active,
        "2026-12-20",
    )
    assert new_mapping["map"] == {
        "aapl": ["消费电子"],
        "msft": ["消费电子", "正常题材"],
    }
    assert new_mapping["updated"] == "2026-12-20"
    assert new_mapping["_note"] == "keep"
    assert remaining == 0
    assert len(applied) == 2
    # 原对象不被就地改写
    assert mapping["map"]["aapl"] == ["旧消费电子", "已下架题材"]


def test_apply_rejects_unknown_or_inactive_target():
    mod = _load()
    mapping = {"map": {"aapl": ["旧消费电子"]}}
    report = mod.build_report(
        mapping,
        _pool(),
        {"contains": [{"short": "旧消费电子", "long": "消费电子"}]},
        {},
    )
    active, _ = mod._pool_sets(_pool())
    with pytest.raises(ValueError):
        mod.apply_decisions(mapping, report, {"正常题材": {"action": "drop"}}, active, "2026-12-20")
    with pytest.raises(ValueError):
        mod.apply_decisions(
            mapping,
            report,
            {"旧消费电子": {"action": "rename", "to": "不存在"}},
            active,
            "2026-12-20",
        )


def test_cli_dry_run_and_apply(tmp_path, capsys):
    mod = _load()
    map_path = tmp_path / "us_movers_map.json"
    pool_path = tmp_path / "pool.json"
    name_cw_path = tmp_path / "name_crosswalk.json"
    theme_cw_path = tmp_path / "theme_crosswalk.json"
    mapping = {"updated": "2026-12-08", "map": {"aapl": ["旧消费电子"]}}
    _write(map_path, mapping)
    _write(pool_path, _pool())
    _write(name_cw_path, {"contains": [{"short": "旧消费电子", "long": "消费电子"}]})
    _write(theme_cw_path, {})
    args = [
        "--map", str(map_path),
        "--pool", str(pool_path),
        "--name-crosswalk", str(name_cw_path),
        "--theme-crosswalk", str(theme_cw_path),
    ]
    assert mod.main(args + ["--strict"]) == 1
    assert "疑似改名" in capsys.readouterr().out
    # 只读报告不改映射表
    assert json.loads(map_path.read_text(encoding="utf-8")) == mapping

    decisions = tmp_path / "decisions.json"
    _write(decisions, {"旧消费电子": {"action": "rename", "to": "消费电子"}})
    assert mod.main(args + ["--apply", str(decisions), "--date", "2026-12-20"]) == 0
    saved = json.loads(map_path.read_text(encoding="utf-8"))
    assert saved["map"] == {"aapl": ["消费电子"]}
    assert saved["updated"] == "2026-12-20"
