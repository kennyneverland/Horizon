# -*- coding: utf-8 -*-
"""scripts/check_theme_map_keys.py 的巡检判据测试。"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "check_theme_map_keys", ROOT / "scripts" / "check_theme_map_keys.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mod = _load()


def _write(tmp_path, doc, pool_names):
    mp = tmp_path / "map.json"
    mp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    pp = tmp_path / "pool.json"
    pp.write_text(json.dumps({"themes": {n: {} for n in pool_names}},
                             ensure_ascii=False), encoding="utf-8")
    return mp, pp


def test_key_in_pool_passes(tmp_path):
    mp, pp = _write(tmp_path, {"map": {"量子科技": "量子科技"}}, ["量子科技"])
    rows, _names, _alias = mod.audit(mp, pp)
    assert rows == []


def test_offline_without_suspended_is_flagged(tmp_path):
    mp, pp = _write(tmp_path, {"map": {"国产芯片": "芯片概念"}}, ["量子科技"])
    rows, _n, _a = mod.audit(mp, pp)
    assert [r["theme"] for r in rows] == ["国产芯片"]
    assert rows[0]["ok"] is False


def test_offline_with_suspended_passes(tmp_path):
    doc = {
        "map": {"国产芯片": "芯片概念"},
        "width_note": {"cover": {"国产芯片": {"tier": "suspended"}}},
    }
    mp, pp = _write(tmp_path, doc, ["量子科技"])
    rows, _n, _a = mod.audit(mp, pp)
    assert rows[0]["ok"] is True
    assert rows[0]["via"] is None


def test_alias_name_difference_passes(tmp_path):
    doc = {"map": {"机场": "机场"}, "alias": {"机场": "航空机场"}}
    mp, pp = _write(tmp_path, doc, ["航空机场"])
    rows, _n, _a = mod.audit(mp, pp)
    assert rows[0]["ok"] is True
    assert rows[0]["via"] == "alias"
    assert rows[0]["target"] == "航空机场"


def test_alias_target_missing_is_issue(tmp_path):
    doc = {"map": {}, "alias": {"机场": "航空机场"}}
    mp, pp = _write(tmp_path, doc, ["量子科技"])
    _rows, names, alias = mod.audit(mp, pp)
    issues = mod.alias_issues(names, alias)
    assert len(issues) == 1
    assert "航空机场" in issues[0]


def test_main_exit_code_follows_judgement(tmp_path, monkeypatch):
    doc = {"map": {"国产芯片": "芯片概念"}}
    mp, pp = _write(tmp_path, doc, ["量子科技"])
    monkeypatch.setattr(mod, "MAP_PATH", mp)
    monkeypatch.setattr(mod, "POOL_PATH", pp)
    assert mod.main(["--quiet"]) == 1

    doc["width_note"] = {"cover": {"国产芯片": {"tier": "suspended"}}}
    mp, pp = _write(tmp_path, doc, ["量子科技"])
    monkeypatch.setattr(mod, "MAP_PATH", mp)
    monkeypatch.setattr(mod, "POOL_PATH", pp)
    assert mod.main(["--quiet"]) == 0
