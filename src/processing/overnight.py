"""Overnight US tape from Sina Finance.

lianban's morning brief carried the same numbers, but only on trading days and
under a daily browse quota that already answers 429. Sina answers every day
with the last close, which is what a weekend digest needs: on a Saturday it
returns Friday's close, and on Monday it returns that same Friday close again,
because the US market does not trade over the weekend. The block therefore
needs no freshness gate — it only has to print which session the numbers
belong to.

The US ticker → A-share theme map used to live here too, as a fixed seventeen
ticker list with hand-copied themes. It is gone: the digest now prints the map
only from lianban's morning page, which ranks it by that day's heat, and prints
nothing when that page is missing. A fixed list looks like a read on the A-share
main line while saying nothing about it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

SINA_URL = "https://hq.sinajs.cn/list="
TIMEOUT_SECONDS = 15.0
HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
}

INDICES = (
    ("费城半导体", "gb_sox"),
    ("纳指100", "gb_ndx"),
    ("纳斯达克", "gb_ixic"),
    ("道琼斯", "gb_dji"),
    ("标普500", "gb_inx"),
)

# A50 期指在新浪是期货代码（hf_ 前缀），字段布局跟美股指数（gb_）不一样：
# 只给现价和昨收，不给涨跌幅。而且早报 09:45 跑时 A50 日盘已经开了四十分钟，
# 现价是今天的价，不是昨夜收盘。要的是“外资昨夜怎么看 A 股”，那就得取昨夜收盘。
# 所以走日 K 接口：日 K 最后一根是当天正在进行的交易日，它的前一根
# 才是昨夜 05:15 定稿的收盘。
A50_SYMBOL = "CHA50CFD"
A50_KLINE_URL = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_=/"
    "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={symbol}"
)
A50_NAME = "A50期指"
_A50_RE = re.compile(r"var _=\((\[.*\])\)", re.S)

_LINE_RE = re.compile(r'var hq_str_(gb_\w+)="([^"]*)";')


def parse(text: str) -> Dict[str, Dict[str, Any]]:
    """``var hq_str_gb_amd="超威半导体,489.1900,-7.72,2026-11-20 09:16:27,..."``

    Field 0 is the Chinese name, 1 the last price, 2 the percent change and 3
    the Beijing timestamp of that print. An empty payload means Sina has no
    quote for the code, and the row is dropped.
    """
    rows: Dict[str, Dict[str, Any]] = {}
    for code, payload in _LINE_RE.findall(text):
        fields = payload.split(",")
        if len(fields) < 4 or not fields[1].strip():
            continue
        try:
            pct = float(fields[2])
        except ValueError:
            continue
        rows[code] = {
            "name": fields[0].strip(),
            "pct": pct,
            "stamp": fields[3].strip(),
        }
    return rows


def _close_date(stamp: str) -> str:
    """Beijing print time → the US session it belongs to, as ``11-19``.

    A US close lands at 04:00–05:00 Beijing the next morning, so any print
    before noon belongs to the previous US date. Anything after noon is a
    pre-market quote for the session that has not closed yet.
    """
    try:
        moment = datetime.strptime(stamp[:16], "%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return ""
    if moment.hour < 12:
        moment -= timedelta(days=1)
    return f"{moment.month}-{moment.day:02d}"


CST = timezone(timedelta(hours=8))

# NYSE 的常规休市日按规则算，不维护年表：固定日期 + 第 n 个周几 + 复活节前的
# 周五。临时休市（国葬、飓风）不在其中，那时 _us_holiday 返回 None，块照原样
# 打印数据并标注交易日——查不到原因就不编一个。
_HOLIDAY_NAMES = {
    "new_year": {"zh": "元旦", "en": "New Year's Day"},
    "mlk": {"zh": "马丁·路德·金纪念日", "en": "Martin Luther King Jr. Day"},
    "presidents": {"zh": "总统日", "en": "Presidents' Day"},
    "good_friday": {"zh": "耶稣受难日", "en": "Good Friday"},
    "memorial": {"zh": "阵亡将士纪念日", "en": "Memorial Day"},
    "juneteenth": {"zh": "六月节", "en": "Juneteenth"},
    "independence": {"zh": "独立日", "en": "Independence Day"},
    "labor": {"zh": "劳动节", "en": "Labor Day"},
    "thanksgiving": {"zh": "感恩节", "en": "Thanksgiving Day"},
    "christmas": {"zh": "圣诞节", "en": "Christmas Day"},
}


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """某月第 n 个星期 weekday（0=周一）。"""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    """某月最后一个星期 weekday。"""
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _easter(year: int) -> date:
    """Anonymous Gregorian algorithm。"""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _observed(day: date) -> date:
    """周六的假日提前到周五，周日的推后到周一。"""
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def _holiday_table(year: int) -> Dict[date, str]:
    return {
        _observed(date(year, 1, 1)): "new_year",
        _nth_weekday(year, 1, 0, 3): "mlk",
        _nth_weekday(year, 2, 0, 3): "presidents",
        _easter(year) - timedelta(days=2): "good_friday",
        _last_weekday(year, 5, 0): "memorial",
        _observed(date(year, 6, 19)): "juneteenth",
        _observed(date(year, 7, 4)): "independence",
        _nth_weekday(year, 9, 0, 1): "labor",
        _nth_weekday(year, 11, 3, 4): "thanksgiving",
        _observed(date(year, 12, 25)): "christmas",
    }


def _us_holiday(day: date) -> Optional[Dict[str, str]]:
    """美东某日是常规休市日时返回节日名（中英各一份），否则 None。

    查前后三年：元旦落在周六时会提前到上一年的 12/31，那张表挂在前一年。
    """
    for year in (day.year - 1, day.year, day.year + 1):
        key = _holiday_table(year).get(day)
        if key:
            return _HOLIDAY_NAMES[key]
    return None


def last_night_holiday(today: date) -> Optional[Dict[str, str]]:
    """昨夜美股是不是因节日休市。

    今晨对应的美东日期就是北京日期减一天。周末不开市属于周期性安排，
    不在这条判断里——那种情况沿用原行为，打印数据并标注交易日。
    """
    day = today - timedelta(days=1)
    if day.weekday() >= 5:
        return None
    return _us_holiday(day)


async def fetch_overnight(url: str = SINA_URL) -> Optional[Dict[str, Any]]:
    """One GET per run; any failure returns None and the digest drops the block."""
    codes = [code for _, code in INDICES]
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
            response = await client.get(url + ",".join(codes), headers=HEADERS)
            response.raise_for_status()
            rows = parse(response.content.decode("gbk", "replace"))
    except Exception as exc:  # noqa: BLE001 - the block is optional
        logger.warning("Overnight tape unavailable: %s", exc)
        return None

    indices: List[Dict[str, Any]] = [
        {"name": label, "pct": rows[code]["pct"]}
        for label, code in INDICES
        if code in rows
    ]
    if not indices:
        logger.warning("Overnight tape parsed empty; block skipped")
        return None

    # A50 期指走另一个接口，单独取；拿不到就不加，不影响美股那几行。
    a50 = await fetch_a50_close(datetime.now(CST).date())
    if a50:
        indices.append(a50)

    stamp = next((rows[code]["stamp"] for _, code in INDICES if code in rows), "")
    holiday = last_night_holiday(datetime.now(CST).date())
    # 外部因子（费半、金铜油、美元、离岸人民币）走新浪另一个接口，单独取。
    # 它是「隔夜外盘」的下半段：指数只说涨跌，因子才说传导。取不到就空着，
    # 不挡上面那几行，也不拿别的因子顶替。
    macro: Dict[str, Any] = {}
    try:
        from .macro import fetch_macro

        macro = await asyncio.to_thread(fetch_macro)
    except Exception as exc:  # noqa: BLE001 - 可选块
        logger.warning("Macro factors unavailable: %s", exc)
    # S1 的三只权重股（英伟达、博通、台积电）不在 us_movers 的映射池里，
    # 另取一次；拿不到就不印那一句，同样不挡上面几行。
    ai_chain: Dict[str, Any] = {}
    try:
        from .scenarios import fetch_ai_chain

        ai_chain = await asyncio.to_thread(fetch_ai_chain)
    except Exception as exc:  # noqa: BLE001 - 可选块
        logger.warning("AI chain unavailable: %s", exc)
    kr_semis: Dict[str, Any] = {}
    try:
        from .scenarios import fetch_kr_semis

        kr_semis = await asyncio.to_thread(fetch_kr_semis)
    except Exception as exc:  # noqa: BLE001 - 可选块
        logger.warning("KR semis unavailable: %s", exc)
    brief = {
        "indices": indices,
        "close_date": _close_date(stamp),
        "stamp": stamp,
        "holiday": holiday,
        "macro": macro,
        "ai_chain": ai_chain,
        "kr_semis": kr_semis,
    }
    logger.warning(
        "Overnight tape %s: %d indices, stamp %s, holiday %s",
        brief["close_date"] or "(no date)",
        len(indices),
        stamp or "(none)",
        (holiday or {}).get("zh") or "(none)",
    )
    return brief


def parse_a50(text: str, today: date) -> Optional[Dict[str, Any]]:
    """日 K 尾部两根 → 昨夜收盘与涨跌幅。

    只认日期早于 ``today`` 的行：当天那根是进行中的交易日，close 就是最新价，
    拿它当收盘会把日内波动算成隔夜涨跌。
    """
    match = _A50_RE.search(text)
    if not match:
        return None
    try:
        rows = json.loads(match.group(1))
    except ValueError:
        return None
    past: List[Tuple[date, float]] = []
    for row in rows:
        try:
            day = datetime.strptime(str(row.get("date") or "")[:10], "%Y-%m-%d").date()
            close = float(row.get("close"))
        except (ValueError, TypeError):
            continue
        if day >= today or not close:
            continue
        past.append((day, close))
    if len(past) < 2:
        return None
    past.sort(key=lambda pair: pair[0])
    (_prev_day, prev_close), (last_day, last_close) = past[-2], past[-1]
    return {
        "name": A50_NAME,
        "pct": (last_close - prev_close) / prev_close * 100,
        "close": last_close,
        "date": f"{last_day.month}-{last_day.day:02d}",
    }


async def fetch_a50_close(today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """A50 昨夜收盘。拿不到就不加这一项，不挡外盘块。"""
    if today is None:
        today = datetime.now(CST).date()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
            response = await client.get(
                A50_KLINE_URL.format(symbol=A50_SYMBOL), headers=HEADERS
            )
            response.raise_for_status()
            text = response.content.decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - 这一项可选
        logger.warning("A50 close unavailable: %s", exc)
        return None
    row = parse_a50(text, today)
    if row is None:
        logger.warning("A50 close parsed empty; row skipped")
    return row
