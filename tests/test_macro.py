"""外部因子取数：只验解析、顺序与降级，不联网。"""

from __future__ import annotations

from src.ai.summarizer import DailySummarizer
from src.processing import macro

RAW = {
    "gb_sox": "费交所半导体股指数,8794.9454,-4.69,2026-12-11 09:17:00,-433.1987,9089.8694",
    "hf_GC": "3673.335,,3674.200,3674.600,3712.600,3663.100,11:31:20,3745.800,3704.900,0,1,1,2026-12-11,纽约黄金,0",
    "hf_CAD": "11976.000,,11982.500,11986.000,12081.000,11913.000,11:31:18,12115.500,12067.000,0,2,1,2026-12-11,伦铜,5315",
    "hf_CL": "80.192,,80.190,80.210,81.390,80.050,11:31:20,81.910,81.370,0,9,12,2026-12-11,纽约原油,0",
    "DINIW": "11:31:21,105.6474,105.6474,105.6770,1677,105.6844,105.7132,105.5455,105.6474,美元指数,2026-12-11",
    "fx_susdcnh": "11:31:08,6.682100,6.684100,6.682400,55,6.683100,6.684200,6.678700,6.682100,离岸人民币（香港）,0.010000,-0.000300,0.000823,,6.9957",
}


def test_fetch_returns_all_six_in_narrative_order(monkeypatch):
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: RAW)
    out = macro.fetch_macro()
    assert out["missing"] == []
    assert [x["key"] for x in out["items"]] == list(macro.ORDER)
    by_key = {x["key"]: x for x in out["items"]}
    # 费半直接取源站涨跌幅；期货按最新/昨结算算；美元指数按现价/昨收算。
    assert by_key["sox"]["pct"] == -4.69
    assert by_key["gold"]["pct"] == -1.93
    assert by_key["oil"]["pct"] == -2.10
    assert by_key["dxy"]["pct"] == -0.03
    assert by_key["usdcnh"]["pct"] == 0.0
    assert out["as_of"] == "2026-12-11"


def test_missing_factor_is_named_not_zeroed(monkeypatch):
    rows = dict(RAW)
    rows.pop("hf_CL")
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: rows)
    out = macro.fetch_macro()
    assert "oil" in out["missing"]
    assert all(x["key"] != "oil" for x in out["items"])


def test_factor_without_prev_close_counts_as_missing(monkeypatch):
    rows = dict(RAW)
    rows["hf_GC"] = "3673.335,,3674.200,3674.600,3712.600,3663.100,11:31:20,0,3704.900,0,1,1,2026-12-11,纽约黄金,0"
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: rows)
    out = macro.fetch_macro()
    assert "gold" in out["missing"]


def test_whole_request_failure_keeps_every_key_missing(monkeypatch):
    def boom(codes, timeout=12.0):
        raise OSError("network down")

    monkeypatch.setattr(macro, "_get", boom)
    out = macro.fetch_macro()
    assert out["items"] == []
    assert out["missing"] == list(macro.ORDER)


def test_usdcnh_uses_change_amount_not_percent():
    """离岸人民币给的是涨跌额（绝对值），不是百分比，不能直接当 pct 用。"""
    fields = RAW["fx_susdcnh"].split(",")
    parsed = macro._cnh(fields)
    assert parsed["value"] == 6.6821
    assert abs(parsed["pct"]) < 0.01


# --- 早报渲染：因子行 + 传导句 -------------------------------------------


def _payload(**over):
    base = {
        "as_of": "2026-12-11",
        "items": [
            {"key": "sox", "name": "费城半导体", "pct": -4.69},
            {"key": "gold", "name": "纽约黄金", "pct": -2.08},
            {"key": "dxy", "name": "美元指数", "pct": -0.04},
        ],
        "missing": [],
        "missing_names": [],
    }
    base.update(over)
    return base


def test_macro_lines_report_values_with_stamp():
    head, maps = DailySummarizer._macro_lines(_payload())
    assert "费城半导体 -4.69%" in head
    assert "2026-12-11" in head
    # 美元 -0.04% 没到 1%，不进传导句
    assert "美元" not in maps


def test_macro_lines_map_only_significant_moves():
    """只有 |涨跌| ≥ 1% 的因子才给传导，最多两条，按幅度取。"""
    _head, maps = DailySummarizer._macro_lines(_payload())
    assert "半导体、存储、设备承压" in maps
    assert "黄金股承压" in maps
    assert maps.count("；") == 1


def test_macro_lines_say_missing_instead_of_zero():
    head, _maps = DailySummarizer._macro_lines(
        _payload(items=[], missing=["oil"], missing_names=["纽约原油"])
    )
    assert head == ""
    head2, _maps2 = DailySummarizer._macro_lines(
        _payload(missing=["oil"], missing_names=["纽约原油"])
    )
    assert "未取到 纽约原油" in head2


def test_macro_lines_empty_without_data():
    assert DailySummarizer._macro_lines(None) == ("", "")
    assert DailySummarizer._macro_lines({}) == ("", "")
