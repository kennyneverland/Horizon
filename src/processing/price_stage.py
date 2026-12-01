"""股价所处阶段：60 日涨幅、距 60 日高点、是否涨停。

晚报和早报必须用同一份实现。晚报 18:30 用当日收盘算，早报 09:40 用前一交易日
收盘算——对同一根 K 线，两边看到的是同一个收盘价，阈值才能直接共用。两套代码
各写一遍，迟早漂移成两个标准。

口径沿用晚报原有实现：涨幅取第 61 根收盘到最新一根，高点取最近 60 根收盘的最高。
连板网那两列没标口径，个别票会和它差零点几个点。
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
UA = "Mozilla/5.0 (compatible; Horizon/1.0)"
# 只对网络错误退避重试：次新股与坏代码重试多少次都是同一个结果。
RETRY_DELAYS = (0.3, 0.9)
# 60 个交易日窗口 + 1 根基准，多取几根防止停牌缺口。
FETCH_BARS = 70
# 涨停判定留 0.3 个百分点的容差：交易所按分位取整，+9.98% 也可能是涨停。
LIMIT_TOLERANCE = 0.3


def secid(code: str) -> str:
    """6 开头沪市，其余深市。北交所在东财也是 0. 前缀。"""
    return f"1.{code}" if code.startswith("6") else f"0.{code}"


def limit_up_pct(code: str) -> float:
    """按代码前缀判涨停幅度：北交所 30%，创业板/科创板 20%，其余 10%。"""
    code = str(code or "").strip()
    if code.startswith(("4", "8", "920")):
        return 30.0
    if code.startswith(("30", "688")):
        return 20.0
    return 10.0


def _fetch_closes(code: str) -> Tuple[list, str]:
    """取最近若干根日线收盘。返回（收盘序列，原因）。"""
    query = urllib.parse.urlencode(
        {
            "secid": secid(code),
            "klt": 101,
            "fqt": 1,
            "lmt": FETCH_BARS,
            "fields1": "f1,f2,f3",
            "fields2": "f51,f53",
        }
    )
    try:
        req = urllib.request.Request(f"{KLINE_URL}?{query}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:  # noqa: BLE001
        # 400/404 是源站没有这个代码，重试不会把退市股变出来。
        reason = "bad_code" if exc.code in (400, 404) else "net_error"
        logger.warning("kline(%s) failed: %s", code, exc)
        return [], reason
    except Exception as exc:  # noqa: BLE001 - 少一只不影响别的
        logger.warning("kline(%s) failed: %s", code, exc)
        return [], "net_error"
    closes = []
    for line in (data.get("data") or {}).get("klines") or []:
        parts = str(line).split(",")
        if len(parts) < 2:
            continue
        try:
            closes.append(float(parts[1]))
        except ValueError:
            continue
    if not closes:
        logger.warning("kline(%s) failed: empty klines", code)
        return [], "bad_code"
    return closes, "ok"


def stage(code: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """一只票的前收位置。取不到返回 ``(None, reason)``，不拿估算值填。

    ``reason``：``net_error`` 值得重试；``short_history`` 上市不满 61 个交易日，
    本来就没有 60 日口径；``bad_code`` 是代码或价格字段有问题。
    """
    closes, reason = _fetch_closes(code)
    if not closes:
        return None, reason
    if len(closes) < 61:
        return None, "short_history"
    last, base, high, prev = closes[-1], closes[-61], max(closes[-60:]), closes[-2]
    if base <= 0 or high <= 0 or prev <= 0:
        logger.warning("kline(%s) failed: non-positive price", code)
        return None, "bad_code"
    pct = limit_up_pct(code)
    change = (last / prev - 1) * 100
    return (
        {
            "today": f"{change:+.1f}%",
            "gain60": f"{(last / base - 1) * 100:+.1f}%",
            "from_high": f"{(last / high - 1) * 100:+.1f}%",
            "gain60_num": round((last / base - 1) * 100, 1),
            "from_high_num": round((last / high - 1) * 100, 1),
            "close": last,
            "prev_close": prev,
            "limit_up": change >= pct - LIMIT_TOLERANCE,
        },
        "ok",
    )


def stage_with_retry(code: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """只有 ``net_error`` 退避重试，另外两类直接返回。"""
    hit, reason = stage(code)
    for delay in RETRY_DELAYS:
        if reason != "net_error":
            break
        time.sleep(delay)
        hit, reason = stage(code)
    return hit, reason
