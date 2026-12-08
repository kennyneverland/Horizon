# -*- coding: utf-8 -*-
"""A row nobody maps to must be visible, not silently worth nothing."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.processing import mainline_resolve as mr


def snap(rows):
    return {"dates": ["12-08"], "lines": {r: {"12-08": n} for r, n in rows.items()}}


def test_a_row_with_no_theme_is_reported():
    board = snap({"AI疫苗": 5})
    assert mr.resolve(board, {}, ["疫苗"], {}) == {}
    rows = mr.unresolved_rows(board, {}, ["疫苗"])
    assert [r["line"] for r in rows] == ["AI疫苗"]


def test_a_mapped_row_is_not_reported():
    board = snap({"算力": 3})
    prior = {"lines": {"算力": ["液冷服务器"]}}
    res = mr.resolve(board, prior, [], {})
    assert mr.unresolved_rows(board, res, []) == []


def test_candidates_are_hints_by_containment_only():
    # 生物疫苗不是 AI疫苗 的子串，不能算候选；只有真包含的才算
    board = snap({"AI疫苗": 5})
    rows = mr.unresolved_rows(board, {}, ["疫苗", "生物疫苗", "算力概念"])
    assert rows[0]["candidates"] == ["疫苗"]
    assert "生物疫苗" not in rows[0]["candidates"]
    assert "算力概念" not in rows[0]["candidates"]


def test_candidates_are_capped():
    board = snap({"AI疫苗测试": 5})
    pool = ["疫", "苗", "AI", "测", "试", "疫苗", "测试"]
    rows = mr.unresolved_rows(board, {}, pool)
    assert len(rows[0]["candidates"]) == 5


def test_buckets_are_not_reported():
    board = snap({"未归类": 6, "事件驱动": 2})
    assert mr.unresolved_rows(board, {}, ["疫苗"]) == []


def test_record_writes_the_snapshot_date_not_today(tmp_path):
    board = snap({"AI疫苗": 5})
    target = str(tmp_path / "unres.json")
    written = mr.record_unresolved(board, {}, ["疫苗"], target)
    assert written == target
    doc = json.loads(open(target, encoding="utf-8").read())
    assert doc["date"] == "12-08"
    assert doc["rows"][0]["line"] == "AI疫苗"


def test_record_writes_nothing_when_every_row_is_mapped(tmp_path):
    board = snap({"算力": 3})
    res = mr.resolve(board, {"lines": {"算力": ["液冷服务器"]}}, [], {})
    assert mr.record_unresolved(board, res, [], str(tmp_path / "unres.json")) is None
    assert not (tmp_path / "unres.json").exists()


def test_record_writes_nothing_without_a_date(tmp_path):
    assert mr.record_unresolved({}, {}, ["疫苗"], str(tmp_path / "u.json")) is None


def test_effective_map_records_only_when_asked(tmp_path):
    board_path = tmp_path / "snap.json"
    board_path.write_text(json.dumps(snap({"AI疫苗": 5, "算力": 3}), ensure_ascii=False), encoding="utf-8")
    pool_path = tmp_path / "pool.json"
    pool_path.write_text(json.dumps({"themes": {"疫苗": {}, "液冷服务器": {}}}, ensure_ascii=False), encoding="utf-8")
    prior_path = tmp_path / "map.json"
    prior_path.write_text(json.dumps({"lines": {"算力": ["液冷服务器"]}}, ensure_ascii=False), encoding="utf-8")
    out = str(tmp_path / "unres.json")

    # 不传 record_path：只算不写，测试不会改写真实日志
    mr.load_effective_map(str(board_path), str(prior_path), str(pool_path), str(tmp_path / "none.json"))
    assert not os.path.exists(out)

    mr.load_effective_map(str(board_path), str(prior_path), str(pool_path),
                          str(tmp_path / "none.json"), record_path=out)
    doc = json.loads(open(out, encoding="utf-8").read())
    assert doc["rows"][0]["line"] == "AI疫苗"
