# -*- coding: utf-8 -*-
"""资金流向近期趋势：连板网全量表、东财/同花顺兜底、页面与模型输入。"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import scripts.lianban_extra as le
import scripts.post_market as pm


def _wb():
    return {
        "d": "2026-12-16",
        "t": "15:05",
        "rngn": [3, 5, 10],
        "sec": {
            "ind": [
                ["pt1", "电子", 1.5, 5.0, 100.0, "甲", "sz1", 1.0, 2, 0.8],
                ["pt3", "通信", -0.5, -2.0, 50.0, "丙", "sz3", 1.0, None, None],
            ],
            "cpt": [
                ["pt2", "CPO", 2.0, 3.0, 80.0, "乙", "sz2", 1.0, None, None],
            ],
            "base_t": "14:30",
        },
    }


def _rng():
    return {
        "3": {"pt1": 10.0, "pt2": -1.0},
        "5": {"pt1": 20.0, "pt3": 4.0},
        "10": {"pt1": 30.0},
    }


def test_fetch_board_flow_parses_full_rows_and_ranges(monkeypatch):
    monkeypatch.setattr(
        le,
        "_live_json",
        lambda url, timeout=20.0: _wb() if url.endswith("wb.json") else _rng(),
    )
    bf = le.fetch_board_flow()
    assert bf["source"] == "lianban"
    assert bf["date"] == "2026-12-16"
    assert bf["status"] == "closed"
    assert len(bf["industry"]) == 2 and len(bf["concept"]) == 1
    row = bf["industry"][0]
    assert row["net"] == 5.0
    assert row["net_3d"] == 15.0
    assert row["net_5d"] == 25.0
    assert row["net_10d"] == 35.0
    assert row["limit_up"] == 2 and row["tail_delta"] == 0.8
    # 2026-12-16 行为变更依据：wbrng 缺该板块基数不是 0，按 null（原按页面 rngv 补 0，
    # 实测 151 行中 62 行缺至少一档、28 行出现 net==3日==5日==10日）；今日值 net 仍保留。
    assert bf["concept"][0]["net"] == 3.0
    assert bf["concept"][0]["net_3d"] == 2.0  # pt2 在 rng[3] 有基数 -1.0 → 3 + (-1)
    assert bf["concept"][0]["net_5d"] is None
    assert bf["concept"][0]["net_10d"] is None
    assert bf["industry"][1]["net_3d"] is None and bf["industry"][1]["net_5d"] == 2.0
    assert bf["industry"][1]["net_10d"] is None
    assert "tail_delta" not in bf["missing_fields"]
    assert "limit_up" not in bf["missing_fields"]


def test_fetch_board_flow_marks_missing_range_and_tail(monkeypatch):
    wb = _wb()
    wb["t"] = "13:05"
    wb["sec"]["ind"][0][8] = None
    wb["sec"]["ind"][0][9] = None
    wb["sec"]["ind"][1][8] = None
    wb["sec"]["ind"][1][9] = None
    monkeypatch.setattr(
        le,
        "_live_json",
        lambda url, timeout=20.0: wb if url.endswith("wb.json") else (_ for _ in ()).throw(ValueError("rng down")),
    )
    bf = le.fetch_board_flow()
    assert bf["status"] == "intraday"
    assert bf["industry"][0]["net_3d"] is None
    assert {"net_3d", "net_5d", "net_10d", "tail_delta", "limit_up"} <= set(bf["missing_fields"])


def test_board_flow_html_has_both_titles_and_rows(monkeypatch):
    monkeypatch.setattr(
        le,
        "_live_json",
        lambda url, timeout=20.0: _wb() if url.endswith("wb.json") else _rng(),
    )
    bf = le.fetch_board_flow()
    payload = {
        "extra": {
            "flows": {"板块流入": [{"name": "电子", "amount": "+1.00亿", "pct": "+1.00%"}]},
            "board_flow": bf,
        }
    }
    html = le._flows_html(payload)
    assert "主力资金今日动向" in html
    assert "资金流向近期趋势" in html
    assert "近5日主力净额排序" in html
    assert "电子" in html and "CPO" in html
    # 2026-12-16 用户要求：行业两榜合在「行业板块」下，概念两榜合在「概念题材」下。
    assert html.count("<div class='bfh'>行业板块</div>") == 1
    assert html.count("<div class='bfh'>概念题材</div>") == 1
    # 行业段与概念段上下分开；段内净流入/净流出左右并排。
    assert (
        html.index("行业板块")
        < html.index("行业 · 净流入前5")
        < html.index("行业 · 净流出前5")
        < html.index("概念题材")
        < html.index("概念 · 净流入前5")
        < html.index("概念 · 净流出前5")
    )
    assert html.count("<div class='bfs'>") == 2
    assert html.count("<div class='bfl'>") == 2
    assert "@media (max-width:720px){.bfl{grid-template-columns:1fr}}" in le.EXTRA_CSS
    # 涨跌幅与领涨紧跟板块名，净额列上方标注「今日主力净额」。
    assert (
        "<span class='l'><span class='n'>电子</span>"
        "<span class='bp up'>今日涨跌幅：+1.50%</span>"
        "<span class='bl'>领涨：甲</span></span><b class='up'>+5.00亿</b>"
    ) in html
    assert html.count(">今日主力净额</span>") == 4
    assert "今日主力净额" not in html.split("<div class='bfg'>", 1)[0]


def test_board_flow_model_and_lines(monkeypatch):
    monkeypatch.setattr(
        le,
        "_live_json",
        lambda url, timeout=20.0: _wb() if url.endswith("wb.json") else _rng(),
    )
    bf = le.fetch_board_flow()
    model = pm._board_flow_model({"board_flow": bf})
    assert model["source"] == "lianban"
    assert len(model["industry"]["in"]) == 2
    assert model["industry"]["in"][0]["name"] == "电子"
    assert model["industry"]["in"][0]["net_5d"] == 25.0
    lines = pm._board_flow_lines({"extra": {"board_flow": bf}})
    assert "**行业板块**" in lines and "**概念题材**" in lines
    assert any("行业 · 净流入前5" in x for x in lines)
    row = next(x for x in lines if x.startswith("- 电子"))
    assert "今日涨跌幅：+1.50% 领涨：甲 今日主力净额：+5.00亿" in row


def test_attach_board_flow_falls_back_to_eastmoney(monkeypatch):
    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    monkeypatch.setattr(pm, "fetch_board_flow", lambda: (_ for _ in ()).throw(RuntimeError("lianban down")))
    monkeypatch.setattr(
        pm.eastmoney,
        "board_flow",
        lambda: {
            "source": "eastmoney",
            "fallback_level": 1,
            "industry": [{"name": "电子", "net": 1.0, "net_5d": 2.0}],
            "concept": [],
            "missing_fields": ["tail_delta", "limit_up", "turnover"],
        },
    )
    payload = {"extra": {}, "errors": []}
    pm._attach_board_flow(payload, today)
    assert payload["extra"]["board_flow"]["source"] == "eastmoney"
    assert payload["extra"]["board_flow"]["status"] in {"closed", "intraday"}
    assert any("lianban board_flow" in x for x in payload["errors"])


def test_save_market_history_keeps_board_flow_even_without_matrix(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    bf = {"source": "lianban", "industry": [{"name": "电子"}], "concept": []}
    payload = {"extra": {"board_flow": bf}, "matrix": {"lines": [], "dates": []}}
    pm._save_market_history(payload, "2026-12-16")
    rec = json.loads((tmp_path / "2026-12-16.json").read_text(encoding="utf-8"))
    assert rec["board_flow"]["source"] == "lianban"
    assert rec["board_flow"]["industry"][0]["name"] == "电子"

def test_missing_5d_rows_are_not_ranked():
    bf = {
        "source": "lianban",
        "status": "closed",
        "industry": [
            {"name": f"行业{i}", "net": float(i), "net_5d": float(i), "pct": 1.0}
            for i in range(1, 7)
        ],
        "concept": [
            {"name": f"概念{i}", "net": float(i), "net_5d": float(i), "pct": 1.0}
            for i in range(1, 10)
        ]
        + [{"name": "缺基数概念", "net": 999.0, "net_5d": None, "pct": 3.0}],
    }
    html = le._board_flow_html({"extra": {"board_flow": bf}})
    assert "缺近5日基数的板块未参与排序" in html
    assert "缺基数概念" not in html
    model = pm._board_flow_model({"board_flow": bf})
    assert "缺基数概念" not in [r["name"] for r in model["concept"]["in"]]
    assert "缺基数概念" not in [r["name"] for r in model["concept"]["out"]]
    assert len(model["concept"]["in"]) == 8
    lines = pm._board_flow_lines({"extra": {"board_flow": bf}})
    assert all("缺基数概念" not in x for x in lines)
