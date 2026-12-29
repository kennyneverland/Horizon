# -*- coding: utf-8 -*-
"""同花顺官方 Financial-API：涨停池（#17 第一层主源）。

接口文档：https://fuyao.aicubes.cn/docs/
GET /api/a-share/special-data/limit-up-pool，请求头 X-api-key。
Key 只从环境变量 HITHINK_FINANCE_API_KEY 读取，不写日志、不入库。

返回行统一成东财短字段（c/n/zdp/fund/fbt/zbc/lbc），下游现有消费方无需改读法；
缺失的成交额、换手率、流通市值等字段不补 0，留给下游按缺值处理。
"""

from __future__ import annotations

import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

API_URL = "https://fuyao.aicubes.cn/api/a-share/special-data/limit-up-pool"
BREAK_URL = "https://fuyao.aicubes.cn/api/a-share/special-data/limit-break-pool"
DOWN_URL = "https://fuyao.aicubes.cn/api/a-share/special-data/limit-down-pool"
SNAPSHOT_URL = "https://fuyao.aicubes.cn/api/a-share/prices/snapshot"
AUCTION_URL = "https://fuyao.aicubes.cn/api/a-share/auction/snapshot"
INDUSTRY_URL = "https://fuyao.aicubes.cn/api/a-share-index/constituents/ths-index-list-by-stock"
KEY_ENV = "HITHINK_FINANCE_API_KEY"
TIMEOUT = 20.0
PAGE_SIZE = 200
MAX_PAGES = 20
# 2026-12-29：12-29 晚报同花顺 Financial-API 连续 SSL 握手超时（涨停池主源、龙虎榜席位），
# 均为瞬时网络错误；这里对瞬时错误最多重试 2 次（退避 1.5s/3s），4xx 业务错误不重试。
RETRY_ATTEMPTS = 2
RETRY_BACKOFF = 1.5


def _open_json(request: urllib.request.Request, timeout: float, encoding: str = "utf-8",
               errors: str = "strict") -> Dict[str, Any]:
    """urlopen + JSON 解析，仅对瞬时网络错误重试；HTTP 4xx（非 429）直接抛出。"""
    last: Optional[Exception] = None
    for attempt in range(RETRY_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode(encoding, errors))
        except urllib.error.HTTPError as exc:
            if exc.code < 500 and exc.code != 429:
                raise
            last = exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
                ssl.SSLError, OSError) as exc:
            last = exc
        if attempt < RETRY_ATTEMPTS:
            time.sleep(RETRY_BACKOFF * (attempt + 1))
    raise last  # type: ignore[misc]


def _api_key() -> str:
    key = str(os.environ.get(KEY_ENV) or "").strip()
    if not key:
        raise RuntimeError(f"{KEY_ENV} 未配置")
    return key


def _date_ms(date: str) -> int:
    day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return int(day.timestamp() * 1000)


def _get_page(date: str, page: int, key: str) -> Dict[str, Any]:
    query = urllib.parse.urlencode(
        {
            "date_ms": _date_ms(date),
            "page": page,
            "size": PAGE_SIZE,
            "sort_field": "continue_day_cnt",
            "sort_dir": "desc",
        }
    )
    request = urllib.request.Request(
        f"{API_URL}?{query}",
        headers={
            "X-api-key": key,
            "Accept": "application/json",
            "User-Agent": "Horizon/1.0",
        },
    )
    doc = _open_json(request, TIMEOUT)
    if doc.get("code") != 0:
        raise ValueError(f"limit-up-pool code={doc.get('code')} message={doc.get('message')}")
    return doc.get("data") or {}


def _short_row(item: Dict[str, Any]) -> Dict[str, Any]:
    code = str(item.get("ticker") or item.get("thscode") or "").strip()
    if "." in code:
        code = code.split(".", 1)[0]
    return {
        "c": code,
        "n": item.get("name") or "",
        "zdp": item.get("price_change_ratio_pct"),
        "fund": item.get("seal_money"),
        "max_fund": item.get("max_seal_money"),
        "fbt": item.get("limit_up_time"),
        "zbc": item.get("open_times"),
        "lbc": item.get("continue_day_cnt"),
        "reason": item.get("limit_up_reason"),
        "is_st": item.get("is_st"),
    }


def fetch_limit_up_pool(date: str) -> List[Dict[str, Any]]:
    """取某个交易日的完整涨停池；空集返回 []，网络/接口错误直接抛出。"""
    key = _api_key()
    rows: List[Dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        data = _get_page(date, page, key)
        items = data.get("item") or []
        if not items:
            break
        rows.extend(_short_row(item) for item in items if isinstance(item, dict))
        pagination = data.get("pagination") or {}
        try:
            pages = int(pagination.get("pages") or 0)
        except (TypeError, ValueError):
            pages = 0
        if pages and page >= pages:
            break
    return rows


def _get_json(url: str, key: str, timeout: float = TIMEOUT) -> Dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"X-api-key": key, "Accept": "application/json", "User-Agent": "Horizon/1.0"},
    )
    doc = _open_json(request, timeout)
    if doc.get("code") != 0:
        raise ValueError(f"{url.split('/')[-1].split('?')[0]} code={doc.get('code')} message={doc.get('message')}")
    return doc.get("data") or {}


def _fetch_pool(url: str, date: str) -> List[Dict[str, Any]]:
    key = _api_key()
    rows: List[Dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        query = urllib.parse.urlencode({"date_ms": _date_ms(date), "page": page, "size": PAGE_SIZE})
        data = _get_json(f"{url}?{query}", key)
        items = data.get("item") or []
        if not items:
            break
        rows.extend(x for x in items if isinstance(x, dict))
        pages = int((data.get("pagination") or {}).get("pages") or 0)
        if pages and page >= pages:
            break
    return rows


def fetch_limit_down_pool(date: str) -> List[Dict[str, Any]]:
    return _fetch_pool(DOWN_URL, date)


def fetch_limit_break_pool(date: str) -> List[Dict[str, Any]]:
    return _fetch_pool(BREAK_URL, date)


def _thscode(code: str) -> str:
    code = str(code or "").strip()
    if "." in code:
        return code.upper()
    if code.startswith(("6", "9")):
        return code + ".SH"
    if code.startswith(("4", "8")):
        return code + ".BJ"
    return code + ".SZ"


def fetch_snapshot(codes: List[str]) -> Dict[str, Dict[str, Any]]:
    """按代码取同花顺行情快照，返回 {6位代码: item}；只用于补成交额等字段。"""
    uniq = [c for c in dict.fromkeys(str(x or "").strip() for x in codes) if c]
    if not uniq:
        return {}
    key = _api_key()
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(uniq), 100):
        chunk = uniq[i:i + 100]
        query = urllib.parse.urlencode({"thscodes": ",".join(_thscode(c) for c in chunk)})
        data = _get_json(f"{SNAPSHOT_URL}?{query}", key)
        for item in data.get("item") or []:
            if isinstance(item, dict) and item.get("ticker"):
                out[str(item["ticker"])] = item
    return out


def fetch_float_market_cap(codes: List[str]) -> Dict[str, float]:
    """按代码取同花顺最新流通市值（元），返回 {6位代码: 流通市值}；缺失不补 0。"""
    uniq = [c for c in dict.fromkeys(str(x or "").strip() for x in codes) if c]
    if not uniq:
        return {}
    key = _api_key()
    out: Dict[str, float] = {}
    for i in range(0, len(uniq), 100):
        chunk = uniq[i:i + 100]
        query = urllib.parse.urlencode(
            {"thscodes": ",".join(_thscode(c) for c in chunk), "stage": "final"}
        )
        data = _get_json(f"{AUCTION_URL}?{query}", key)
        for item in data.get("item") or []:
            if not isinstance(item, dict):
                continue
            code = str(item.get("ticker") or "").strip()
            if not code:
                code = str(item.get("thscode") or "").split(".", 1)[0]
            try:
                cap = float(item.get("float_market_cap"))
            except (TypeError, ValueError):
                continue
            if code and cap > 0:
                out[code] = cap
    return out


def fetch_industries(codes: List[str]) -> Dict[str, str]:
    """按股票代码取同花顺 90 类行业（现行一级），返回 {6位代码: 行业名}。"""
    uniq = [c for c in dict.fromkeys(str(x or "").strip() for x in codes) if c]
    if not uniq:
        return {}
    key = _api_key()
    out: Dict[str, str] = {}
    for i in range(0, len(uniq), 100):
        chunk = uniq[i:i + 100]
        query = urllib.parse.urlencode({"thscode": ",".join(_thscode(c) for c in chunk), "type": "industry"})
        data = _get_json(f"{INDUSTRY_URL}?{query}", key)
        for item in data.get("item") or []:
            if not isinstance(item, dict):
                continue
            code = str(item.get("thscode") or "").split(".", 1)[0]
            names = [str(x.get("name") or "").strip() for x in (item.get("index_list") or []) if isinstance(x, dict)]
            names = [n for n in names if n]
            if code and names:
                out[code] = names[0]
    return out


def lookup_industries_from_members(
    codes: List[str],
    members_path: str = "data/ths_concept_members.json",
    catalog_path: str = "data/ths_block_catalog.json",
) -> Dict[str, str]:
    """从已落盘的同花顺行业板块成员反查 90 类行业；只返回命中，不猜。"""
    want = set(c for c in (str(x or "").strip() for x in codes) if c)
    if not want:
        return {}
    with open(catalog_path, encoding="utf-8") as f:
        catalog = json.load(f)
    names = []
    for item in catalog.get("industry") or []:
        name = item.get("name") if isinstance(item, dict) else item
        if name:
            names.append(str(name))
    with open(members_path, encoding="utf-8") as f:
        doc = json.load(f)
    blocks = doc.get("concepts") or {}
    seen: Dict[str, str] = {}
    ambiguous = set()
    for name in names:
        block = blocks.get(name)
        if not isinstance(block, dict):
            continue
        for member in block.get("members") or []:
            if not isinstance(member, dict):
                continue
            code = str(member.get("code") or "").split(".", 1)[0]
            if code not in want:
                continue
            if code in seen and seen[code] != name:
                ambiguous.add(code)
            else:
                seen[code] = name
    return {code: name for code, name in seen.items() if code not in ambiguous}


def kpi_from_pools(zt_rows: List[Dict[str, Any]], break_rows: List[Dict[str, Any]], down_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    boards = [int(r.get("lbc") or 0) for r in zt_rows if isinstance(r, dict)]
    limit_up = len(zt_rows)
    zhaban = len(break_rows)
    seal = round(limit_up / (limit_up + zhaban) * 100, 1) if (limit_up + zhaban) else None
    return {
        "limit_up": limit_up,
        "limit_down": len(down_rows),
        "zhaban": zhaban,
        "seal_rate_pct": seal,
        "lianban": sum(1 for n in boards if n >= 2),
        "max_board": max(boards) if boards else 0,
    }


# ===== 2026-12-27 同花顺优先整改 P0：交易日历 / 龙虎榜 / 统计对账 / 标的检索 / 前复权K线 =====

CALENDAR_URL = "https://fuyao.aicubes.cn/api/a-share/calendar/trading-days"
TICKER_SEARCH_URL = "https://fuyao.aicubes.cn/api/meta/tickers/search"
DRAGON_TIGER_URL = "https://fuyao.aicubes.cn/api/a-share/special-data/dragon-tiger-list"
LHB_INSTITUTION_URL = "https://fuyao.aicubes.cn/api/a-share/special-data/dragon-tiger-stock-institution"
LIMIT_STATS_URL = "https://fuyao.aicubes.cn/api/a-share/special-data/limit-up-statistics"
HISTORICAL_URL = "https://fuyao.aicubes.cn/api/a-share/prices/historical"
TRADING_DAYS_CACHE = "data/ths_trading_days.json"
PUBLIC_POOL_URLS = {
    "zt": "https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool",
    "zb": "https://data.10jqka.com.cn/dataapi/limit_up/open_limit_pool",
}
PUBLIC_POOL_FIELDS = (
    "199112,10,9001,330323,330324,330325,9002,330329,"
    "133971,133970,1968584,3475914,9003,9004"
)


def _compact(day: str) -> str:
    return str(day or "").replace("-", "").strip()


def _iso(day: str) -> str:
    d = _compact(day)
    return f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else str(day or "")


def trading_days(start_date: str, end_date: str, timeout: float = TIMEOUT) -> List[str]:
    """A 股交易日序列（yyyyMMdd 字符串列表）。"""
    key = _api_key()
    query = urllib.parse.urlencode({"start_date": _compact(start_date), "end_date": _compact(end_date)})
    data = _get_json(f"{CALENDAR_URL}?{query}", key, timeout=timeout)
    return [str(x.get("date")) for x in data.get("item") or [] if isinstance(x, dict) and x.get("date")]


def _load_trading_cache(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_trading_cache(path: str, days: List[str]) -> None:
    if not path or not days:
        return
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        merged = set(str(x) for x in _load_trading_cache(path).get("days") or []) | set(days)
        doc = {
            "updated": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
            "days": sorted(merged),
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
    except OSError:
        pass


def is_trading_day(day: str, timeout: float = TIMEOUT, cache_path: str = TRADING_DAYS_CACHE) -> Optional[bool]:
    """同花顺交易日历判断；接口失败读本地缓存，缓存不覆盖该日返回 None（不猜）。"""
    target = _compact(day)
    if len(target) != 8 or not target.isdigit():
        return None
    try:
        anchor = datetime.strptime(target, "%Y%m%d")
    except ValueError:
        return None
    start = (anchor - timedelta(days=20)).strftime("%Y%m%d")
    try:
        days = trading_days(start, target, timeout=timeout)
    except Exception:
        cache = _load_trading_cache(cache_path)
        known = set(str(x) for x in cache.get("days") or [])
        if not known:
            return None
        lo, hi = min(known), max(known)
        if target < lo or target > hi:
            return None
        return target in known
    _save_trading_cache(cache_path, days)
    return target in set(days)


def fetch_limit_up_statistics(date: str, timeout: float = TIMEOUT) -> Dict[str, Any]:
    """涨停强度与晋级统计（用于 kpi_from_pools 对账，不改主值）。"""
    key = _api_key()
    query = urllib.parse.urlencode({"date": _iso(date)})
    return _get_json(f"{LIMIT_STATS_URL}?{query}", key, timeout=timeout)


def reconcile_kpi(kpi: Dict[str, Any], stats: Dict[str, Any]) -> Dict[str, Any]:
    """kpi_from_pools 与 limit-up-statistics 逐项对账；差异逐项列出。"""
    out: Dict[str, Any] = {}
    diffs: List[str] = []

    def cmp(name: str, a: Any, b: Any) -> None:
        out[name] = {"kpi": a, "statistics": b, "equal": (a == b) if (a is not None and b is not None) else None}
        if a is not None and b is not None and a != b:
            diffs.append(name)

    cmp("limit_up", kpi.get("limit_up"), stats.get("limit_up_stock_count"))
    cmp("zhaban", kpi.get("zhaban"), stats.get("open_stock_count"))
    seal = stats.get("seal_rate")
    seal_pct = round(float(seal) * 100, 1) if isinstance(seal, (int, float)) else None
    cmp("seal_rate_pct", kpi.get("seal_rate_pct"), seal_pct)
    exact = stats.get("exact_boards") or []
    lianban = (
        sum(int(x.get("stock_count") or 0) for x in exact if isinstance(x, dict) and int(x.get("board_num") or 0) >= 2)
        if exact else None
    )
    max_board = max((int(x.get("board_num") or 0) for x in exact if isinstance(x, dict)), default=None) if exact else None
    cmp("lianban", kpi.get("lianban"), lianban)
    cmp("max_board", kpi.get("max_board"), max_board)
    out["diff_fields"] = diffs
    out["consistent"] = not diffs
    out["source"] = "ths limit-up-statistics"
    return out


def fetch_ticker_search(query: str, asset_type: str = "a-share", limit: int = 10, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    key = _api_key()
    params = {"q": query, "limit": str(limit)}
    if asset_type:
        params["asset_type"] = asset_type
    data = _get_json(f"{TICKER_SEARCH_URL}?{urllib.parse.urlencode(params)}", key, timeout=timeout)
    return [x for x in data.get("item") or [] if isinstance(x, dict)]


def fetch_dragon_tiger(date: str, board_type: str = "all", timeout: float = TIMEOUT) -> Dict[str, Any]:
    key = _api_key()
    query = urllib.parse.urlencode({"board_type": board_type, "date": _iso(date)})
    return _get_json(f"{DRAGON_TIGER_URL}?{query}", key, timeout=timeout)


def fetch_lhb_institution(code: str, date: str, range_days: Optional[int] = None, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    key = _api_key()
    params = {"thscode": _thscode(code), "date": _iso(date)}
    if range_days in (1, 3):
        params["range_days"] = str(range_days)
    data = _get_json(f"{LHB_INSTITUTION_URL}?{urllib.parse.urlencode(params)}", key, timeout=timeout)
    return [x for x in data.get("item") or [] if isinstance(x, dict)]


def fetch_historical_forward(code: str, days: int = 260, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    """单只日线前复权（毫秒 start/end），按日期升序。"""
    key = _api_key()
    now_ms = int(datetime.now(ZoneInfo("Asia/Shanghai")).timestamp() * 1000)
    start = now_ms - int(days) * 86400 * 1000
    query = urllib.parse.urlencode({
        "thscode": _thscode(code), "interval": "1d", "start": start, "end": now_ms, "adjust": "forward",
    })
    data = _get_json(f"{HISTORICAL_URL}?{query}", key, timeout=timeout)
    items = [x for x in data.get("item") or [] if isinstance(x, dict)]
    items.sort(key=lambda x: int(x.get("date_ms") or 0))
    return items


def _norm_fbt(raw: Any) -> Optional[int]:
    """HH:MM / HHMMSS / 秒级或毫秒级时间戳 → HHMMSS 整数。"""
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = int(raw)
        if val > 10_000_000_000:
            val //= 1000
        if val > 1_000_000_000:
            try:
                return int(datetime.fromtimestamp(val, ZoneInfo("Asia/Shanghai")).strftime("%H%M%S"))
            except (OSError, ValueError):
                return None
        return val if val >= 10000 else val * 100
    s = str(raw).strip()
    if not s:
        return None
    if s.isdigit():
        return _norm_fbt(int(s))
    parts = s.split(":")
    try:
        h, m = int(parts[0]), int(parts[1])
        sec = int(parts[2]) if len(parts) > 2 else 0
    except (ValueError, IndexError):
        return None
    return h * 10000 + m * 100 + sec


def _public_board(row: Dict[str, Any]) -> Optional[int]:
    text = str(row.get("high_days") or row.get("continue_day_text") or "")
    if "首板" in text:
        return 1
    m = re.search(r"(\d+)板", text)
    if m:
        return int(m.group(1))
    cnt = row.get("continue_day_cnt")
    return int(cnt) if isinstance(cnt, int) else None


def fetch_public_pool(kind: str, date: str, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    """同花顺公开 dataapi 涨停/炸板池（免凭证），返回短字段行 c/n/fbt/lbc。"""
    url = PUBLIC_POOL_URLS[kind]
    rows: List[Dict[str, Any]] = []
    page = 1
    while page <= MAX_PAGES:
        query = urllib.parse.urlencode({
            "page": page, "limit": PAGE_SIZE, "field": PUBLIC_POOL_FIELDS,
            "filter": "HS,GEM2STAR", "order_field": "330324", "order_type": "0", "date": _compact(date),
        })
        req = urllib.request.Request(
            f"{url}?{query}",
            headers={"User-Agent": "Mozilla/5.0 (compatible; Horizon/1.0)", "Referer": "https://data.10jqka.com.cn/"},
        )
        doc = _open_json(req, timeout, errors="replace")
        if doc.get("status_code") != 0:
            raise ValueError(f"{kind} pool status_code={doc.get('status_code')}")
        data = doc.get("data") or {}
        info = data.get("info") or []
        total = int((data.get("page") or {}).get("total") or 0)
        rows.extend(x for x in info if isinstance(x, dict))
        if not info or len(rows) >= total:
            break
        page += 1
    out: List[Dict[str, Any]] = []
    for r in rows:
        code = str(r.get("code") or "").split(".")[0].strip()
        if not code:
            continue
        out.append({
            "c": code,
            "n": str(r.get("name") or "").strip(),
            "fbt": _norm_fbt(r.get("first_limit_up_time") or r.get("first_seal_time") or r.get("first_limit_time")),
            "lbc": _public_board(r) if kind == "zt" else None,
        })
    return out
