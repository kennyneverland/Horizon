# -*- coding: utf-8 -*-
"""监管异动展示块：完整名单 + 近 10 日重复标注。

2026-12-11 验收偏差 4：展示块原先 ``limit=8``，当天名单 19 只只印了 8 只；其中
东方海洋、会稽山、*ST启环、*ST东珠 已出现在 12-08／12-09／12-10 的名单里，读者
分不清「今天新触发」与「连着几天挂着」。用户当日定口径：**展示块用完整名单**
（不截断、不按历史去重），重复出现的票标日期。

选股侧的 10 日硬剔除在 ``focus_history``（``is_risky``／``drop_reason``）与
``_drop_regulatory_focus``，是另一条链路，不因这里的改动而放宽。
"""

from __future__ import annotations

import json

import scripts.post_market as pm


def _write(hist_dir, day, names):
    hist_dir.mkdir(parents=True, exist_ok=True)
    doc = {
        "date": day,
        "regulatory": [
            {"name": n, "code": "000000", "boards": 3} for n in names
        ],
    }
    (hist_dir / f"{day}.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8"
    )


def _payload(day, names):
    return {
        "date": day,
        "regulatory": {
            "snapshot": day,
            "items": [
                {"name": n, "kind": "异常波动", "boards": 3} for n in names
            ],
        },
    }


def test_all_items_are_listed(tmp_path, monkeypatch):
    """19 只就要 19 行，不能像原先那样停在 8 只。"""
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    names = [f"票{i:02d}" for i in range(19)]
    lines = pm._regulatory_lines(_payload("2026-12-11", names))
    assert len(lines) == 20, lines
    assert "共 19 只" in lines[0]
    assert "均为今日新触发" in lines[0]
    for i, name in enumerate(names):
        assert f"**{name}**" in lines[i + 1]


def test_repeat_is_marked_not_dropped(tmp_path, monkeypatch):
    """近 10 日出现过的票照样出，只在行尾标最近一次的日期。"""
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    _write(tmp_path, "2026-12-09", ["会稽山"])
    _write(tmp_path, "2026-12-10", ["会稽山", "东方海洋"])
    lines = pm._regulatory_lines(
        _payload("2026-12-11", ["东方海洋", "会稽山", "新票"])
    )
    body = "\n".join(lines)
    assert "共 3 只" in lines[0]
    assert "2 只近 10 日已出现过" in lines[0]
    # 同一天出现多次取最近一次：会稽山 12-09 与 12-10 都有，标 12-10。
    assert "- **东方海洋** 异常波动 · 今年 3 板 · 12-10 已在名单" in body
    assert "- **会稽山** 异常波动 · 今年 3 板 · 12-10 已在名单" in body
    assert "- **新票** 异常波动 · 今年 3 板\n" in body + "\n"


def test_today_file_is_not_history(tmp_path, monkeypatch):
    """当日文件已经落盘，不能把今天自己算成「近 10 日出现过」。"""
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    _write(tmp_path, "2026-12-11", ["甲"])
    lines = pm._regulatory_lines(_payload("2026-12-11", ["甲"]))
    assert "均为今日新触发" in lines[0]
    assert "已在名单" not in "\n".join(lines)


def test_only_last_ten_days_count(tmp_path, monkeypatch):
    """窗口是 10 个交易日：11 天前那次不算重复。"""
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    days = [f"2026-11-{d:02d}" for d in range(20, 32)]  # 12 份
    _write(tmp_path, days[0], ["太早"])
    for d in days[1:]:
        _write(tmp_path, d, ["近期"])
    lines = pm._regulatory_lines(_payload("2026-12-11", ["太早", "近期"]))
    body = "\n".join(lines)
    assert "1 只近 10 日已出现过" in lines[0]
    assert "- **近期** 异常波动 · 今年 3 板 · " in body
    assert "- **太早** 异常波动 · 今年 3 板\n" in body + "\n"


def test_history_dir_missing_does_not_raise(tmp_path, monkeypatch):
    """历史目录不存在时全部按新触发，不挡整块。"""
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path / "nope")
    lines = pm._regulatory_lines(_payload("2026-12-11", ["甲", "乙"]))
    assert "共 2 只" in lines[0]
    assert "均为今日新触发" in lines[0]


def test_empty_regulatory_gives_no_block(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    assert pm._regulatory_lines({"date": "2026-12-11", "regulatory": {}}) == []
