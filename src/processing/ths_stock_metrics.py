# -*- coding: utf-8 -*-
"""早报关联个股指标（2026-12-23 用户方案第 3 条，全部同花顺口径）。

- 昨日涨跌幅、60 日涨幅、距 60 日高点：同花顺日线（d.10jqka.com.cn 公开日 K，
  截至上一交易日收盘），取不到返回 None，页面标「—」，不补 0。
- 今日 09:45 涨跌幅：读 `data/opening/<YYYYMMDD>.json` 的 `stock_quotes`
  （09:50 开盘窗口落盘，口径同概念快照）；未落盘标「—」。
- 昨日及 5 日主力净额：读 `data/stock_flow/<YYYY-MM-DD>.json`（盘后落盘，
  同花顺个股资金流）；未落盘标「—」。
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Referer": "https://stockpage.10jqka.com.cn/",
}
KLINE_URL = "https://d.10jqka.com.cn/v6/line/hs_{code}/01/last.js"
QUOTE_URL = "https://d.10jqka.com.cn/v6/realhead/hs_{code}/last.js"
TIMEOUT = 8.0
CST = timezone(timedelta(hours=8))
logger = logging.getLogger(__name__)
MAX_WORKERS = 8
MAX_STOCKS = 200

_MEMBER_RE = re.compile(r"^(.*?)\s*[（(](\d{6})[)）]")
_NOTE_RE = re.compile(r"[（(][^（()）]*[)）]\s*$")

_CACHE: Dict[str, Optional[Dict[str, Any]]] = {}


def parse_member(member: object) -> tuple[str, str, str]:
    """成员（字符串或 dict）→ (名称, 6 位代码, 备注)。"""
    if isinstance(member, dict):
        name = str(member.get("name") or "").strip()
        code = str(member.get("code") or "").strip()
        code = re.sub(r"\D", "", code)[:6]
        return name, code, ""
    raw = str(member or "").strip()
    hit = _MEMBER_RE.match(raw)
    if not hit:
        code = re.search(r"\d{6}", raw)
        return raw, code.group(0) if code else "", ""
    name = hit.group(1).strip()
    code = hit.group(2)
    tail = raw[hit.end():].strip()
    note = tail.strip("（）() ") if tail else ""
    return name, code, note


def _fetch_text(url: str) -> Optional[str]:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read().decode("gbk", "replace")
    except Exception:  # noqa: BLE001 - 取不到标「—」
        return None


def _fetch_text_utf8(url: str) -> Optional[str]:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - 取不到标「—」
        return None


def _parse_kline(text: Optional[str], today: str = "") -> Optional[Dict[str, Any]]:
    if not text:
        return None
    m = re.search(r'"data":"([^"]*)"', text)
    if not m:
        return None
    bars: List[tuple] = []
    for part in m.group(1).split(";"):
        f = part.split(",")
        if len(f) < 5 or len(f[0]) != 8 or not f[0].isdigit():
            continue
        try:
            bars.append((f[0], float(f[2]), float(f[3]), float(f[4])))
        except (TypeError, ValueError):
            continue
    if today:
        bars = [b for b in bars if b[0] < today]
    if len(bars) < 2:
        return None
    out: Dict[str, Any] = {}
    y_close = bars[-1][3]
    prev_close = bars[-2][3]
    if prev_close > 0:
        out["y_pct"] = round((y_close / prev_close - 1) * 100, 2)
    if len(bars) >= 61 and bars[-61][3] > 0:
        out["gain60"] = round((y_close / bars[-61][3] - 1) * 100, 2)
    window = bars[-60:]
    if len(window) >= 20:
        high60 = max(b[1] for b in window)
        if high60 > 0:
            if y_close >= high60:
                out["new_high60"] = True
                out["high60_dist"] = 0.0
            else:
                out["new_high60"] = False
                out["high60_dist"] = round((y_close / high60 - 1) * 100, 2)
    return out or None


def fetch_kline_metrics(code: str, today: str = "") -> Optional[Dict[str, Any]]:
    if not code:
        return None
    key = f"{code}:{today}"
    if key in _CACHE:
        return _CACHE[key]
    text = _fetch_text(KLINE_URL.format(code=code))
    out = _parse_kline(text, today)
    _CACHE[key] = out
    return out


def fetch_many(codes: Iterable[str], today: str = "") -> Dict[str, Dict[str, Any]]:
    import os
    # 单测环境不发外网请求，保证用例确定、不拖慢；真跑（Actions/本地出报）默认开启。
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("HORIZON_STOCK_METRICS_FORCE"):
        return {}
    uniq = [c for c in dict.fromkeys(c for c in codes if c)][:MAX_STOCKS]
    if not uniq:
        return {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        results = list(pool.map(lambda c: (c, fetch_kline_metrics(c, today)), uniq))
    return {c: r for c, r in results if r}


def _parse_quote_pct(text: Optional[str]) -> Optional[float]:
    """同花顺 realhead：字段 199112 为当日涨跌幅（%）。"""
    if not text:
        return None
    m = re.search(r'"199112"\s*:\s*"([^"]*)"', text)
    if not m:
        return None
    try:
        return round(float(m.group(1)), 2)
    except (TypeError, ValueError):
        return None


def fetch_quote_pct(code: str) -> Optional[float]:
    if not code:
        return None
    key = f"quote:{code}"
    if key in _CACHE:
        return _CACHE[key]
    text = _fetch_text_utf8(QUOTE_URL.format(code=code))
    out = _parse_quote_pct(text)
    _CACHE[key] = out
    return out


def fetch_quote_many(codes: Iterable[str], today: str = "") -> Dict[str, Dict[str, Any]]:
    """按代码取同花顺实时涨跌幅，只给早报关联个股用（每只一次 GET）。

    09:50 开盘窗口读取，口径同开盘块 09:45 快照；单测环境不发外网请求。
    """
    import os
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("HORIZON_STOCK_METRICS_FORCE"):
        return {}
    uniq = [c for c in dict.fromkeys(c for c in codes if c)][:MAX_STOCKS]
    if not uniq:
        return {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        results = list(pool.map(lambda c: (c, fetch_quote_pct(c)), uniq))
    return {c: {"pct": pct} for c, pct in results if pct is not None}


def save_opening_quotes(root: str, today: str, fetched: Dict[str, Dict[str, Any]]) -> None:
    """把新取的个股涨跌幅合并进 opening/<today>.json 的 stock_quotes。

    只补不覆盖已有值；失败只留 WARNING，不影响出报。
    """
    if not fetched:
        return
    path = Path(root) / "opening" / f"{today}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return
        quotes = doc.get("stock_quotes") if isinstance(doc.get("stock_quotes"), dict) else {}
        quotes.update(fetched)
        doc["stock_quotes"] = quotes
        doc["stock_quotes_at"] = datetime.now(CST).isoformat(timespec="seconds")
        doc["stock_quotes_source"] = "同花顺 realhead 实时快照（09:50 读取，口径同 09:45）"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError) as exc:
        logger.warning("Opening stock_quotes write failed: %s", exc)


def ensure_opening_quotes(root: str, today: str, codes: Iterable[str]) -> Dict[str, Any]:
    """先读 opening 快照；缺的代码补抓同花顺实时涨跌幅并写回。"""
    quotes = load_opening_quotes(root, today)
    missing = [c for c in dict.fromkeys(codes) if c and c not in quotes]
    if not missing:
        return quotes
    fetched = fetch_quote_many(missing, today)
    if len(fetched) < len(missing):
        logger.warning("Opening stock_quotes partial: %s/%s", len(fetched), len(missing))
    if fetched:
        quotes = {**quotes, **fetched}
        save_opening_quotes(root, today, fetched)
    return quotes


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def load_opening_quotes(root: str, today: str) -> Dict[str, Any]:
    """09:50 开盘窗口落盘的个股快照 {6位代码: pct}；未落盘返回空表。"""
    doc = _load_json(Path(root) / "opening" / f"{today}.json")
    quotes = doc.get("stock_quotes")
    return quotes if isinstance(quotes, dict) else {}


def load_stock_flow(root: str, yday: str) -> Dict[str, Any]:
    """盘后落盘的同花顺个股资金流 {6位代码: {y_net, d5_net}}；未落盘返回空表。"""
    if len(yday) == 8:
        yday = f"{yday[:4]}-{yday[4:6]}-{yday[6:]}"
    doc = _load_json(Path(root) / "stock_flow" / f"{yday}.json")
    rows = doc.get("stocks") if isinstance(doc.get("stocks"), dict) else {}
    return rows
