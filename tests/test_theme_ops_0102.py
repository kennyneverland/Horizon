# -*- coding: utf-8 -*-
import json
from pathlib import Path

from src.processing import member_profile as mp
from src.processing.board_main_force import attach_main_force_nd, trading_window
from src.processing.laggard_broken import classify_theme, replay


def test_parse_ths_operate_fields():
    payload = {
        "status_code": 0,
        "data": [
            {
                "analysis_type": "product",
                "time_operate_index_item_list": [
                    {
                        "time": "2026-06-30",
                        "product_index_item_list": [
                            {"product_name": "光通信收发模块", "index_analysis_list": [{"index_id": "income", "account": "0.98988341"}]},
                            {"product_name": "其他业务", "index_analysis_list": [{"index_id": "income", "account": "0.01011659"}]},
                        ],
                    },
                    {
                        "time": "2025-12-31",
                        "product_index_item_list": [
                            {"product_name": "旧期", "index_analysis_list": [{"index_id": "income", "account": "1.0"}]}
                        ],
                    },
                ],
            }
        ],
    }
    assert mp.parse_ths_operate(payload) == "光通信收发模块99.0%"
    assert mp.parse_ths_operate({"status_code": 1, "data": []}) == ""


def test_member_profile_ths_operate_first_then_fallback(monkeypatch):
    prof = mp.MemberProfiles(cache=mp.ProfileCache(directory="unused"))
    monkeypatch.setattr(prof, "_fetch_ths_operate", lambda code: "光模块98.9%")
    monkeypatch.setattr(prof, "_fetch_f10", lambda code: (_ for _ in ()).throw(AssertionError("不该走东财")))
    assert prof._fetch("300308") == ("光模块98.9%", "ths_operate")
    monkeypatch.setattr(prof, "_fetch_ths_operate", lambda code: "")
    monkeypatch.setattr(prof, "_fetch_f10", lambda code: "东财主营")
    assert prof._fetch("300308") == ("东财主营", "f10")


def test_board_main_force_strict_window_and_missing_day(tmp_path):
    hist = tmp_path / "market_history"
    hist.mkdir()
    cal = ["2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29", "2026-12-30"]
    for d, val in [("2026-12-28", 1.0), ("2026-12-29", 2.0)]:
        (hist / f"{d}.json").write_text(json.dumps({"strength_all": [{"name": "机器人", "main_force_net": val}]}), encoding="utf-8")
    rows = [{"name": "机器人", "main_force_net": 3.0}]
    attach_main_force_nd("2026-12-30", rows, history_dir=hist, calendar=cal)
    assert rows[0]["main_force_net_3d"] == 6.0
    assert rows[0]["main_force_net_5d"] is None
    assert rows[0]["main_force_net_10d"] is None
    # 缺一天：3 日留空，不补 0
    rows2 = [{"name": "机器人", "main_force_net": None}]
    attach_main_force_nd("2026-12-30", rows2, history_dir=hist, calendar=cal)
    assert rows2[0]["main_force_net_3d"] is None
    # 窗口不能早于 12-28
    assert trading_window("2026-12-28", 3, cal) == []
    assert trading_window("2026-12-30", 3, cal) == ["2026-12-28", "2026-12-29", "2026-12-30"]


def _bars(close_last, prev, n=21):
    rows = []
    for i in range(n):
        c = 10.0 if i < n - 2 else prev
        rows.append([f"2026-11-{i+1:02d}", c, c, c, c, 100])
    rows[-1][4] = close_last
    return rows


def test_laggard_broken_three_states():
    pool = {
        "themes": {
            "破位": {"members": [{"code": "000001", "rank": 1}, {"code": "000002", "rank": 6}, {"code": "000003", "rank": 7}]},
            "未破位": {"members": [{"code": "000004", "rank": 6}, {"code": "000005", "rank": 7}]},
            "不足": {"members": [{"code": "000006", "rank": 6}]},
        }
    }
    bars = {
        "000001": _bars(5, 10), "000002": _bars(9.0, 10.0), "000003": _bars(9.2, 10.0),
        "000004": _bars(10.5, 10.0), "000005": _bars(10.5, 10.0),
        "000006": _bars(5, 10),
    }
    assert classify_theme("破位", pool["themes"]["破位"], bars)["state"] == "True"
    assert classify_theme("未破位", pool["themes"]["未破位"], bars)["state"] == "False"
    assert classify_theme("不足", pool["themes"]["不足"], bars)["state"] == "数据不足"
    out = replay(pool, bars, date="2026-12-31")
    assert out["themes_total"] == 3 and out["state_counts"]["数据不足"] == 1


def test_board_main_force_refreshes_stale_calendar(tmp_path, monkeypatch):
    from src.processing import ths_finance

    hist = tmp_path / "market_history"
    hist.mkdir()
    (tmp_path / "ths_trading_days.json").write_text(
        json.dumps({"updated": "2026-12-31T00:00:00+08:00", "days": ["20261230", "20261231"]}),
        encoding="utf-8",
    )
    for d, val in [("2026-12-30", 1.0), ("2026-12-31", 2.0)]:
        (hist / f"{d}.json").write_text(
            json.dumps({"strength_all": [{"name": "机器人", "main_force_net": val}]}), encoding="utf-8"
        )
    monkeypatch.setattr(ths_finance, "trading_days", lambda start, end: ["20261230", "20261231", "20270104"])
    rows = [{"name": "机器人", "main_force_net": 3.0}]
    attach_main_force_nd("2027-01-04", rows, root=str(tmp_path), history_dir=hist)
    assert rows[0]["main_force_net_3d"] == 6.0
    assert rows[0]["main_force_net_5d"] is None
    doc = json.loads((tmp_path / "ths_trading_days.json").read_text(encoding="utf-8"))
    assert "20270104" in doc["days"]
