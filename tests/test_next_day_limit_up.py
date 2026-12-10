"""关注题材里的前一日涨停票：留下、排组末、标出来。

2026-12-10 的评估报告判了一条 P0：11 只关注票里 6 只前一日已涨停，报告里没有
任何标注，全部排在组首或组中，读者会当成今天的新推荐去追高。规则本来就写在早报
自己的选股闸门里（``enricher._order_by_gain``），但这一块读的是晚报页面，一条都
没落。用例把涨停池写进临时目录，不碰网络。
"""

from __future__ import annotations

import json

import src.processing.next_day as next_day


def _doc(stocks, roles=None, day="2026-12-09"):
    rows = []
    for index, name in enumerate(stocks):
        role = roles[index] if roles and index < len(roles) else ""
        rows.append({"name": name, "role": role})
    return {
        "_source_date": day,
        "buckets": {"主线": [{"theme": "芯片", "badge": "", "stocks": rows}]},
    }


def _pool(tmp_path, day, rows):
    target = tmp_path / "zt_pool"
    target.mkdir(parents=True, exist_ok=True)
    (target / f"{day}.json").write_text(
        json.dumps({"date": day, "rows": rows}, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def test_marks_read_boards_by_name(tmp_path):
    data_dir = _pool(tmp_path, "2026-12-09", [{"name": "奥普光电", "boards": 2}])
    assert next_day.limit_up_marks("2026-12-09", data_dir) == {"奥普光电": 2}


def test_missing_pool_file_marks_nothing(tmp_path):
    assert next_day.limit_up_marks("2026-12-09", tmp_path) == {}
    assert next_day.limit_up_marks("", tmp_path) == {}


def test_limit_up_stocks_move_to_the_end_of_their_group(tmp_path):
    data_dir = _pool(
        tmp_path,
        "2026-12-09",
        [{"name": "奥普光电", "boards": 1}, {"name": "电科网安", "boards": 4}],
    )
    result = next_day.cross(
        _doc(["奥普光电", "迈赫股份", "电科网安"]), [], data_dir=data_dir
    )
    row = result["rows"][0]
    assert row["stocks"] == ["迈赫股份", "奥普光电", "电科网安"]
    assert row["limit_up"] == [0, 1, 4]


def test_roles_follow_their_stock_when_the_group_is_reordered(tmp_path):
    data_dir = _pool(tmp_path, "2026-12-09", [{"name": "奥普光电", "boards": 1}])
    result = next_day.cross(
        _doc(["奥普光电", "迈赫股份"], roles=["", "补涨"]), [], data_dir=data_dir
    )
    row = result["rows"][0]
    assert row["stocks"] == ["迈赫股份", "奥普光电"]
    assert row["roles"] == ["补涨", ""]


def test_matrix_prints_the_mark_and_keeps_it_last(tmp_path):
    data_dir = _pool(
        tmp_path,
        "2026-12-09",
        [{"name": "奥普光电", "boards": 1}, {"name": "电科网安", "boards": 4}],
    )
    result = next_day.cross(
        _doc(["奥普光电", "迈赫股份", "电科网安"]), [], data_dir=data_dir
    )
    block = next_day.render_matrix(result)
    assert "迈赫股份、奥普光电（昨涨停）、电科网安（昨涨停 4 板）" in block
