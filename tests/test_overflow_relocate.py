"""题材外溢的票不再留在原题材的「主攻」位，统一移到独立的外溢分区。

2026-12-10 晚报把贝因美放在「酿酒」、桂林旅游放在「虚拟人」下面，只打一个
「概念外溢」标记救不回来——读者看到的仍是「酿酒 → 贝因美」。
2026-12-15 起：外溢票移出主线/活跃/潜伏，role 置空，按自身 sector 归到
``focus["外溢"]``，票后写「外溢自 酿酒」；原题材若因此空了就整条移除。
"""

from __future__ import annotations

import scripts.post_market as pm


def test_overflow_moves_to_own_sector(monkeypatch, tmp_path):
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"贝因美": "002570"})
    payload = {"concepts": {"002570": {"concepts": [{"name": "乳业"}]}}}
    read = {
        "focus": {
            "活跃": [
                {
                    "theme": "酿酒",
                    "signal": "是否有新首板接力",
                    "stocks": [
                        {
                            "name": "贝因美",
                            "role": "主攻",
                            "tag": "首板 · 乳业",
                            "sector": "食品加工",
                        }
                    ],
                }
            ]
        }
    }
    monkeypatch.setattr(pm, "_OVERFLOW_LOG_PATH", tmp_path / "ov.jsonl")
    pm._mark_theme_overflow(payload, read)
    assert read["focus"]["活跃"] == []
    rows = read["focus"]["外溢"]
    assert [x["theme"] for x in rows] == ["乳业"]
    st = rows[0]["stocks"][0]
    assert st["role"] == ""
    assert st["overflow_from"] == "酿酒"
    assert st["theme_flag"] == "概念外溢（不作推荐依据）"


def test_matching_theme_is_left_alone(monkeypatch):
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"同星科技": "301252"})
    payload = {"concepts": {"301252": {"concepts": [{"name": "液冷服务器"}]}}}
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "液冷服务器",
                    "signal": "",
                    "stocks": [{"name": "同星科技", "role": "主攻", "tag": "首板"}],
                }
            ]
        }
    }
    pm._mark_theme_overflow(payload, read)
    rows = read["focus"]["主线"]
    assert len(rows) == 1
    assert rows[0]["stocks"][0].get("overflow_from") is None
    assert rows[0]["stocks"][0]["role"] == "主攻"


def test_emptied_theme_is_dropped(monkeypatch):
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"桂林旅游": "000978"})
    payload = {"concepts": {"000978": {"concepts": [{"name": "景区"}]}}}
    read = {
        "focus": {
            "活跃": [
                {
                    "theme": "虚拟人",
                    "signal": "",
                    "stocks": [
                        {"name": "桂林旅游", "role": "主攻", "tag": "首板", "sector": "景区"}
                    ],
                },
                {
                    "theme": "酿酒",
                    "signal": "",
                    "stocks": [{"name": "贝因美", "role": "", "tag": "首板"}],
                },
            ]
        }
    }
    pm._mark_theme_overflow(payload, read)
    themes = [x["theme"] for x in read["focus"]["活跃"]]
    assert "虚拟人" not in themes
    assert themes == ["酿酒"]
    overflow = read["focus"]["外溢"]
    assert [x["theme"] for x in overflow] == ["景区"]
    assert overflow[0]["stocks"][0]["name"] == "桂林旅游"
