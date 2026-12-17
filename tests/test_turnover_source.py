# -*- coding: utf-8 -*-
"""大盘成交额同花顺主源、东财兜底的单元测试。"""

from __future__ import annotations

import json

import pytest

from src.processing import eastmoney, turnover
import scripts.lianban_extra as le
import scripts.post_market as pm


def _rows(n: int = 25, last: float = 13514.17, prev: float = 14017.40):
    out = []
    for i in range(n):
        day = f"2026-11-{i + 1:02d}"
        out.append({"date": day, "turnover_yi": 100.0})
    out[-2]["turnover_yi"] = prev
    out[-1]["turnover_yi"] = last
    return out


def test_apply_breadth_turnover_recomputes_all_turnover_fields():
    rows = _rows()
    breadth = {
        "today": {"up_ratio_pct": 51.0, "turnover_yi": 1.0},
        "pct_rank_60d": {"up_ratio": 50.0, "turnover": 1.0},
        "pct_rank_250d": {"turnover": 1.0, "turnover_ma20": 1.0, "window": 1},
        "recent5": [{"date": "11-25", "turnover_yi": 1.0, "up_ratio_pct": 51.0}],
    }
    resolved = {"source": "ths", "rows": rows, "errors": []}
    turnover.apply_breadth_turnover(breadth, resolved)

    today = breadth["today"]
    assert today["turnover_yi"] == 13514.17
    assert today["turnover_prev_yi"] == 14017.40
    assert today["turnover_change_yi"] == -503.23
    assert today["turnover_source"] == "ths"
    assert today["up_ratio_pct"] == 51.0  # 非成交额字段不动
    assert today["turnover_ma20_yi"] == round((sum(100.0 for _ in range(18)) + 14017.40 + 13514.17) / 20, 1)
    assert today["turnover_vs_ma20_x"] == round(13514.17 / today["turnover_ma20_yi"], 2)
    assert breadth["pct_rank_60d"]["turnover"] == 96.0
    assert breadth["pct_rank_250d"]["turnover"] == 96.0
    assert breadth["pct_rank_250d"]["window"] == 25
    assert breadth["pct_rank_250d"]["turnover_ma20"] is not None
    assert breadth["recent5"][0]["turnover_yi"] == 13514.17
    assert breadth["recent5"][0]["up_ratio_pct"] == 51.0
    assert breadth["turnover_source"] == "ths"
    assert "不含北交所" in breadth["turnover_scope"]


def test_apply_panel_turnover_formats_like_lianban():
    panel = [
        {"label": "涨停", "value": "50", "sub": "较前值 +10"},
        {"label": "两市成交", "value": "9.99万亿", "sub": "较前日 +1亿"},
    ]
    resolved = {"source": "ths", "rows": _rows(), "errors": []}
    turnover.apply_panel_turnover(panel, resolved)
    row = next(r for r in panel if r["label"] == "两市成交")
    assert row["value"] == "1.35万亿"
    assert row["sub"] == "较前日 -503亿"
    assert panel[0]["value"] == "50"  # 其他行不动


def test_apply_panel_turnover_under_wan_yi():
    rows = _rows(last=8500.0, prev=8000.0)
    panel = [{"label": "两市成交", "value": "", "sub": ""}]
    turnover.apply_panel_turnover(panel, {"source": "eastmoney", "rows": rows, "errors": []})
    assert panel[0]["value"] == "8500亿"
    assert panel[0]["sub"] == "较前日 +500亿"


def test_resolve_prefers_ths(monkeypatch):
    monkeypatch.setattr(turnover, "_fetch_ths_history", lambda count=260: _rows())
    monkeypatch.setattr(
        eastmoney,
        "market_turnover_history",
        lambda **kwargs: pytest.fail("同花顺成功时不应调用东财"),
    )
    res = turnover.resolve_turnover_history()
    assert res["source"] == "ths"
    assert len(res["rows"]) == 25


def test_resolve_falls_back_to_eastmoney(monkeypatch):
    def boom(count=260):
        raise RuntimeError("thsdk not installed")

    monkeypatch.setattr(turnover, "_fetch_ths_history", boom)
    monkeypatch.setattr(eastmoney, "market_turnover_history", lambda **kwargs: _rows())
    res = turnover.resolve_turnover_history()
    assert res["source"] == "eastmoney"
    assert any("thsdk not installed" in e for e in res["errors"])


def test_resolve_returns_empty_when_both_fail(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(turnover, "_fetch_ths_history", boom)
    monkeypatch.setattr(eastmoney, "market_turnover_history", boom)
    res = turnover.resolve_turnover_history()
    assert res["source"] is None
    assert res["rows"] == []
    assert len(res["errors"]) == 2


def test_resolve_rejects_stale_latest_day(monkeypatch):
    stale = _rows()
    stale[-1]["date"] = "2026-11-24"
    monkeypatch.setattr(turnover, "_fetch_ths_history", lambda count=260: stale)
    monkeypatch.setattr(eastmoney, "market_turnover_history", lambda **kwargs: stale)
    res = turnover.resolve_turnover_history(date="2026-11-25")
    assert res["source"] is None
    assert any("不是 2026-11-25" in e for e in res["errors"])


def test_eastmoney_market_turnover_history_sums_sh_sz(monkeypatch):
    def fake_get_json(url, timeout=20.0):
        if "secid=1.000001" in url:
            return {"data": {"klines": [
                "2026-12-16,662028250000",
                "2026-12-17,624270870000",
            ]}}
        return {"data": {"klines": [
            "2026-12-16,739711420000",
            "2026-12-17,727146490000",
        ]}}

    monkeypatch.setattr(eastmoney, "_get_json", fake_get_json)
    rows = eastmoney.market_turnover_history(count=2)
    assert rows == [
        {"date": "2026-12-16", "turnover_yi": 14017.4},
        {"date": "2026-12-17", "turnover_yi": 13514.17},
    ]


def test_save_market_history_persists_turnover_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    payload = {
        "extra": {
            "turnover": {
                "source": "eastmoney",
                "date": "2026-12-18",
                "errors": ["ths: thsdk not installed"],
            },
            "breadth": {"today": {"turnover_yi": 13514.17}},
        },
        "matrix": {"lines": [{"line": "测试线"}], "dates": []},
    }
    pm._save_market_history(payload, "2026-12-18")
    rec = json.loads((tmp_path / "2026-12-18.json").read_text(encoding="utf-8"))
    assert rec["turnover"]["source"] == "eastmoney"
    assert rec["turnover"]["errors"] == ["ths: thsdk not installed"]
    assert rec["breadth"]["today"]["turnover_yi"] == 13514.17


def test_lianban_rank_wrappers_share_implementation():
    assert le._pct_rank([1, 2, 3], 2) == 66.7
    assert le._rank_window([1, 2, 3], 3, limit=2) == {"pct": 100.0, "window": 2}
