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
