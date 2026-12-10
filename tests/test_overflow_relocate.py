"""题材外溢的票改挂自己的板块，同时保留原挂题材。

2026-12-10 晚报把贝因美放在「酿酒」、桂林旅游放在「虚拟人」下面，只打一个
「概念外溢」标记救不回来——读者看到的仍是「酿酒 → 贝因美」。现在的行为是：
票挪到它自己的 sector，票后写「外溢自 酿酒」，原题材若因此空了就整条移除。
"""

from __future__ import annotations

import scripts.post_market as pm


def test_overflow_moves_to_own_sector(monkeypatch):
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
                            "role": "",
                            "tag": "首板 · 乳业",
                            "sector": "食品加工",
                        }
                    ],
                }
            ]
        }
    }
    pm._mark_theme_overflow(payload, read)
    rows = read["focus"]["活跃"]
    assert [x["theme"] for x in rows] == ["食品加工"]
    st = rows[0]["stocks"][0]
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
                        {"name": "桂林旅游", "role": "", "tag": "首板", "sector": "景区"}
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
    assert "景区" in themes
