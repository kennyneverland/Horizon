# -*- coding: utf-8 -*-
"""mine_theme_terms：data_as_of 与新旧表增减日志（12-19 第三批 ⑦）。"""
import json

from scripts import mine_theme_terms as mtt


CACHE = {
    "000001": "光模块、液冷",
    "000002": "光模块、液冷",
    "000003": "光模块、铜连接",
    "000004": "光模块",
}
POOL = {
    "甲题材": {"members": [{"code": c} for c in CACHE]},
}
MANUAL = {"乙题材": ["别名词"]}


def _setup(tmp_path, monkeypatch, old=None):
    (tmp_path / "log").mkdir()
    (tmp_path / "data" / "theme_pool").mkdir(parents=True)
    (tmp_path / "log/member_profiles_audit.json").write_text(json.dumps(CACHE, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data/theme_pool/pool.json").write_text(json.dumps({"themes": POOL}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data/theme_keywords_manual.json").write_text(json.dumps({"themes": MANUAL}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "data/theme_keywords.json"
    if old is not None:
        out.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(mtt, "ROOT", tmp_path)
    monkeypatch.setattr(mtt, "CACHE", tmp_path / "log/member_profiles_audit.json")
    monkeypatch.setattr(mtt, "POOL", tmp_path / "data/theme_pool/pool.json")
    monkeypatch.setattr(mtt, "OUT", out)
    return out


def test_no_old_file_counts_zero_and_writes_data_as_of(tmp_path, monkeypatch, capsys):
    out = _setup(tmp_path, monkeypatch)
    mtt.main(as_of="2026-12-19")
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["version"] == 3
    assert doc["data_as_of"] == "2026-12-19"
    assert len(doc["groups"]) == 2
    log = capsys.readouterr().out
    assert "新增 2 组 / 删除 0 组 / 新增 3 词 / 删除 0 词" in log


def test_diff_against_old_groups(tmp_path, monkeypatch, capsys):
    old = {
        "version": 3,
        "groups": [
            {"w": 1.0, "themes": ["甲题材"], "terms": ["光模块", "旧词"]},
            {"w": 1.0, "themes": ["旧题材"], "terms": ["旧题材词"]},
        ],
    }
    out = _setup(tmp_path, monkeypatch, old=old)
    mtt.main(as_of="2026-12-19")
    log = capsys.readouterr().out
    # 新增：乙题材 1 组；删除：旧题材 1 组；词：液冷 + 别名词 共 2，旧词 + 旧题材词 共 2
    assert "新增 1 组 / 删除 1 组 / 新增 2 词 / 删除 2 词" in log
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["data_as_of"] == "2026-12-19"
    terms = {g["themes"][0]: g["terms"] for g in doc["groups"]}
    assert set(terms["甲题材"]) == {"光模块", "液冷"}


def test_default_as_of_is_beijing_date():
    assert len(mtt.beijing_today()) == 10 and mtt.beijing_today()[4] == "-"


def test_diff_groups_ignores_duplicate_theme_names():
    old = [{"themes": ["A"], "terms": ["x", "y"]}]
    new = [{"themes": ["A"], "terms": ["y", "z"]}]
    assert mtt.diff_groups(old, new) == (0, 0, 1, 1)
