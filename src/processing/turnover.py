# -*- coding: utf-8 -*-
"""大盘成交额：同花顺为主，东方财富兜底，最后保留连板网原值。

口径固定为「沪深两市成交额」＝上证指数成交额 + 深证成指成交额，不含北交所；
与页面「两市成交」一行、以及连板网 ``turnover_yi`` 的既有口径一致。
2026-12-17 实测同花顺：沪深两市 13,514.17 亿；沪深京全 A（含北交所）
13,604.19 亿。两者差 90.02 亿，后者是审计 P2-9 的公开收盘口径，不混用。

同花顺通过 ``thsdk.klines`` 取指数日线（代码必须带市场前缀）：
上证 ``USHI1A0001``、深证成指 ``USZI399001``，``turnover`` 单位为元。
东财兜底走 ``push2his`` 指数日线，``f57`` 为成交额（元）。
"""

from __future__ import annotations

import re
import sys
from typing import Any, Dict, List, Optional

from src.processing import eastmoney

THS_INDEX_CODES = ("USHI1A0001", "USZI399001")
EM_INDEX_SECIDS = ("1.000001", "0.399001")
SCOPE_LABEL = "沪深两市（上证指数+深证成指，不含北交所）"


def pct_rank(values: List[float], x: Any) -> Optional[float]:
    """Where today sits inside the window, 0-100. Higher = higher value."""
    vals = [v for v in values if isinstance(v, (int, float))]
    if not vals or not isinstance(x, (int, float)):
        return None
    return round(sum(1 for v in vals if v <= x) / len(vals) * 100, 1)


def rank_window(values: List[float], x: float, limit: int = 250) -> Dict[str, Any]:
    """分位 + 实际取到的窗口长度；不足 limit 时按实有行数算并写明 window。"""
    vals = [v for v in values if isinstance(v, (int, float))]
    window = vals[-limit:] if limit else vals
    return {"pct": pct_rank(window, x), "window": len(window)}


def _iso_date(raw: Any) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) != 8:
        return ""
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"


def _filter_to_date(rows: List[Dict[str, Any]], date: str) -> List[Dict[str, Any]]:
    rows = [r for r in rows if r.get("date") and isinstance(r.get("turnover_yi"), (int, float))]
    rows.sort(key=lambda r: str(r["date"]))
    if date:
        rows = [r for r in rows if str(r["date"]) <= date]
    return rows


def _ths_series(thsdk: Any, code: str, count: int) -> Dict[str, float]:
    rows = thsdk.klines(code, count=count, interval="day") or []
    out: Dict[str, float] = {}
    for row in rows:
        day = _iso_date(getattr(row, "time", ""))
        amount = getattr(row, "turnover", None)
        if day and isinstance(amount, (int, float)):
            out[day] = float(amount) / 1e8
    return out


def _fetch_ths_history(count: int = 260) -> List[Dict[str, Any]]:
    import thsdk  # 延迟导入：没装 thsdk 时直接落到东财，不影响整篇

    thsdk.auth()
    sh = _ths_series(thsdk, THS_INDEX_CODES[0], count)
    sz = _ths_series(thsdk, THS_INDEX_CODES[1], count)
    dates = sorted(set(sh) & set(sz))
    return [
        {"date": d, "turnover_yi": round(sh[d] + sz[d], 2)}
        for d in dates
    ]


def resolve_turnover_history(
    count: int = 260, timeout: float = 20.0, date: str = ""
) -> Dict[str, Any]:
    """同花顺 → 东财 → 空（调用方保留连板网原值）。

    ``date`` 非空时要求最后一根日线正好是当天：源还没更新到当天就视为失败，
    不能拿昨天的成交额冒充今天。
    """
    errors: List[str] = []
    attempts = (
        ("ths", lambda: _fetch_ths_history(count)),
        ("eastmoney", lambda: eastmoney.market_turnover_history(count=count, timeout=timeout)),
    )
    for source, fetch in attempts:
        try:
            rows = _filter_to_date(fetch(), date)
            if len(rows) < 2:
                raise ValueError("有效交易日不足 2 天")
            if date and rows[-1]["date"] != date:
                raise ValueError(f"最新日线 {rows[-1]['date']} 不是 {date}")
            return {"source": source, "rows": rows, "errors": errors}
        except Exception as exc:  # noqa: BLE001 - 每个源独立降级
            errors.append(f"{source}: {type(exc).__name__}: {exc}")
            print(f"turnover: {source} 失败（{type(exc).__name__}: {exc}）", file=sys.stderr)
    return {"source": None, "rows": [], "errors": errors}


def format_turnover_value(yi: float) -> str:
    if yi >= 10000:
        return f"{yi / 10000:.2f}万亿"
    return f"{yi:.0f}亿"


def format_turnover_change(delta: float) -> str:
    return f"较前日 {delta:+.0f}亿"


def apply_breadth_turnover(
    breadth: Optional[Dict[str, Any]], resolved: Optional[Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """把成交额及其派生指标写回 ``extra.breadth``。

    只覆盖成交额相关字段，涨跌比、新高新低、stage2/stage4 等仍用连板网原值；
    两个来源在同一交易日的交易日历一致，成交额字段按同花顺/东财重算。
    """
    if not isinstance(breadth, dict) or not resolved or not resolved.get("rows"):
        return breadth
    rows = resolved["rows"]
    vals = [float(r["turnover_yi"]) for r in rows]
    if len(vals) < 2:
        return breadth
    today, prev = vals[-1], vals[-2]
    source = resolved.get("source") or ""

    today_block = breadth.setdefault("today", {})
    today_block["turnover_yi"] = round(today, 2)
    today_block["turnover_prev_yi"] = round(prev, 2)
    today_block["turnover_change_yi"] = round(today - prev, 2)
    today_block["turnover_source"] = source

    if len(vals) >= 20:
        ma20 = round(sum(vals[-20:]) / 20, 1)
        today_block["turnover_ma20_yi"] = ma20
        today_block["turnover_vs_ma20_pct"] = round((today / ma20 - 1) * 100, 1) if ma20 else None
        today_block["turnover_vs_ma20_x"] = round(today / ma20, 2) if ma20 else None
    else:
        ma20 = None
        today_block["turnover_ma20_yi"] = None
        today_block["turnover_vs_ma20_pct"] = None
        today_block["turnover_vs_ma20_x"] = None

    breadth.setdefault("pct_rank_60d", {})["turnover"] = pct_rank(vals[-60:], today)
    r250 = rank_window(vals, today, 250)
    p250 = breadth.setdefault("pct_rank_250d", {})
    p250["turnover"] = r250["pct"]
    p250["window"] = r250["window"]
    if ma20 is not None:
        ma_series = [sum(vals[i - 19 : i + 1]) / 20 for i in range(19, len(vals))]
        p250["turnover_ma20"] = rank_window(ma_series, ma_series[-1], 250)["pct"]
    else:
        p250["turnover_ma20"] = None

    by_md = {r["date"][5:]: float(r["turnover_yi"]) for r in rows}
    for item in breadth.get("recent5") or []:
        day = str(item.get("date") or "")[-5:]
        if day in by_md:
            item["turnover_yi"] = round(by_md[day], 2)

    breadth["turnover_source"] = source
    breadth["turnover_scope"] = SCOPE_LABEL
    breadth["turnover_date"] = rows[-1]["date"]
    return breadth


def apply_panel_turnover(
    panel: Optional[List[Dict[str, Any]]], resolved: Optional[Dict[str, Any]]
) -> Optional[List[Dict[str, Any]]]:
    """把页面顶部「两市成交」行改成同花顺/东财口径；值格式与连板网一致。"""
    if not isinstance(panel, list) or not resolved or not resolved.get("rows"):
        return panel
    rows = resolved["rows"]
    vals = [float(r["turnover_yi"]) for r in rows]
    if len(vals) < 2:
        return panel
    today, prev = vals[-1], vals[-2]
    row = next(
        (r for r in panel if str(r.get("label") or "").replace(" ", "") == "两市成交"),
        None,
    )
    if row is None:
        row = {"label": "两市成交", "value": "", "sub": ""}
        panel.append(row)
    row["value"] = format_turnover_value(today)
    row["sub"] = format_turnover_change(today - prev)
    return panel
