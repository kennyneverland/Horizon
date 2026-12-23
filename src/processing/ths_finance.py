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
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Dict, List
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
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        doc = json.loads(response.read().decode("utf-8"))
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


def _get_json(url: str, key: str) -> Dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"X-api-key": key, "Accept": "application/json", "User-Agent": "Horizon/1.0"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        doc = json.loads(response.read().decode("utf-8"))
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
