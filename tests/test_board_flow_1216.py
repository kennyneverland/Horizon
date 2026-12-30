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
    # 2026-12-17 长图版式：网格项必须能收缩，否则内容把单列撑出卡片右边界。
    assert ".bfc{min-width:0}" in le.EXTRA_CSS
    assert ".bfr .t b{flex:none;" in le.EXTRA_CSS
    # 2026-12-17 审计 P1-5：领涨股与板块主力净额拆成两个字段，不再把板块净额贴在个股名后。
    assert (
        "<span class='l'><span class='n'>电子</span>"
        "<span class='bp up'>今日涨跌幅：+1.50%</span></span><b class='up'>+5.00亿</b></div>"
        "<div class='s'><span class='bl'>领涨股：甲 —（取数失败）</span></div>"
    ) in html
    assert html.count(">板块主力净额</span>") == 4
    assert "板块主力净额" not in html.split("<div class='bfg'>", 1)[0]
    # 2026-12-30 用户要求：四张表分别标注排序口径，流入/流出各自写明。
    assert html.count("按5日主力净流入排序") == 2
    assert html.count("按5日主力净流出排序") == 2
    assert (
        html.index("行业 · 净流入前5") < html.index("按5日主力净流入排序") < html.index("行业 · 净流出前5")
        < html.index("按5日主力净流出排序") < html.index("概念 · 净流入前5")
        < html.index("按5日主力净流入排序", html.index("概念 · 净流入前5"))
    )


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
    assert any("行业 · 5日净流入前5" in x for x in lines)  # 2026-12-22 审计 P2-3
    assert any(x == "**行业 · 5日净流入前5**（按5日主力净流入排序）" for x in lines)
    assert any(x == "**行业 · 5日净流出前5**（按5日主力净流出排序）" for x in lines)
    assert any(x == "**概念 · 5日净流入前5**（按5日主力净流入排序）" for x in lines)
    assert any(x == "**概念 · 5日净流出前5**（按5日主力净流出排序）" for x in lines)
    row = next(x for x in lines if x.startswith("- 电子"))
    # 2026-12-18 审计 P1-7：领涨股与板块当日净额分列两行。
    assert "今日涨跌幅：+1.50%" in row
    assert any("领涨股：甲（—（取数失败））" in x for x in lines)
    assert "  板块当日净额：+5.00亿" in lines


def test_attach_board_flow_falls_back_to_ths_not_eastmoney(monkeypatch):
    # 2026-12-27 B2：东财 board_flow 已移除，连板网失败后直接走同花顺凭证主力净额。
    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    monkeypatch.setattr(pm, "fetch_board_flow", lambda: (_ for _ in ()).throw(RuntimeError("lianban down")))
    monkeypatch.setattr(pm.eastmoney, "board_flow", lambda: (_ for _ in ()).throw(AssertionError("不该调东财")))
    monkeypatch.setattr(
        pm,
        "_ths_board_flow",
        lambda: {
            "source": "ths",
            "status": "closed",
            "industry": [{"name": "电子", "net": 1.0, "net_5d": None}],
            "concept": [],
            "missing_fields": ["net_3d", "net_5d", "net_10d"],
        },
    )
    payload = {"extra": {}, "errors": []}
    pm._attach_board_flow(payload, today)
    assert payload["extra"]["board_flow"]["source"] == "ths"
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

def test_board_flow_sort_label_falls_back_to_today_without_5d():
    """无近5日基数（如同花顺仅当日）时，表内标注写「当日」而不是谎称 5 日。"""
    bf = {
        "source": "ths",
        "status": "closed",
        "industry": [{"name": "电子", "net": 1.0, "net_5d": None, "pct": 1.0}],
        "concept": [],
    }
    html = le._board_flow_html({"extra": {"board_flow": bf}})
    assert "按当日主力净流入排序" in html
    assert "按当日主力净流出排序" in html
    assert "按5日主力" not in html
    lines = pm._board_flow_lines({"extra": {"board_flow": bf}})
    assert any(x == "**行业 · 当日净流入前5**（按当日主力净流入排序）" for x in lines)
    assert any(x == "**行业 · 当日净流出前5**（按当日主力净流出排序）" for x in lines)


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


def test_board_flow_filters_style_concepts_and_negative_net_label():
    """2026-12-17 审计 P1-14/P1-5：走势属性概念不上榜；负净额与 ST 领涨均保留，领涨股补涨幅。"""
    bf = {
        "source": "lianban",
        "status": "closed",
        "industry": [
            {
                "name": "机械设备", "pct": -0.04, "net": -5.27,
                "leader": "ST新元", "leader_code": "sz300472", "leader_pct": 19.92,
                "net_5d": -1.0,
            },
        ],
        "concept": [
            {"name": "昨日涨停", "pct": 1.0, "net": -3.03, "net_5d": -50.0},
            {"name": "昨日首板", "pct": 1.0, "net": -5.19, "net_5d": -60.0},
            {"name": "机器人概念", "pct": 0.7, "net": 24.65, "leader": "鸣志电器", "net_5d": 10.0},
            {"name": "高送转", "pct": 0.1, "net": 1.0, "net_5d": 1.0},
        ],
    }
    payload = {"extra": {"board_flow": bf}}
    html = le._board_flow_html(payload)
    assert "机器人概念" in html
    assert "昨日涨停" not in html.split("<div class='bfg'>", 1)[1]
    assert "昨日首板" not in html.split("<div class='bfg'>", 1)[1]
    assert "已剔除走势/资金属性板块 3 个" in html
    assert "<b class='down'>-5.27亿</b>" in html
    assert "领涨股：ST新元 +19.92%" in html
    assert "涨幅居前" not in html
    assert "ST 股，不展示" not in html
    model = pm._board_flow_model({"board_flow": bf})
    names = [r["name"] for r in model["concept"]["in"] + model["concept"]["out"]]
    assert "机器人概念" in names and "昨日涨停" not in names
    assert "昨日涨停" in model["excluded"]
    assert model["industry"]["out"][0]["leader"] == "ST新元"
    assert model["industry"]["out"][0]["leader_pct"] == 19.92
    lines = pm._board_flow_lines(payload)
    assert all("昨日涨停" not in x or "已剔除" in x for x in lines)
    assert any("领涨股：ST新元（+19.92%）" in x for x in lines)
