"""美股异动：市值自动池 ∪ 手工精选池，加一张能改的映射表。

这块原来完全由连板网早盘页决定：它挑哪六只、归到哪个题材，我们就印哪六只。
2026-12-08 它改版丢了映射里的热度，就是一个现成的教训——别人的黑盒，
它一改我们就只能干看着。

池子由两部分合并，去重：

- **自动池**：新浪美股列表按市值降序翻页取前 UNIVERSE_SIZE 只。它会自己跟随
  市场——新公司市值够大就进来了，老公司掉出去就走了，不用人工维护。
  代码表缓存 UNIVERSE_TTL_DAYS 天，因为市值排名不会天天大改。
- **手工池**（CURATED）：费城半导体、半导体 ETF、热门中概这些市值不够大、
  但对 A 股映射意义大的票。全市场按市值排是进不来的，必须写死。

口径：|涨跌幅| ≥ MIN_ABS_PCT 算异动，按绝对值降序取前 TOP_N 只。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

SINA_URL = "https://hq.sinajs.cn/list="
LIST_URL = (
    "https://stock.finance.sina.com.cn/usstock/api/jsonp_v2.php/x/"
    "US_CategoryService.getList?page={page}&num=20&sort=mktcap&asc=0&market=&id="
)
TIMEOUT_SECONDS = 15.0
HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
}

ROOT = Path(__file__).resolve().parents[2]
MAP_PATH = ROOT / "data" / "us_movers_map.json"
UNIVERSE_PATH = ROOT / "data" / "us_movers_universe.json"

# 异动门槛与条数：门槛低了整屏都是不动的票，高了又会漏掉真正带动 A 股的那几只。
MIN_ABS_PCT = 3.0
TOP_N = 8

# 自动池取市值前多少只。每页固定 20 条，300 只需要翻 15 页。
UNIVERSE_SIZE = 300
# 代码表多久重建一次。市值排名不会天天大改，一周足够。
UNIVERSE_TTL_DAYS = 7

CST = timezone(timedelta(hours=8))

# 手工池：市值不够大、但对 A 股映射意义大的票。
# 费城半导体与半导体 ETF、热门中概、以及几个常被拿来对标 A 股的小盘概念股。
CURATED: Tuple[str, ...] = (
    # 半导体链
    "nvda", "amd", "avgo", "intc", "mu", "sndk", "wdc", "stx",
    "tsm", "asml", "amat", "lrcx", "klac", "qcom", "txn", "arm",
    "mrvl", "nxpi", "adi", "on", "crdo", "alab", "anet", "fn", "cohr",
    # 算力硬件
    "vrt", "smci", "dell", "soxl", "soxs",
    # 大科技
    "msft", "aapl", "goog", "amzn", "meta", "tsla", "nflx", "orcl",
    "crm", "adbe", "now", "snow", "crwd", "pltr",
    # 数字货币
    "coin", "mstr", "hood",
    # 中概
    "baba", "pdd", "jd", "ntes", "bidu", "tcom", "nio", "xpev", "li",
    # 核电与新能源车
    "oklo", "smr", "lcid", "rivn",
)

_LINE_RE = re.compile(r'var hq_str_gb_(\w+)="([^"]*)";')


def _parse(text: str) -> Dict[str, Dict[str, Any]]:
    """``var hq_str_gb_nvda="英伟达,130.87,-5.72,2026-12-08 13:01:00,..."``"""
    rows: Dict[str, Dict[str, Any]] = {}
    for code, payload in _LINE_RE.findall(text):
        fields = payload.split(",")
        if len(fields) < 4 or not fields[1].strip():
            continue
        try:
            pct = float(fields[2])
        except ValueError:
            continue
        rows[code] = {"name": fields[0].strip(), "pct": pct, "stamp": fields[3].strip()}
    return rows


def _load_map() -> Dict[str, List[str]]:
    """美股代码 → A 股题材名。读不到就返回空表，不编映射。"""
    try:
        doc = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        raw = doc.get("map") or {}
        return {str(k): [str(x) for x in (v or [])] for k, v in raw.items()}
    except FileNotFoundError:
        logger.warning("US movers map missing at %s; printing movers without themes", MAP_PATH)
        return {}
    except Exception as exc:  # noqa: BLE001 - 映射表坏了不能拖停出报
        logger.warning("US movers map unreadable (%s): %s", MAP_PATH, exc)
        return {}


def _read_universe() -> Optional[Dict[str, Any]]:
    try:
        return json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning("US movers universe unreadable (%s): %s", UNIVERSE_PATH, exc)
        return None


def _universe_fresh(doc: Optional[Dict[str, Any]]) -> bool:
    if not doc or not doc.get("codes"):
        return False
    try:
        built = datetime.strptime(str(doc.get("built_at") or ""), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    age = (datetime.now(CST).date() - built).days
    return 0 <= age <= UNIVERSE_TTL_DAYS


def _write_universe(codes: List[str]) -> None:
    try:
        UNIVERSE_PATH.parent.mkdir(parents=True, exist_ok=True)
        UNIVERSE_PATH.write_text(
            json.dumps(
                {
                    "built_at": datetime.now(CST).strftime("%Y-%m-%d"),
                    "source": "sina us stock list, sorted by market cap",
                    "count": len(codes),
                    "codes": codes,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001 - 缓存写不了就用内存里的
        logger.warning("US movers universe not saved (%s): %s", UNIVERSE_PATH, exc)


async def _fetch_universe(client: httpx.AsyncClient) -> List[str]:
    """市值降序翻页取代码。任一项失败就停，返回已拿到的部分。"""
    codes: List[str] = []
    seen = set()
    pages = (UNIVERSE_SIZE + 19) // 20
    for page in range(1, pages + 1):
        try:
            response = await client.get(LIST_URL.format(page=page), headers=HEADERS)
            response.raise_for_status()
            body = response.text
            match = re.search(r"x\((.*)\);?\s*$", body, re.S)
            if not match:
                break
            rows = json.loads(match.group(1)).get("data") or []
        except Exception as exc:  # noqa: BLE001 - 少几页也能用
            logger.warning("US movers universe page %d failed: %s", page, exc)
            break
        if not rows:
            break
        for row in rows:
            code = str(row.get("symbol") or "").strip().lower()
            if code and code not in seen:
                seen.add(code)
                codes.append(code)
        await asyncio.sleep(0.15)  # 别把列表接口打烦了
    return codes


async def load_universe(client: httpx.AsyncClient) -> List[str]:
    """自动池 ∪ 手工池。自动池优先用缓存，过期了才重建。"""
    doc = _read_universe()
    if _universe_fresh(doc):
        auto = [str(c) for c in doc.get("codes") or []]
    else:
        auto = await _fetch_universe(client)
        if auto:
            _write_universe(auto)
        elif doc and doc.get("codes"):
            # 重建失败但有旧表：用旧的，总比只剩手工池强
            logger.warning("US movers universe rebuild failed; using the cached %d codes", len(doc["codes"]))
            auto = [str(c) for c in doc["codes"]]
        else:
            logger.warning("US movers universe empty; falling back to the curated list only")
    merged: List[str] = []
    seen = set()
    for code in list(auto) + list(CURATED):
        if code and code not in seen:
            seen.add(code)
            merged.append(code)
    return merged


def rank_movers(rows: Dict[str, Dict[str, Any]], mapping: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """按 |涨跌幅| 取前 TOP_N，接上映射。纯函数，方便单测。"""
    picked = [
        (code, row)
        for code, row in rows.items()
        if abs(float(row.get("pct") or 0.0)) >= MIN_ABS_PCT
    ]
    picked.sort(key=lambda item: abs(float(item[1]["pct"])), reverse=True)
    out: List[Dict[str, Any]] = []
    for code, row in picked[:TOP_N]:
        out.append(
            {
                "us": str(row.get("name") or code),
                "pct": float(row["pct"]),
                "themes": [{"name": name, "rank": 0} for name in mapping.get(code, [])],
            }
        )
    return out


async def fetch_us_movers() -> Optional[List[Dict[str, Any]]]:
    """一次 GET 拿全池子；失败返回 None，让调用方回退到旧来源。"""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
            codes = await load_universe(client)
            if not codes:
                logger.warning("US movers: no codes to quote")
                return None
            # 新浪一次能接四五百个代码；池子更大时按批切
            rows: Dict[str, Dict[str, Any]] = {}
            for start in range(0, len(codes), 400):
                batch = codes[start:start + 400]
                response = await client.get(
                    SINA_URL + ",".join("gb_" + code for code in batch), headers=HEADERS
                )
                response.raise_for_status()
                rows.update(_parse(response.content.decode("gbk", "replace")))
    except Exception as exc:  # noqa: BLE001 - 这块是背景，不能拖停出报
        logger.warning("US movers unavailable: %s", exc)
        return None
    if not rows:
        logger.warning("US movers parsed empty")
        return None

    mapping = _load_map()
    movers = rank_movers(rows, mapping)
    unmapped = [code for code, row in rows.items() if code not in mapping]
    logger.warning(
        "US movers: %d quoted, %d past the %.1f%% gate",
        len(rows),
        len(movers),
        MIN_ABS_PCT,
    )
    if movers and unmapped:
        missing = [m["us"] for m in movers if not m["themes"]]
        if missing:
            logger.warning("US movers without a theme: %s", "、".join(missing))
    return movers or None
