# -*- coding: utf-8 -*-
"""外围情景 S1/S2：只验解析与降级，不联网。"""

from __future__ import annotations

from src.ai.summarizer import DailySummarizer
from src.processing import scenarios

RAW = {
    "gb_nvda": "英伟达,125.5700,-5.46,2026-12-11 12:09:04,-7.2500,132.4000",
    "gb_avgo": "博通,322.6600,1.99,2026-12-11 12:08:26,6.3000,318.0000",
    "gb_tsm": "台积电,324.2600,-4.73,2026-12-11 12:09:04,-16.1000,338.0000",
}


def test_ai_chain_returns_three_in_narrative_order(monkeypatch):
    monkeypatch.setattr(scenarios, "_get", lambda codes, timeout=12.0: RAW)
    out = scenarios.fetch_ai_chain()
    assert [x["key"] for x in out["items"]] == ["nvda", "avgo", "tsm"]
    assert [x["pct"] for x in out["items"]] == [-5.46, 1.99, -4.73]
    assert out["missing_names"] == []
    assert out["as_of"] == "2026-12-11"


def test_ai_chain_names_missing_stock(monkeypatch):
    rows = dict(RAW)
    rows.pop("gb_tsm")
    monkeypatch.setattr(scenarios, "_get", lambda codes, timeout=12.0: rows)
    out = scenarios.fetch_ai_chain()
    assert out["missing_names"] == ["台积电"]
    assert all(x["key"] != "tsm" for x in out["items"])


def test_ai_chain_whole_failure_is_empty(monkeypatch):
    def boom(codes, timeout=12.0):
        raise OSError("network down")

    monkeypatch.setattr(scenarios, "_get", boom)
    out = scenarios.fetch_ai_chain()
    assert out["items"] == []
    assert out["missing_names"] == ["英伟达", "博通", "台积电"]


# --- 渲染 ---------------------------------------------------------------


def test_ai_chain_line_carries_values_and_map():
    chain = {
        "as_of": "2026-12-11",
        "items": [
            {"key": "nvda", "name": "英伟达", "pct": -5.46},
            {"key": "avgo", "name": "博通", "pct": 1.99},
        ],
        "missing_names": [],
    }
    line = DailySummarizer._ai_chain_line(chain)
    assert "英伟达 -5.46%" in line
    assert "博通 +1.99%" in line
    assert "美东 12-10 收盘" in line
    assert "算力、光模块、服务器" in line
    # 非财报季不写指引类判断。
    assert "超预期" not in line


def test_ai_chain_line_names_missing():
    chain = {"as_of": "", "items": [{"key": "nvda", "name": "英伟达", "pct": -5.46}],
             "missing_names": ["台积电"]}
    assert "未取到 台积电" in DailySummarizer._ai_chain_line(chain)


def test_ai_chain_line_empty_without_items():
    assert DailySummarizer._ai_chain_line(None) == ""
    assert DailySummarizer._ai_chain_line({}) == ""
    assert DailySummarizer._ai_chain_line({"items": [], "missing_names": ["英伟达"]}) == ""


# --- 韩股两只 -----------------------------------------------------------


def test_kr_semis_reads_last_two_closes(monkeypatch):
    """用日线最后两根，不用 meta.chartPreviousClose——那是 range 起点前的前收。"""
    monkeypatch.setattr(scenarios, "_yahoo_last_two", lambda symbol, timeout=10.0: (-5.3, 177000.0))
    out = scenarios.fetch_kr_semis()
    assert [x["key"] for x in out["items"]] == ["samsung", "hynix"]
    assert out["items"][0]["pct"] == -5.3
    assert out["missing_names"] == []


def test_kr_semis_names_missing_stock(monkeypatch):
    def fake(symbol, timeout=10.0):
        if symbol == "000660.KS":
            raise OSError("network down")
        return (-5.3, 177000.0)

    monkeypatch.setattr(scenarios, "_yahoo_last_two", fake)
    out = scenarios.fetch_kr_semis()
    assert out["missing_names"] == ["SK海力士"]
    assert len(out["items"]) == 1


def test_kr_semis_whole_failure_is_empty(monkeypatch):
    def boom(symbol, timeout=10.0):
        raise OSError("network down")

    monkeypatch.setattr(scenarios, "_yahoo_last_two", boom)
    out = scenarios.fetch_kr_semis()
    assert out["items"] == []
    assert out["missing_names"] == ["三星电子", "SK海力士"]


def test_s2_line_carries_kr_semis_with_intraday_note():
    """早报 09:02 起跑时首尔才 10:02，标「首尔盘中」才不会与开盘价混淆。"""
    asia = {"rows": [{"name": "韩国KOSPI", "pct": -3.95}], "closed": []}
    kr = {"items": [{"key": "samsung", "name": "三星电子", "pct": -5.3},
                    {"key": "hynix", "name": "SK海力士", "pct": -7.49}],
          "missing_names": []}
    line = DailySummarizer._s2_line(asia, kr)
    assert "三星电子 -5.30%" in line
    assert "SK海力士 -7.49%" in line
    assert "首尔盘中" in line
    assert "存储、面板" in line


def test_s2_line_falls_back_to_map_only_without_kr():
    asia = {"rows": [{"name": "台湾加权", "pct": -2.88}], "closed": []}
    assert DailySummarizer._s2_line(asia, None) == "映射：存储、面板、半导体材料跟韩台开盘走"


def test_s2_line_says_missing_kr():
    asia = {"rows": [{"name": "韩国KOSPI", "pct": -3.95}], "closed": []}
    kr = {"items": [], "missing_names": ["三星电子", "SK海力士"]}
    line = DailySummarizer._s2_line(asia, kr)
    assert "未取到 三星电子、SK海力士" in line


def test_s2_line_needs_korea_or_taiwan():
    asia = {"rows": [{"name": "日经225", "pct": -0.8}, {"name": "韩国KOSPI", "pct": -1.4}],
            "closed": []}
    assert "存储、面板" in DailySummarizer._s2_line(asia)
    # 只有日经时这句不印：日经不是韩台半导体链。
    only_jp = {"rows": [{"name": "日经225", "pct": -0.8}], "closed": []}
    assert DailySummarizer._s2_line(only_jp) == ""
    assert DailySummarizer._s2_line(None) == ""


def test_s2_line_does_not_repeat_numbers():
    """数字在亚太那一行已经报过，S2 只补映射。"""
    asia = {"rows": [{"name": "台湾加权", "pct": -1.73}], "closed": []}
    line = DailySummarizer._s2_line(asia)
    assert "%" not in line
