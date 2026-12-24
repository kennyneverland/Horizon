# -*- coding: utf-8 -*-
"""2026-12-24 验收问题修复：蓄势补位、signal 缺主语、缩量误写放量修复。"""
import scripts.post_market as pm


def _xushi_row(name, gain10=-2.0, gain60=10.0, fh=-10.0, sector="机器人"):
    return {"name": name, "gain10": gain10, "gain60": gain60, "from_high60": fh, "sector": sector, "themes": [sector]}


def test_xushi_refills_from_top5_after_drop():
    payload = {"filter": {"优选蓄势": {"rows": [
        _xushi_row("京北方", fh=-2.2), _xushi_row("旭升集团", fh=-1.1),
        _xushi_row("甲", sector="机器人"), _xushi_row("乙", sector="机器人"), _xushi_row("丙", sector="算力"),
    ]}}}
    read = {"focus": {"潜伏": [{"theme": "机器人", "signal": "", "stocks": [
        {"name": "京北方"}, {"name": "旭升集团"},
    ]}]}}
    pm._drop_st_and_chasing_focus(payload, read)
    stocks = [s["name"] for it in read["focus"]["潜伏"] for s in it["stocks"]]
    assert stocks == ["甲", "乙", "丙"]
    assert all(it["signal"] for it in read["focus"]["潜伏"])


def test_signal_subject_backfill():
    read = {"focus": {"主线": [{"theme": "机器人概念", "signal": "则确认强度；否则警惕分歧。", "stocks": [{"name": "恒锋工具"}]}]}}
    assert pm._ensure_focus_signal_subject(read) == 1
    assert read["focus"]["主线"][0]["signal"].startswith("恒锋工具")


def test_turnover_shrink_fixes_fangliang_xiufu(monkeypatch):
    monkeypatch.setattr(pm, "build_model_input", lambda payload: {"breadth": {"turnover_change": "-1127亿"}})
    read = {"summary": "今日为放量修复，不是退潮"}
    pm._check_turnover_wording({}, read)
    assert "放量修复" not in read["summary"] and "缩量修复" in read["summary"]
