# -*- coding: utf-8 -*-
"""The wiring: production reads today's edges, not the stored ones."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.processing import mainline_resolve as mr
from src.processing.theme_weight import load_line_map

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _write(tmp_path, name, doc):
    path = tmp_path / name
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_effective_map_has_the_shape_the_rest_of_the_code_reads(tmp_path):
    snap = _write(tmp_path, "snap.json", {"dates": ["12-07"], "lines": {"算力": {"12-07": 2}}})
    pool = _write(tmp_path, "pool.json", {"themes": {"液冷服务器": {}}})
    prior = _write(tmp_path, "map.json", {"lines": {"算力": ["液冷服务器"]}})
    got = mr.load_effective_map(snap, prior, pool, str(tmp_path / "none.json"))
    assert got["lines"] == {"算力": ["液冷服务器"]}
    assert got["version"] == "resolved"


def test_effective_map_is_none_when_the_snapshot_is_missing(tmp_path):
    # 它必须是 None，不能是空表：空表看起来像「没有题材在任何线上」
    pool = _write(tmp_path, "pool.json", {"themes": {"a": {}}})
    assert mr.load_effective_map(str(tmp_path / "nope.json"), None, pool, None) is None


def test_effective_map_is_none_when_the_board_has_no_rows(tmp_path):
    snap = _write(tmp_path, "snap.json", {"dates": ["12-07"], "lines": {"未归类": {"12-07": 6}}})
    pool = _write(tmp_path, "pool.json", {"themes": {"a": {}}})
    assert mr.load_effective_map(snap, None, pool, None) is None


def test_effective_map_is_none_when_nothing_resolves(tmp_path):
    # prior_path 必须指向不存在的文件：传 None 会回落到真实的
    # data/mainline_map.json，那里「酿酒」行的成员会被当成 prior 边带进来，
    # 用例就变成在读仓库而不是在读构造样本。
    snap = _write(tmp_path, "snap.json", {"dates": ["12-07"], "lines": {"酿酒": {"12-07": 4}}})
    pool = _write(tmp_path, "pool.json", {"themes": {"不相干题材": {}}})
    assert mr.load_effective_map(snap, str(tmp_path / "none.json"), pool, None) is None


def test_an_explicit_path_still_reads_that_file():
    """The coverage scripts and tests pass a path and must get the stored map."""
    stored = os.path.join(ROOT, "data", "mainline_map.json")
    if not os.path.exists(stored):
        pytest.skip("no stored map")
    got = load_line_map(stored)
    with open(stored, encoding="utf-8") as handle:
        doc = json.load(handle)
    expected = {}
    for row, themes in (doc.get("lines") or {}).items():
        for theme in themes:
            expected.setdefault(str(theme).strip(), []).append(str(row))
    assert got == expected


def test_a_str_path_is_read_not_silently_empty():
    """_read used to take only a Path; a str came back as an empty map."""
    stored = os.path.join(ROOT, "data", "mainline_map.json")
    if not os.path.exists(stored):
        pytest.skip("no stored map")
    assert load_line_map(stored) != {}


def test_default_read_beats_what_the_stored_map_can_reach_today(tmp_path, monkeypatch):
    """Compare against the stored map's reachable part, not its whole size.

    The stored map has 22 rows and 170 themes, but 13 of those rows are not on
    today's board, so their themes can never get a weight. The honest baseline
    is the stored map restricted to today's rows - 60 themes on 12-07. The
    computed map must beat that; it does not have to beat 170, because it only
    covers rows the board is actually using.
    """
    monkeypatch.setattr(mr, "UNRESOLVED_PATH", str(tmp_path / "mainline_unresolved.json"))
    for name in ("mainline_snapshot.json", "mainline_map.json", "theme_pool/pool.json"):
        if not os.path.exists(os.path.join(ROOT, "data", name)):
            pytest.skip("missing " + name)
    with open(os.path.join(ROOT, "data", "mainline_snapshot.json"), encoding="utf-8") as handle:
        snapshot = json.load(handle)
    rows = set(mr.today_rows(snapshot))
    stored = load_line_map(os.path.join(ROOT, "data", "mainline_map.json"))
    reachable = {t for t, lines in stored.items() if rows & set(lines)}
    computed = load_line_map()
    # 两个量取自同一份当天数据，比的是相对覆盖，不钉具体行名：
    # 盘面行按热度重排、行名会消失，钉行名等于让盘面数据决定用例红绿。
    assert len(computed) > len(reachable)
    assert "白酒" not in stored


def test_alias_layer_lifts_the_rollup_the_pool_does_not_carry(tmp_path):
    """酿酒只能靠别名表上卷：池子里只有 白酒/非白酒 这类碎片，静态表也没有。

    固定在构造样本上。真实矩阵的行名随盘面消失（2026-12-10 的快照就没有
    「酿酒」行），拿它断言等于把用例的成败交给当天数据。
    """
    snap = _write(tmp_path, "snap.json", {"dates": ["12-07"], "lines": {"酿酒": {"12-07": 4}}})
    pool = _write(tmp_path, "pool.json", {"themes": {"白酒": {}, "非白酒": {}}})
    alias = _write(tmp_path, "alias.json", {"lines": {"酿酒": ["白酒", "非白酒"]}})
    got = mr.load_effective_map(snap, str(tmp_path / "none.json"), pool, alias)
    assert got["lines"] == {"酿酒": ["白酒", "非白酒"]}
    assert got["version"] == "resolved"
