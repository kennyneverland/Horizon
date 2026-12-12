"""P0-7：晚报写好的条件与票状态，必须进早报；判得了的当场判。

2026-12-10 审计：早报把晚报 11 只票全部照搬，9 条线的成立条件全丢，观察点
没有回答。这里守四件事：

1. ``signal`` 与每只票的 ``tag`` 从页面块一路传到渲染层；
2. 涨停票挪到组末时，tags 跟着走，不挂到别人头上；
3. 有早盘快照时，昨日涨停的票判「已封／断板」；
4. 没有快照、或票昨日没涨停时，这一行整个不印——没有可回执的对象，
   写「待盘中验证」等于让读者去猜在等什么（2026-12-12 用户指出）。
"""

from __future__ import annotations

import json

import src.processing.next_day as next_day


def _doc(signal: str = "", stocks=None) -> dict:
    return {
        "version": 1,
        "buckets": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "badge": "14 家涨停",
                    "signal": signal,
                    "stocks": stocks
                    if stocks is not None
                    else [{"name": "同星科技", "tag": "首板 · 液冷服务器", "role": "主攻"}],
                }
            ]
        },
        "leaders": [],
        "movers": [],
        "_source_date": "2026-12-09",
    }


def _write(tmp_path, opening=None, pool=None):
    if pool is not None:
        (tmp_path / "zt_pool").mkdir(exist_ok=True)
        (tmp_path / "zt_pool" / "2026-12-09.json").write_text(
            json.dumps({"rows": pool}, ensure_ascii=False), encoding="utf-8"
        )
    if opening is not None:
        (tmp_path / "opening").mkdir(exist_ok=True)
        (tmp_path / "opening" / "20261210.json").write_text(
            json.dumps(opening, ensure_ascii=False), encoding="utf-8"
        )


def test_buckets_carry_signal_and_tag():
    rows = next_day.buckets(_doc(signal="首板晋级率提升至20%以上"))["主线"]
    assert rows[0]["signal"] == "首板晋级率提升至20%以上"
    assert rows[0]["tags"] == ["首板 · 液冷服务器"]
    assert rows[0]["roles"] == ["主攻"]


def test_defer_limit_up_keeps_tags_aligned():
    """涨停票挪到组末，tags 必须跟着走。"""
    names, roles, tags = next_day._defer_limit_up(
        ["甲", "乙", "丙"], ["主攻", "主攻", "补涨"], ["t1", "t2", "t3"], {"甲": 1}
    )
    assert names == ["乙", "丙", "甲"]
    assert roles == ["主攻", "补涨", "主攻"]
    assert tags == ["t2", "t3", "t1"]


def test_defer_limit_up_pads_missing_tags():
    names, _, tags = next_day._defer_limit_up(["甲", "乙"], ["", ""], ["t1"], {})
    assert names == ["甲", "乙"]
    assert tags == ["t1", ""]


def test_render_prints_condition_and_state(tmp_path):
    result = next_day.cross(
        _doc(signal="首板晋级率提升至20%以上"),
        ["机器人概念"],
        data_dir=str(tmp_path),
        today="2026-12-10",
    )
    out = next_day.render_matrix(result)
    # 2026-12-11 用户拍定：判据单独一行，标签改「重点观察：」
    assert "  重点观察：首板晋级率提升至20%以上" in out
    assert "条件 " not in out
    # 票后只印晚报的概念标签；「首板」这类昨日涨停标签不进早报——
    # 早报讲今天，昨天的板数由早盘回执那一行负责，两处都说会互相打架。
    assert "同星科技（液冷服务器）" in out
    assert "（首板" not in out


def test_early_note_reports_sealed_and_broken(tmp_path):
    _write(
        tmp_path,
        opening={
            "today": {
                "max_board": 4,
                "top_boards": [{"name": "同星科技", "lbc": 2}],
            }
        },
        pool=[{"name": "同星科技", "boards": 1}, {"name": "迈赫股份", "boards": 3}],
    )
    doc = _doc(
        signal="首板晋级率提升至20%以上",
        stocks=[
            {"name": "同星科技", "tag": "首板 · 液冷服务器", "role": "主攻"},
            {"name": "迈赫股份", "tag": "未在涨停池 · 智能装备", "role": "补涨"},
        ],
    )
    result = next_day.cross(
        doc, ["机器人概念"], data_dir=str(tmp_path), today="2026-12-10"
    )
    out = next_day.render_matrix(result)
    assert "同星科技 已封 2 板（液冷服务器）" in out
    # 标签并进同一个括号（2026-12-11 用户拍定）：不再另起一处重复说这只票。
    # 「首板」这类与连板数重复的标签段会被剔掉，不会拼成「（昨首板·首板）」。
    assert "迈赫股份 断板（昨 3 板·未在涨停池·智能装备）" in out
    assert "迈赫股份（主线补涨）" not in out
    # 昨日涨停标签（「首板」「2板」）不进早报：会和回执的「断板」打架。
    assert "（首板" not in out and "· 首板" not in out


def test_missing_snapshot_is_not_a_broken_board(tmp_path):
    """快照没拿到时不能把所有票写成断板——那是把「没读到」当成「没封」。"""
    _write(tmp_path, pool=[{"name": "同星科技", "boards": 1}])
    result = next_day.cross(
        _doc(signal="首板晋级率提升至20%以上"),
        ["机器人概念"],
        data_dir=str(tmp_path),
        today="2026-12-10",
    )
    out = next_day.render_matrix(result)
    assert "早盘动向" not in out
    assert "待盘中验证" not in out
    assert "断板" not in out


def test_stock_not_limit_up_yesterday_is_not_judged(tmp_path):
    """昨日没涨停的票，今早封首板也不会进 top_boards，判不了就不判。"""
    _write(
        tmp_path,
        opening={"today": {"max_board": 4, "top_boards": []}},
        pool=[],
    )
    result = next_day.cross(
        _doc(signal="首板晋级率提升至20%以上"),
        ["机器人概念"],
        data_dir=str(tmp_path),
        today="2026-12-10",
    )
    out = next_day.render_matrix(result)
    # 昨日没有涨停票就没有可回执的对象，这一行不出现，不留一句空话
    assert "早盘动向" not in out
    assert "待盘中验证" not in out
    assert "断板" not in out
    assert "已封" not in out


def test_line_without_signal_gets_no_verdict(tmp_path):
    """晚报没写条件的线，不硬塞一句判定。"""
    _write(
        tmp_path,
        opening={"today": {"max_board": 4, "top_boards": []}},
        pool=[{"name": "同星科技", "boards": 1}],
    )
    result = next_day.cross(
        _doc(signal=""), ["机器人概念"], data_dir=str(tmp_path), today="2026-12-10"
    )
    out = next_day.render_matrix(result)
    assert "待盘中验证" not in out
    assert "条件 " not in out
