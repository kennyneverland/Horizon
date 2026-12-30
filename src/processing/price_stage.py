"""股价所处阶段：60 日涨幅、距 60 日高点、是否涨停。

晚报和早报必须用同一份实现。晚报 18:30 用当日收盘算，早报 09:45 用前一交易日
收盘算——对同一根 K 线，两边看到的是同一个收盘价，阈值才能直接共用。两套代码
各写一遍，迟早漂移成两个标准。

口径（写死，不再变）：**60 个交易日、前复权、收盘价**。
涨幅取第 61 根收盘到最新一根，高点取最近 60 根收盘的最高。

2026-12-07 审计发现这一列不可复算：古井贡酒晚报 12.4%、第三方 15.9%。
腾讯三种口径实测后定位：前复权 15.94%、**后复权 12.44%**、不复权 15.94%。
东财 ``fqt=1`` 返回的是后复权，不是前复权，所以整列系统性偏低 0.5–3.5pct。
前复权与不复权在「窗口内无分红」时相等，所以第三方用不复权能对上，
而只有 3 只吻合——那 3 只恰好 60 日内无分红。
连板网那两列没标口径，个别票会和它差零点几个点。
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
SINA_KLINE = (
    "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php"
    "/CN_MarketData.getKLineData"
)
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


def _fetch_closes_em(code: str) -> Tuple[list, str]:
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


TENCENT_KLINE = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
# 2026-12-15 早报：GitHub runner 对主域名批量返回 HTTP 501，95 只票回退到
# 新浪不复权。腾讯行情备用入口给的是同一份前复权日线，放在主域名之后、
# 东财/新浪之前，避免主域名单点故障把整列口径换掉。
TENCENT_KLINE_PROXY = (
    "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
)
TENCENT_KLINE_URLS = (
    ("腾讯", TENCENT_KLINE),
    ("腾讯备用", TENCENT_KLINE_PROXY),
)


def _tencent_symbol(code: str) -> str:
    """6 位代码 → 腾讯的 sh／sz／bj 前缀。"""
    code = str(code or "").strip()
    if code.startswith("92") or code.startswith(("4", "8")):
        return "bj" + code
    if code.startswith(("6", "9")):
        return "sh" + code
    return "sz" + code


def _parse_tencent_closes(data: Any, symbol: str) -> list:
    node = (data.get("data") or {}).get(symbol) or {}
    klines = node.get("qfqday") or node.get("day") or []
    closes = []
    for row in klines:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        try:
            closes.append(float(row[2]))
        except (TypeError, ValueError):
            continue
    return closes


def _fetch_closes_tencent(code: str) -> Tuple[list, str]:
    """腾讯前复权日线。**主源**。

    2026-12-07 实测：qfq 与不复权在窗口内无分红时相等（古井 15.94%、今世缘 16.21%），
    与第三方独立复算一致；而东财 fqt=1 给的是后复权（12.44%、13.34%），
    会把近期涨幅算小。所以主源换成这里，口径明确为前复权。

    2026-12-15：主域名在 GitHub runner 上返回 501，改走腾讯备用入口（同为前复权），
    两个入口都失败才让后面的东财/新浪兜底。
    """
    symbol = _tencent_symbol(code)
    errors = []
    for index, (label, base) in enumerate(TENCENT_KLINE_URLS):
        url = f"{base}?param={symbol},day,,,{FETCH_BARS},qfq"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001 - 少一只不影响别的
            errors.append(f"{label}: {exc}")
            continue
        closes = _parse_tencent_closes(data, symbol)
        if closes:
            if index > 0 and errors:
                logger.warning(
                    "kline(%s) tencent primary failed (%s); used proxy (qfq)",
                    code,
                    errors[0],
                )
            return closes, "ok"
        errors.append(f"{label}: empty klines")
    logger.warning("kline(%s) tencent failed: %s", code, "; ".join(errors))
    return [], "bad_code" if any("empty klines" in e for e in errors) else "net_error"


def _sina_symbol(code: str) -> str:
    """6 位代码 → 新浪的 sh／sz／bj 前缀。北交所 92 开头要先于沪市 9 判断。"""
    code = str(code or "").strip()
    if code.startswith("92") or code.startswith(("4", "8")):
        return "bj" + code
    if code.startswith(("6", "9")):
        return "sh" + code
    return "sz" + code


def _fetch_closes_sina(code: str) -> Tuple[list, str]:
    """新浪日线兜底。这个接口不返回复权价：窗口内没有除权日时与前复权一致，
    跨到 5–7 月除权季时，除权当天的跳空会让 gain60／from_high 偏一点。
    东财连得上时优先走东财，就是为了拿到复权价。"""
    url = (
        f"{SINA_KLINE}?symbol={_sina_symbol(code)}"
        f"&scale=240&ma=no&datalen={FETCH_BARS}"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            rows = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 - 少一只不影响别的
        logger.warning("kline(%s) sina failed: %s", code, exc)
        return [], "net_error"
    if not isinstance(rows, list):
        return [], "bad_code"
    closes = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            closes.append(float(row.get("close")))
        except (TypeError, ValueError):
            continue
    if not closes:
        return [], "bad_code"
    return closes, "ok"


def _fetch_closes(code: str) -> Tuple[list, str]:
    """腾讯前复权优先，主域名失败先走腾讯备用入口，再退东财/新浪。

    2026-12-01 晚报 26 只票在东财上 0 只取到（502 与连接重置），12-02 沙箱复现
    同一个错。东财整段不可用时不能对它重试，换源比退避有用。三个源都拿不到
    才返回失败，``bad_code`` 也照样试一次新浪——两家收录口径不完全一致。
    """
    # 顺序：腾讯前复权（主域名→备用入口）→ 东财（fqt=1，实测为后复权，仅当腾讯不通时退而求其次）
    # → 新浪（不复权）。三个源口径不完全一致，但只有腾讯是明确的前复权；
    # 后两级命中时 logger 会记一笔，便于事后追溯哪只票换了口径。
    closes, reason = _fetch_closes_tencent(code)
    if closes:
        return closes, "ok"
    ths, _ths_reason = _fetch_closes_ths(code)
    if ths:
        return ths, "ok"
    em, em_reason = _fetch_closes_em(code)
    if em:
        logger.warning("kline(%s) fell back to EM (hfq), not qfq", code)
        return em, "ok"
    alt, alt_reason = _fetch_closes_sina(code)
    if alt:
        logger.warning("kline(%s) fell back to SINA (unadjusted)", code)
        return alt, "ok"
    return [], reason if reason == "net_error" else alt_reason


def _date_key(raw: Any) -> str:
    """2026-12-17 / 20261217 -> 20261217。"""
    return re.sub(r"\D", "", str(raw or ""))[:8]


def _bars_tencent(code: str) -> Tuple[list, list, str]:
    symbol = _tencent_symbol(code)
    errors = []
    for index, (label, base) in enumerate(TENCENT_KLINE_URLS):
        url = f"{base}?param={symbol},day,,,{FETCH_BARS},qfq"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: {exc}")
            continue
        node = (data.get("data") or {}).get(symbol) or {}
        rows = node.get("qfqday") or node.get("day") or []
        dates, closes = [], []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 3:
                continue
            try:
                closes.append(float(row[2]))
                dates.append(_date_key(row[0]))
            except (TypeError, ValueError):
                continue
        if closes:
            return dates, closes, "ok"
        errors.append(f"{label}: empty klines")
    return [], [], "bad_code" if any("empty klines" in e for e in errors) else "net_error"


def _bars_em(code: str) -> Tuple[list, list, str]:
    query = urllib.parse.urlencode({
        "secid": secid(code), "klt": 101, "fqt": 1, "lmt": FETCH_BARS,
        "fields1": "f1,f2,f3", "fields2": "f51,f53",
    })
    try:
        req = urllib.request.Request(f"{KLINE_URL}?{query}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        return [], [], "net_error"
    dates, closes = [], []
    for line in (data.get("data") or {}).get("klines") or []:
        parts = str(line).split(",")
        if len(parts) < 2:
            continue
        try:
            closes.append(float(parts[1]))
            dates.append(_date_key(parts[0]))
        except ValueError:
            continue
    return (dates, closes, "ok") if closes else ([], [], "bad_code")


def _bars_sina(code: str) -> Tuple[list, list, str]:
    url = (f"{SINA_KLINE}?symbol={_sina_symbol(code)}"
           f"&scale=240&ma=no&datalen={FETCH_BARS}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            rows = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return [], [], "net_error"
    if not isinstance(rows, list):
        return [], [], "bad_code"
    dates, closes = [], []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            closes.append(float(row.get("close")))
            dates.append(_date_key(row.get("day")))
        except (TypeError, ValueError):
            continue
    return (dates, closes, "ok") if closes else ([], [], "bad_code")


def _fetch_bars(code: str) -> Tuple[list, list, str]:
    dates, closes, reason = _bars_tencent(code)
    if closes:
        return dates, closes, "ok"
    # 2026-12-27 C1：腾讯之后、东财之前插入同花顺前复权三层
    # （Financial API → 公开 d.10jqka → 凭证 thsdk）。
    for _fn in (_bars_ths_finance, _bars_ths_public, _bars_ths_sdk):
        dates, closes, _r = _fn(code)
        if closes:
            return dates, closes, "ok"
    dates, closes, em_reason = _bars_em(code)
    if closes:
        return dates, closes, "ok"
    dates, closes, alt_reason = _bars_sina(code)
    if closes:
        return dates, closes, "ok"
    return [], [], reason if reason == "net_error" else alt_reason


def _calc_stage(code: str, closes: list, date: str = "") -> Tuple[Optional[Dict[str, Any]], str]:
    if len(closes) < 61:
        return None, "short_history"
    last, base, high, prev = closes[-1], closes[-61], max(closes[-60:]), closes[-2]
    if base <= 0 or high <= 0 or prev <= 0:
        logger.warning("kline(%s) failed: non-positive price", code)
        return None, "bad_code"
    pct = limit_up_pct(code)
    change = (last / prev - 1) * 100
    gain10_num = None
    if len(closes) >= 11 and closes[-11] > 0:
        gain10_num = round((last / closes[-11] - 1) * 100, 1)
    return ({
        "date": date,
        "gain10": (f"{gain10_num:+.1f}%" if gain10_num is not None else ""),
        "gain10_num": gain10_num, "gain10_ok": gain10_num is not None,
        "today": f"{change:+.1f}%", "today_num": round(change, 2),
        "gain60": f"{(last / base - 1) * 100:+.1f}%",
        "from_high": f"{(last / high - 1) * 100:+.1f}%",
        "gain60_num": round((last / base - 1) * 100, 1),
        "from_high_num": round((last / high - 1) * 100, 1),
        "close": last, "prev_close": prev,
        "limit_up": change >= pct - LIMIT_TOLERANCE,
    }, "ok")


def stage_as_of(code: str, as_of: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """按指定交易日（YYYY-MM-DD 或 YYYYMMDD）收盘算位置。

    早报 09:45 拉日线时，源站可能已经把当天盘中那一根算进去；不截断就会把
    「今日盘中」当成「昨日收盘」，盘面回执与晚报/第三方对不上（2026-12-18 审计）。
    """
    dates, closes, reason = _fetch_bars(code)
    if not closes:
        return None, reason
    key = _date_key(as_of)
    pairs = [(d, c) for d, c in zip(dates, closes) if c > 0 and (not key or d <= key)]
    if not pairs:
        return None, "short_history" if len(closes) < 61 else "bad_code"
    dates, closes = zip(*pairs)
    return _calc_stage(code, list(closes), str(dates[-1]))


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
    gain10_num = None
    if len(closes) >= 11 and closes[-11] > 0:
        gain10_num = round((last / closes[-11] - 1) * 100, 1)
    return (
        {
            "gain10": (f"{gain10_num:+.1f}%" if gain10_num is not None else ""),
            "gain10_num": gain10_num,
            "gain10_ok": gain10_num is not None,
            "today": f"{change:+.1f}%",
            "today_num": round(change, 2),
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


# ===== 2026-12-27 C1：同花顺前复权日线三层（Financial API → 公开 d.10jqka → 凭证 thsdk） =====

def _ms_day(ms: Any) -> str:
    try:
        from datetime import datetime, timedelta, timezone
        return datetime.fromtimestamp(int(ms) / 1000, timezone(timedelta(hours=8))).strftime("%Y%m%d")
    except (TypeError, ValueError, OSError):
        return ""


def _bars_ths_finance(code: str) -> Tuple[list, list, str]:
    """同花顺 Financial-API 前复权日线（C1 第二层）。"""
    try:
        from . import ths_finance
        items = ths_finance.fetch_historical_forward(code, days=260)
    except Exception as exc:  # noqa: BLE001
        logger.warning("kline(%s) ths_finance failed: %s", code, exc)
        return [], [], "net_error"
    pairs = []
    for it in items:
        try:
            c = float(it.get("close_price"))
        except (TypeError, ValueError):
            continue
        d = _ms_day(it.get("date_ms"))
        if d and c > 0:
            pairs.append((d, c))
    pairs.sort()
    pairs = pairs[-FETCH_BARS:]
    if not pairs:
        return [], [], "bad_code"
    return [d for d, _ in pairs], [c for _, c in pairs], "ok"


def _bars_ths_public(code: str) -> Tuple[list, list, str]:
    """同花顺公开 d.10jqka 前复权日线（C1 第三层）。"""
    try:
        from . import ths_stock_metrics as sm
        pairs = sm.fetch_kline_bars(code)
    except Exception as exc:  # noqa: BLE001
        logger.warning("kline(%s) ths public failed: %s", code, exc)
        return [], [], "net_error"
    if not pairs:
        return [], [], "bad_code"
    pairs = pairs[-FETCH_BARS:]
    return [d for d, _ in pairs], [c for _, c in pairs], "ok"


def _bars_ths_sdk(code: str) -> Tuple[list, list, str]:
    """同花顺凭证 thsdk 前复权日线（C1 第四层）。"""
    try:
        import thsdk  # noqa: PLC0415
        from . import ths_quotes
        full = ths_quotes.ths_code(code)
        if not full:
            return [], [], "bad_code"
        rows = thsdk.klines(full, count=FETCH_BARS, adjust="forward", interval="day")
    except Exception as exc:  # noqa: BLE001
        logger.warning("kline(%s) thsdk failed: %s", code, exc)
        return [], [], "net_error"
    pairs = []
    for row in rows or []:
        try:
            d = row.to_dict() if hasattr(row, "to_dict") else (row if isinstance(row, dict) else {})
            day = _date_key(d.get("time"))
            c = float(d.get("close"))
        except (TypeError, ValueError, AttributeError):
            continue
        if len(day) == 8 and c > 0:
            pairs.append((day, c))
    pairs.sort()
    pairs = pairs[-FETCH_BARS:]
    if not pairs:
        return [], [], "bad_code"
    return [d for d, _ in pairs], [c for _, c in pairs], "ok"


def _fetch_closes_ths(code: str) -> Tuple[list, str]:
    for fn in (_bars_ths_finance, _bars_ths_public, _bars_ths_sdk):
        _dates, closes, _reason = fn(code)
        if closes:
            return closes, "ok"
    return [], "net_error"
