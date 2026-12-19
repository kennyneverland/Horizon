# -*- coding: utf-8 -*-
"""12-18 晚报审计 P1/P2 修复（二）：外溢去重、非涨停不写晋级溢价、距高点 -0.0%（12-19）。"""
from __future__ import annotations

import scripts.lianban_extra as le
import scripts.post_market as pm


def test_high_position_near_high_is_new_high():
    assert le.high_position("-0.0%") == "创 60 日新高"
    assert le.high_position("-0.04%") == "创 60 日新高"
    assert le.high_position("+0.0%") == "创 60 日新高"
    assert le.high_position("-0.04%", long=False) == "创 60 日新高"
    assert le.high_position("-4.4%") == "距高点 -4.4%"
    assert le.high_position("-4.4%", long=False) == "-4.4%"
    assert le.high_position("+6.8%") == "高于前高 +6.8%"
    assert le.high_position("") == ""


def test_drop_promotion_for_non_limit_up():
    assert pm._drop_promotion("若晋级3板则看高，量能放大") == "量能放大"
    assert pm._drop_promotion("明日看溢价与承接") == "明日看承接与量能"
    assert pm._drop_promotion("量能放大") == "量能放大"


def test_normalize_board_tags_strips_promotion_words_for_non_zt(monkeypatch):
    monkeypatch.setattr(pm.zt_pool, "normalize_rows", lambda rows: [{"name": "乙", "boards": 2}])
    read = {
        "focus": {
            "活跃": [
                {
                    "theme": "X",
                    "signal": "甲若晋级则看多，明日看溢价与承接。",
                    "stocks": [{"name": "甲", "tag": "首板", "note": "若晋级3板则看高，量能放大"}],
                }
            ]
        }
    }
    pm._normalize_board_tags({"em_zt": [{}]}, read)
    st = read["focus"]["活跃"][0]["stocks"][0]
    assert st["tag"] == ""
    assert st["note"] == "量能放大"
    assert "晋级" not in read["focus"]["活跃"][0]["signal"]
    assert "溢价" not in read["focus"]["活跃"][0]["signal"]


def test_overflow_dedupes_stocks_already_in_main_pool(monkeypatch, capsys):
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"海能达": "000001"})
    payload = {
        "concepts": {
            "000001": {"concepts": [{"name": "机器人概念"}], "sector": "通信设备"},
        }
    }
    read = {
        "focus": {
            "主线": [{"theme": "机器人概念", "stocks": [{"name": "海能达", "role": "主攻"}]}],
            "活跃": [{"theme": "通信", "stocks": [{"name": "海能达", "role": "主攻"}]}],
        }
    }
    pm._mark_theme_overflow(payload, read)
    overflow_names = [st["name"] for x in read["focus"]["外溢"] for st in x.get("stocks") or []]
    assert "海能达" not in overflow_names
    main_names = [st["name"] for x in read["focus"]["主线"] for st in x.get("stocks") or []]
    assert main_names == ["海能达"]
    assert "已进主线票池的票从外溢表剔除" in capsys.readouterr().err
