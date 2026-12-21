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


TEN_YEAR = {
    "key": "us10y",
    "name": "美债10年",
    "value": 4.891,
    "pct": -0.77,
    "bp": -3.8,
    "unit": "%",
    "time": "23:04",
    "date": "2026-12-10",
    "source": "cnbc",
}


def _stub_10y(monkeypatch, value=TEN_YEAR):
    """10Y 不在新浪那条链路上，``_get`` 的 mock 管不到它，得单独钉住。

    不钉住时用例会真去敲 CNBC——本机能通，CI 也可能通，于是
    ``test_whole_request_failure`` 里「新浪全挂」的前提被悄悄绕过。
    """
    monkeypatch.setattr(macro, "_fetch_us10y", lambda timeout=10.0: value)


def test_fetch_returns_all_six_in_narrative_order(monkeypatch):
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: RAW)
    _stub_10y(monkeypatch)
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
    assert by_key["us10y"]["bp"] == -3.8
    # 10Y 排在费半之后、大宗之前：利率是估值锚，比商品更靠前。
    assert [x["key"] for x in out["items"]][:2] == ["sox", "us10y"]
    # 10Y 的日期是美东 12-10，不能让它把行尾日期拉到与其余六项不同的体系上。
    assert out["as_of"] == "2026-12-11"


def test_as_of_ignores_us10y_eastern_date(monkeypatch):
    rows = dict(RAW)
    rows.pop("hf_GC")
    rows.pop("hf_CAD")
    rows.pop("hf_CL")
    rows.pop("DINIW")
    rows.pop("fx_susdcnh")
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: rows)
    _stub_10y(monkeypatch)
    out = macro.fetch_macro()
    # 只剩费半（北京 12-11）与 10Y（美东 12-10）时，as_of 仍是北京日期。
    assert out["as_of"] == "2026-12-11"


def test_us10y_missing_is_named(monkeypatch):
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: RAW)
    _stub_10y(monkeypatch, None)
    out = macro.fetch_macro()
    assert "us10y" in out["missing"]
    assert "美债10年" in out["missing_names"]
    assert all(x["key"] != "us10y" for x in out["items"])


def test_missing_factor_is_named_not_zeroed(monkeypatch):
    rows = dict(RAW)
    rows.pop("hf_CL")
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: rows)
    _stub_10y(monkeypatch)
    out = macro.fetch_macro()
    assert "oil" in out["missing"]
    assert all(x["key"] != "oil" for x in out["items"])


def test_factor_without_prev_close_counts_as_missing(monkeypatch):
    rows = dict(RAW)
    rows["hf_GC"] = "3673.335,,3674.200,3674.600,3712.600,3663.100,11:31:20,0,3704.900,0,1,1,2026-12-11,纽约黄金,0"
    monkeypatch.setattr(macro, "_get", lambda codes, timeout=12.0: rows)
    _stub_10y(monkeypatch)
    out = macro.fetch_macro()
    assert "gold" in out["missing"]


def test_whole_request_failure_keeps_every_key_missing(monkeypatch):
    def boom(codes, timeout=12.0):
        raise OSError("network down")

    monkeypatch.setattr(macro, "_get", boom)
    _stub_10y(monkeypatch, None)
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
    assert "美东 12-10 收盘" in head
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


def test_overnight_block_reads_factors_from_overnight_payload(monkeypatch):
    """因子与 AI 链挂在 ``fetch_overnight()`` 的返回上，不在早盘页 brief 里。

    2026-12-11 接 S1 时才发现这处取错来源：上一轮只手动调过 ``_macro_lines``，
    整条链路其实一直印不出因子行——早盘页那份 brief 的结构是
    indices/mapping/news/calendar，从来没有 macro 字段。这条用例钉住来源。
    """
    import asyncio

    from src.ai.summarizer import LABELS, DailySummarizer

    async def _premarket(*args, **kwargs):
        # 与真实结构一致：没有 macro / ai_chain。
        return {
            "snapshot": "2026-12-11",
            "indices": [],
            "mapping": [],
            "news": [],
            "events": "",
            "calendar": [],
        }

    async def _asia(*args, **kwargs):
        return None

    async def _overnight(*args, **kwargs):
        return {
            "indices": [{"name": "纳斯达克", "pct": -1.2}],
            "close_date": "2026-12-10",
            "stamp": "",
            "holiday": {},
            "macro": {
                "as_of": "2026-12-11",
                "items": [{"key": "sox", "name": "费城半导体", "pct": -4.69}],
                "missing": [],
                "missing_names": [],
            },
            "ai_chain": {
                "as_of": "2026-12-11",
                "items": [{"key": "nvda", "name": "英伟达", "pct": -5.46}],
                "missing_names": [],
            },
        }

    async def _no_movers(*args, **kwargs):
        return []

    monkeypatch.setattr("src.ai.summarizer.fetch_premarket", _premarket)
    monkeypatch.setattr("src.ai.summarizer.fetch_asia_open", _asia)
    monkeypatch.setattr("src.ai.summarizer.fetch_overnight", _overnight)
    monkeypatch.setattr("src.ai.summarizer.fetch_us_movers", _no_movers)
    # F5 接进来后这里会真去抓 investing（urllib 主路 + 无头浏览器兜底），
    # 用例必须挡住，否则红绿取决于本机/CI 能不能连上。
    monkeypatch.setattr("src.ai.summarizer.fedwatch.fetch_fedwatch", lambda *a, **k: None)

    summarizer = DailySummarizer()
    out = asyncio.run(summarizer._overnight_block(LABELS["zh"], None, "2026-12-11"))
    assert "外部因子" in out
    assert "费城半导体 -4.69%" in out
    assert "AI 链" in out
    assert "英伟达 -5.46%" in out
    # 回填个股句要复用同一份 payload，不能回头再读 brief。
    assert summarizer._macro_payload["items"][0]["key"] == "sox"


def test_zero_move_carries_no_sign():
    """四舍五入到零的因子不挂正负号：2026-12-11 真实跑出过「美元指数 +0.00%」。"""
    payload = _payload(
        items=[{"key": "dxy", "name": "美元指数", "pct": -0.004}],
    )
    head, _maps = DailySummarizer._macro_lines(payload)
    assert "美元指数 0.00%" in head
    assert "+0.00%" not in head
    assert "-0.00%" not in head


def test_zero_bp_carries_no_sign():
    payload = _payload(
        items=[{"key": "us10y", "name": "美债10年", "value": 4.929, "pct": 0.0, "bp": -0.02}],
    )
    head, _maps = DailySummarizer._macro_lines(payload)
    assert "美债10年 4.929% 0.0bp" in head
    assert "-0.0bp" not in head


def test_macro_lines_empty_without_data():
    assert DailySummarizer._macro_lines(None) == ("", "")
    assert DailySummarizer._macro_lines({}) == ("", "")


def test_us10y_renders_level_and_bp_not_percent():
    """收益率要写「4.891% -3.8bp」，写「-0.77%」读者读不出量级。"""
    payload = _payload(
        items=[
            {"key": "sox", "name": "费城半导体", "pct": -4.69},
            {"key": "us10y", "name": "美债10年", "value": 4.891, "pct": -0.77, "bp": -3.8},
        ]
    )
    head, maps = DailySummarizer._macro_lines(payload)
    assert "美债10年 4.891% -3.8bp" in head
    assert "-0.77%" not in head
    # 3.8bp 没到 10bp 的显著线，不进传导。
    assert "长端利率" not in maps


def test_us10y_enters_map_at_ten_bp():
    payload = _payload(
        items=[
            {"key": "us10y", "name": "美债10年", "value": 5.02, "pct": 0.3, "bp": 12.0},
        ]
    )
    _head, maps = DailySummarizer._macro_lines(payload)
    assert "长端利率上行" in maps


def test_us10y_down_uses_downward_wording():
    payload = _payload(
        items=[
            {"key": "us10y", "name": "美债10年", "value": 4.8, "pct": -1.5, "bp": -15.0},
        ]
    )
    _head, maps = DailySummarizer._macro_lines(payload)
    assert "长端利率下行" in maps


def test_map_takes_three_moves_in_magnitude_order():
    """用户 2026-12-11 拍定：传导放到三条，今天金 -2.05% 不该被油挤掉。"""
    payload = _payload(
        items=[
            {"key": "sox", "name": "费城半导体", "pct": -4.69},
            {"key": "oil", "name": "纽约原油", "pct": -2.26},
            {"key": "gold", "name": "纽约黄金", "pct": -2.05},
            {"key": "copper", "name": "伦铜", "pct": -1.31},
            {"key": "dxy", "name": "美元指数", "pct": -0.02},
        ]
    )
    _head, maps = DailySummarizer._macro_lines(payload)
    assert maps.count("；") == 2
    assert "半导体、存储、设备承压" in maps
    assert "油气承压" in maps
    assert "黄金股承压" in maps
    # 铜 -1.31% 也过了 1%，但只取三条，它排第四。
    assert "铜矿" not in maps


def test_us10y_competes_on_bp_scale():
    """-15bp 的权重是 1.5，比 -1.31% 的 1.31 大，应挤进前三条。"""
    payload = _payload(
        items=[
            {"key": "sox", "name": "费城半导体", "pct": -4.69},
            {"key": "oil", "name": "纽约原油", "pct": -2.26},
            {"key": "us10y", "name": "美债10年", "value": 4.8, "pct": -1.5, "bp": -15.0},
            {"key": "copper", "name": "伦铜", "pct": -1.31},
        ]
    )
    _head, maps = DailySummarizer._macro_lines(payload)
    assert "长端利率下行" in maps
    assert "铜矿" not in maps


# --- 第三句：个股 -------------------------------------------------------

ROWS = [
    {"theme": "半导体", "stocks": ["中芯国际", "华虹公司", "北方华创"], "limit_up": [0, 2, 1]},
    {"theme": "存储芯片", "stocks": ["兆易创新"], "limit_up": [1]},
    {"theme": "黄金", "stocks": ["山东黄金"], "limit_up": [0]},
    {"theme": "油气开采", "stocks": ["中海油服"], "limit_up": [1]},
]


def test_stock_line_names_sealed_stocks_with_boards():
    payload = _payload(
        items=[
            {"key": "sox", "name": "费城半导体", "pct": -4.69},
            {"key": "oil", "name": "纽约原油", "pct": -2.26},
        ]
    )
    line = DailySummarizer._macro_stock_line(payload, ROWS)
    assert line.startswith("个股：")
    assert "华虹公司 2连板" in line
    # 同一题材取连板最高的两只，北方华创首板在后。
    assert line.index("华虹公司") < line.index("北方华创")
    assert "中芯国际" not in line  # 昨日没封板，不进这句
    assert "油气开采（中海油服 首板）" in line
    assert "昨日收盘" in line


def test_stock_line_skips_theme_without_any_seal():
    payload = _payload(items=[{"key": "gold", "name": "纽约黄金", "pct": -2.05}])
    assert DailySummarizer._macro_stock_line(payload, ROWS) == ""


def test_stock_line_empty_without_rows_or_macro():
    payload = _payload()
    assert DailySummarizer._macro_stock_line(payload, None) == ""
    assert DailySummarizer._macro_stock_line(payload, []) == ""
    assert DailySummarizer._macro_stock_line(None, ROWS) == ""


def test_stock_line_matches_theme_by_substring():
    rows = [{"theme": "光刻机与半导体设备", "stocks": ["上海新阳"], "limit_up": [3]}]
    payload = _payload(items=[{"key": "sox", "name": "费城半导体", "pct": -4.69}])
    line = DailySummarizer._macro_stock_line(payload, rows)
    assert "上海新阳 3连板" in line


def test_stock_line_caps_at_two_themes():
    rows = [
        {"theme": "半导体", "stocks": ["甲"], "limit_up": [1]},
        {"theme": "存储芯片", "stocks": ["乙"], "limit_up": [1]},
        {"theme": "油气开采", "stocks": ["丙"], "limit_up": [1]},
    ]
    payload = _payload(
        items=[
            {"key": "sox", "name": "费城半导体", "pct": -4.69},
            {"key": "oil", "name": "纽约原油", "pct": -2.26},
        ]
    )
    line = DailySummarizer._macro_stock_line(payload, rows)
    # 两个题材 = 一个分号；句末「（昨日收盘）」不是题材。
    assert line.count("；") == 1


# --- F5：FedWatch 市场定价 ------------------------------------------------

_FW = {
    "meeting": "Jan 27, 2027 01:00PM ET",
    "updated": "Dec 10, 2026 11:35PM EST",
    "items": [
        {"range": "4.00 - 4.25", "pct": 26.1, "prev_day": 26.1, "prev_week": 22.6},
        {"range": "4.25 - 4.50", "pct": 73.9, "prev_day": 73.9, "prev_week": 73.8},
    ],
}


def test_fedwatch_line_says_market_pricing():
    """「市场定价」四个字是口径：抄市场的定价，不是我们的预测。"""
    line = DailySummarizer._fedwatch_line(_FW)

    assert "市场定价显示" in line
    assert "2027年1月27日" in line
    assert "4.25%-4.50%" in line and "73.9%" in line
    assert "4.00%-4.25%" in line and "26.1%" in line
    # 更新时间标「美东」，跟早报的北京时间不是一回事。
    assert "美东 12月10日 23:35" in line


def test_fedwatch_line_silent_without_data():
    """取不到就整句不印；有行但日期解析不出来也不印半句。"""
    assert DailySummarizer._fedwatch_line(None) == ""
    assert DailySummarizer._fedwatch_line({}) == ""
    assert DailySummarizer._fedwatch_line({"items": _FW["items"]}) == ""


def test_fedwatch_line_picks_two_highest():
    items = [
        {"range": "4.00 - 4.25", "pct": 10.0},
        {"range": "4.25 - 4.50", "pct": 70.0},
        {"range": "4.50 - 4.75", "pct": 20.0},
    ]
    line = DailySummarizer._fedwatch_line({"meeting": _FW["meeting"], "items": items})

    assert "70.0%" in line and "20.0%" in line
    assert "10.0%" not in line


def test_overnight_block_prints_fedwatch_after_factors(monkeypatch):
    """F5 排在因子行之后：同一条外部利率环境，换了个时间尺度。"""
    import asyncio

    from src.ai.summarizer import LABELS

    async def _premarket(*args, **kwargs):
        return {
            "snapshot": "2026-12-11",
            "indices": [],
            "mapping": [],
            "news": [],
            "events": "",
            "calendar": [],
        }

    async def _asia(*args, **kwargs):
        return None

    async def _overnight(*args, **kwargs):
        return {
            "indices": [],
            "close_date": "2026-12-10",
            "stamp": "",
            "holiday": {},
            "macro": {
                "as_of": "2026-12-11",
                "items": [{"key": "dxy", "name": "美元指数", "pct": -0.04}],
                "missing": [],
                "missing_names": [],
            },
            "ai_chain": None,
        }

    async def _no_movers(*args, **kwargs):
        return []

    monkeypatch.setattr("src.ai.summarizer.fetch_premarket", _premarket)
    monkeypatch.setattr("src.ai.summarizer.fetch_asia_open", _asia)
    monkeypatch.setattr("src.ai.summarizer.fetch_overnight", _overnight)
    monkeypatch.setattr("src.ai.summarizer.fetch_us_movers", _no_movers)
    monkeypatch.setattr("src.ai.summarizer.fedwatch.fetch_fedwatch", lambda *a, **k: _FW)

    out = asyncio.run(DailySummarizer()._overnight_block(LABELS["zh"], None, "2026-12-11"))

    assert "外部因子" in out
    assert "市场定价显示" in out
    assert out.index("外部因子") < out.index("市场定价显示")


def test_overnight_block_skips_fedwatch_on_us_holiday(monkeypatch):
    """美股休市日不印利率路径：那天没有新的定价。"""
    import asyncio

    from src.ai.summarizer import LABELS

    async def _premarket(*args, **kwargs):
        return {"snapshot": "", "indices": [], "mapping": [], "news": [], "events": "", "calendar": []}

    async def _asia(*args, **kwargs):
        return None

    async def _overnight(*args, **kwargs):
        return {
            "indices": [],
            "close_date": "",
            "stamp": "",
            "holiday": {"zh": "圣诞节"},
            "macro": None,
            "ai_chain": None,
        }

    async def _no_movers(*args, **kwargs):
        return []

    monkeypatch.setattr("src.ai.summarizer.fetch_premarket", _premarket)
    monkeypatch.setattr("src.ai.summarizer.fetch_asia_open", _asia)
    monkeypatch.setattr("src.ai.summarizer.fetch_overnight", _overnight)
    monkeypatch.setattr("src.ai.summarizer.fetch_us_movers", _no_movers)
    monkeypatch.setattr("src.ai.summarizer.fedwatch.fetch_fedwatch", lambda *a, **k: _FW)

    out = asyncio.run(DailySummarizer()._overnight_block(LABELS["zh"], None, "2026-12-25"))

    assert "市场定价显示" not in out

def test_fx_uses_lower_significance_threshold():
    """汇率 0.4% 算显著，商品 0.4% 不算。

    DESIGN 的 F2 写「汇率单日 > 0.3% 才算显著」，商品与指数用 1.0%：
    两类资产日波动率差一个量级，共用一条线会让汇率永远进不了传导句。
    """
    macro = {
        "items": [
            {"key": "usdcnh", "name": "离岸人民币", "pct": 0.4, "value": None},
            {"key": "copper", "name": "伦铜", "pct": 0.4, "value": None},
        ]
    }
    moved = DailySummarizer._macro_moved(macro)
    assert [x["key"] for x in moved] == ["usdcnh"]


def test_fx_below_threshold_is_dropped():
    """汇率 0.2% 仍不显著，不能因为阈值调低就什么都写。"""
    macro = {
        "items": [
            {"key": "usdcnh", "name": "离岸人民币", "pct": 0.2, "value": None},
        ]
    }
    assert DailySummarizer._macro_moved(macro) == []
