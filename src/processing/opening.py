"""The first ten minutes: sealed, broken, and how that compares with yesterday.

The digest is triggered at 09:35 but this block describes the tape at 09:45, so
the ten minutes in between are spent on the news rather than on idling:
the fetch is scheduled as a task that sleeps until 09:45 and the rest of the run
proceeds alongside it. Nothing downstream waits for it until the summary is
actually assembled, which is half an hour later.

Three things are reported and two compared:

* which industries are moving (同花顺's industry table, one GET for all of them);
* how many names sealed the limit in the first ten minutes;
* how many broke;
* the same two counts for the previous trading day.

The comparison reads its own archive first. Every run writes its snapshot to
``data/opening/YYYYMMDD.json``, and the next run compares against the newest
file older than today. That keeps both sides of the comparison produced by the
same code at the same hour, which no third-party history can promise. 东方财富's
dated pools are still read when the archive has nothing — the first day, or a
gap — so the block is never blank for want of a baseline.

The archive is not trusted blindly. Only mornings whose pool came back write a
file, so a failed read leaves a hole and the newest file can be two trading days
back; its counts would then print under 「上一交易日同期」 as if they were
yesterday's. 2026-11-25 is that case: the 09:45 read timed out, nothing was
written, and 11-26 would have compared against 11-24. The dated pools answer
"which day was the last trading day" directly, so the archive is checked against
them, and a mismatch drops the comparison instead of printing it.

Two details decide whether the comparison means anything. ``fbt``, the time a
name first sealed, does not change after the fact, so counting either side by
``fbt <= 09:45:00`` measures the same window. And a name that sealed at 09:31
and broke at 10:00 sits in the 炸板池 rather than the 涨停池, so both pools are
read — otherwise the count would quietly drop whenever an early seal failed.

Nothing here is required by the digest. Every source is wrapped: a failed request
drops the block and leaves the rest of the brief alone.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from .market_calendar import known as _calendar_closed

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 20.0
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
}
EM_HEADERS = {**HEADERS, "Referer": "https://quote.eastmoney.com/"}
THS_URL = "https://q.10jqka.com.cn/thshy/"
EM_ZT_URL = "https://push2ex.eastmoney.com/getTopicZTPool"
EM_ZB_URL = "https://push2ex.eastmoney.com/getTopicZBPool"
EM_UT = "7eea3edcaed734bea9cbfc24409ed989"
# 同花顺的涨停池与炸板池，按日期取，历史日真的回历史。东财那个接口的 date
# 参数已经失效（2026-11-30 实测：请求 11-27／11-28／11-30，qdate 全返回 11-30），
# 所以归档缺某一天时，能补的只剩这一条路。
THS_ZT_URL = "https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool"
THS_ZB_URL = "https://data.10jqka.com.cn/dataapi/limit_up/open_limit_pool"
THS_FIELDS = (
    "199112,10,9001,330323,330324,330325,9002,330329,"
    "133971,133970,1968584,3475914,9003,9004"
)
# 这个接口单页上限 200，多一页都不收（"limitmust be less than or equal to 200"）。
THS_PAGE_SIZE = 200
THS_MAX_PAGES = 10
# 同花顺概念资金流（全量 387 个，服务端渲染 GBK 表格，每页 50 个）与涨停家数前 20 板块。
# 2026-12-21 早报「早盘观察」用：09:45 取一次概念板块涨幅/资金净额/涨停数，落进开盘快照。
THS_GNZJL_URL = (
    "https://data.10jqka.com.cn/funds/gnzjl/field/tradezdf/order/desc/page/{page}/"
)
THS_GNZJL_PAGES = 9
THS_BLOCK_TOP_URL = (
    "https://data.10jqka.com.cn/dataapi/limit_up/block_top"
    "?filter=HS,GEM2STAR&date={date}"
)
THS_BLOCK_TOP_REFERER = "https://data.10jqka.com.cn/datacenterph/limitup/limtupInfo.html"

CST = timezone(timedelta(hours=8))
# The cut, in HHMMSS. The digest now fires at 09:35 and this block reads 09:45,
# so a name whose first seal lands at or before 09:45:00 belongs to the window
# being described; anything later happened after this snapshot was taken.
CUT = 94500
CUT_LABEL = "09:45"
# 2026-12-21 用户要求：取数时间留出余量，09:45 口径不变，09:50 再去读。
# 涨停池/炸板池按 fbt <= 09:45:00 固定截断，晚 5 分钟读仍是同一批；
# 同花顺概念板块是实时读数，09:50 的读数落在既有 15 分钟容差内。
READ_AT = (9, 50)
# 09:30:00 — sealed before this means the auction did it, which reads differently
# from a name that sealed on the first few ticks.
AUCTION = 93000
# A long weekend is the widest gap worth comparing across.
LOOKBACK_DAYS = 5
# 日历回看要跨得过最长的一段休市。春节 2026-02-15（周日）到 02-23（周一）
# 连休 9 天，加上前面的 02-14 周六是 10 天，5 天回看会直接落进假期里，
# 把 02-23 当成上一交易日。15 天覆盖春节、国庆两段长假并留出余量。
PREV_LOOKBACK_DAYS = 15
TOP_BOARDS = 5
POOL_PAGE = 400
# Where each run leaves its snapshot for the next one. Restored by the workflow's
# cache step; absent on the first run, which is why the archive is not the only
# way to a baseline.
STORE = Path("data/opening")
# 同花顺回填的落盘缓存，放在存档目录下的子目录里：`load_previous` 只扫存档
# 目录这一层的 `*.json`，子目录不会被当成快照读进来；而 workflow 恢复、
# `git add` 的都是 `data/opening` 整个目录，子目录自然跟着走。
# 一个缺失日期每重跑一次就要多 2 次请求（涨停池 + 炸板池，分页时更多），
# 历史日的池子不会变，所以缓存不设过期。
BACKFILL_DIR = "backfill"
# A wait longer than this means the clock is not where it should be; take the
# reading rather than stall the run. The trigger is 09:35 and this block reads
# 09:45, so the cap has to cover 10 minutes of waiting — 1800s was sized for an
# earlier 09:02 trigger and would have skipped the wait entirely, printing the
# auction window as if it were the first ten minutes.
MAX_WAIT_SECONDS = 3600
# GitHub's scheduler routinely starts a run 30-60 minutes late (2026-11-24: asked
# for 01:35Z, started 02:35Z). The pool counts survive that — ``fbt`` is a fixed
# timestamp, so ``fbt <= 09:45`` still means the same thing at 10:35 — but the
# industry table is a live snapshot: printing a 10:35 move under a "（09:45）"
# heading is the kind of quiet lie this block must not tell. Past this much
# lateness the board line is dropped and the counts print alone.
LATE_BOARDS_SECONDS = 900
# 09:45 那一次读数是整块的地基，而涨停池和炸板池各只发一次请求：一次瞬时超时
# 就把整块打掉（2026-11-25 两个池子同时 20s 超时，页面少了一整节）。重试不会
# 改变口径 —— ``_counts()`` 判的是 ``fbt <= 09:45:00`` 这个固定时间戳，晚十几秒
# 再读，09:45 之前封板的还是同一批。实时性敏感的只有同花顺板块表，它另有
# ``LATE_BOARDS_SECONDS`` 保护。所以只补池子，间隔也压在一分钟内。
POOL_RETRIES = 3
POOL_RETRY_DELAYS = (5.0, 10.0)


def _fbt(row: Dict[str, Any]) -> Optional[int]:
    value = row.get("fbt")
    return value if isinstance(value, int) else None


async def _wait_until(hour: int, minute: int) -> float:
    """Sleep to the reading time; return how many seconds late the clock already is.

    The run is triggered well before this on purpose. A positive return means the
    wait happened and the read is on time; a negative one means the target had
    already passed when the run started — GitHub's scheduler can start an hour
    late — and the caller decides which parts of the block still hold at that
    point. WARNING rather than INFO: this is the line that says whether the block
    describes 09:45 or the moment the runner finally woke up.
    """
    now = datetime.now(CST)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    wait = (target - now).total_seconds()
    if 0 < wait <= MAX_WAIT_SECONDS:
        logger.warning("Opening block waits %.0fs for %02d:%02d", wait, hour, minute)
        await asyncio.sleep(wait)
        return 0.0
    if wait > MAX_WAIT_SECONDS:
        logger.warning(
            "Opening block: %02d:%02d is %.0fs away, past the %.0fs cap; reading now",
            hour, minute, wait, MAX_WAIT_SECONDS,
        )
        return 0.0
    return -wait


def _prev_trading_day(date: str, lookback: int = PREV_LOOKBACK_DAYS) -> Optional[str]:
    """上一个交易日，按日历算，不问任何接口。

    东财的 dated pool 曾经是这条比较的地基，但它的 ``date`` 参数已经失效：
    2026-11-30 实测请求 11-27／11-28／11-30 三天，返回的 ``qdate`` 全是 11-30。
    靠它回看历史必然拿到今天的数据，``_pool`` 的 qdate 校验又会把每一天都判成
    「不是这天」——2026-11-30 早报的五天回看全部落空，比较被丢掉就是这个原因。

    周末靠 ``weekday()``，节假日靠 ``data/calendar`` 那张表。两者都不需要联网，
    所以这条路径不会因为一个接口挂了就消失。表里没有的年份只会漏掉临时休市，
    把休市日当成交易日算进来——这种错误只会让基线日期偏一天，不会凭空造数。
    """
    try:
        anchor_day = datetime.strptime(date, "%Y%m%d")
    except ValueError:
        return None
    for step in range(1, lookback + 1):
        cand = anchor_day - timedelta(days=step)
        if cand.weekday() >= 5:
            continue
        stamp = cand.strftime("%Y%m%d")
        if _calendar_closed(stamp):
            continue
        return stamp
    return None


def _store_path(store: Path, date: str) -> Path:
    return Path(store) / f"{date}.json"


def load_previous(date: str, store: Path) -> Optional[Dict[str, Any]]:
    """The newest snapshot older than ``date``.

    Days are compared as ``YYYYMMDD`` strings, which sort correctly and sidestep
    parsing every filename. A missing directory is the first run, not an error.
    """
    directory = Path(store)
    if not directory.is_dir():
        return None
    best: Optional[str] = None
    for path in directory.glob("*.json"):
        stem = path.stem
        if len(stem) == 8 and stem.isdigit() and stem < date:
            if best is None or stem > best:
                best = stem
    if best is None:
        return None
    try:
        payload = json.loads(_store_path(store, best).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - a corrupt file is the same as no file
        logger.warning("Opening archive unreadable (%s): %s", best, exc)
        return None
    today = payload.get("today")
    if not isinstance(today, dict):
        return None
    return {"date": best, **today, "from_archive": True}


def load_archived(store: Path, day: str) -> Optional[Dict[str, Any]]:
    """那一份归档，按日历点名的日期取，不取「最新的那份」。

    ``load_previous`` 取的是「比今天新的最新文件」，这正是 2026-11-30 那次
    比较失效的一半原因：11-28 是周六，却留下了一份带完整涨停池的快照，
    「最新」就指向了它，而真正的上一交易日 11-27 明明也在目录里。
    日历既然已经说出要哪一天，就直接开那一份。
    """
    if not day:
        return None
    path = _store_path(store, day)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - a corrupt file is the same as no file
        logger.warning("Opening archive unreadable (%s): %s", day, exc)
        return None
    today = payload.get("today")
    if not isinstance(today, dict):
        return None
    return {"date": day, **today, "from_archive": True}


def save_snapshot(
    date: str, today: Dict[str, Any], store: Path,
    concepts: Optional[Dict[str, Any]] = None,
) -> None:
    """Write today's counts for the next run to compare against."""
    try:
        directory = Path(store)
        directory.mkdir(parents=True, exist_ok=True)
        document: Dict[str, Any] = {
            "date": date,
            "fetched_at": datetime.now(CST).isoformat(timespec="seconds"),
            "today": today,
        }
        if concepts:
            document["concepts"] = concepts
        _store_path(store, date).write_text(
            json.dumps(document, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001 - an archive miss costs a baseline, not the block
        logger.warning("Opening archive write failed: %s", exc)


async def _get(client: httpx.AsyncClient, url: str, params: Dict[str, str], headers: Dict[str, str]) -> Optional[httpx.Response]:
    try:
        response = await client.get(url, params=params, headers=headers)
        response.raise_for_status()
        return response
    except Exception as exc:  # noqa: BLE001 - a missing source is not an error here
        logger.warning("Opening block source failed (%s): %s", url.rsplit("/", 1)[-1], exc)
        return None


def parse_boards(content: bytes) -> List[Dict[str, str]]:
    """同花顺's industry table, decoded as GBK.

    ``response.text`` guesses the charset and gets this page wrong, so the bytes
    are decoded here. Columns: rank, board, change %, volume, turnover, net
    inflow, advancers, decliners, average price, leading stock, price, change %.
    """
    page = content.decode("gbk", "ignore")
    table = re.search(r'<table class="m-table.*?</table>', page, re.S)
    if not table:
        return []
    out: List[Dict[str, str]] = []
    for row in re.findall(r"<tr>(.*?)</tr>", table.group(0), re.S):
        cells = [
            re.sub(r"<[^>]+>", "", c).replace("&nbsp;", " ").strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        ]
        if len(cells) < 12 or not cells[1]:
            continue
        out.append(
            {
                "board": cells[1],
                "change": cells[2],
                "inflow": cells[5],
                "up": cells[6],
                "down": cells[7],
                "leader": cells[9],
                "leader_change": cells[11],
            }
        )
    return out


async def _pool(
    client: httpx.AsyncClient,
    url: str,
    date: str,
    *,
    retries: int = 1,
) -> Optional[List[Dict[str, Any]]]:
    """One day's pool; ``None`` means the source did not answer.

    ``retries`` is raised only for the 09:45 read. A walk back through the calendar
    keeps the default of one attempt: a missing past day is the normal answer there,
    and retrying it would multiply the cost of every weekend.
    """
    params = {
        "ut": EM_UT,
        "dpt": "wz.ztzt",
        "Pageindex": "0",
        "pagesize": str(POOL_PAGE),
        "sort": "fbt:asc",
        "date": date,
    }
    attempts = max(1, retries)
    for attempt in range(1, attempts + 1):
        response = await _get(client, url, params, EM_HEADERS)
        if response is not None:
            try:
                data = response.json().get("data") or {}
            except Exception:  # noqa: BLE001 - a garbled body is a failed read
                data = {}
            if data:
                # 东财对非交易日不报错：请求周六或周日，它照样回最近交易日的池子，
                # 只在 qdate 里说明这份数据是哪天的。不校验就会把周五的盘当成今天
                # 的开盘印出来（2026-11-28 周六就这样写了一整块，还落了快照）。
                got = str(data.get("qdate") or "")
                if got and got != str(date):
                    logger.warning(
                        "Opening block: asked %s, pool answered %s; no data for the day",
                        date, got,
                    )
                    return None
                return data.get("pool") or []
        if attempt >= attempts:
            return None
        delay = POOL_RETRY_DELAYS[min(attempt - 1, len(POOL_RETRY_DELAYS) - 1)]
        logger.warning(
            "Opening block pool retry in %.0fs (%s, %d/%d)",
            delay, url.rsplit("/", 1)[-1], attempt + 1, attempts,
        )
        await asyncio.sleep(delay)
    return None


def _counts(sealed: List[Dict[str, Any]], broken: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One day's opening window, both pools, cut at ``fbt <= 09:45:00``.

    Sealed and broken do not overlap: a name that sealed and broke back is in the
    sealed pool with ``zbc > 0``, a name still broken is in the broken pool.
    Counting a name that sealed early and later failed needs both.
    """
    sealed_open = [r for r in sealed if (_fbt(r) or 10**9) <= CUT]
    broken_open = [r for r in broken if (_fbt(r) or 10**9) <= CUT]
    auction = [r for r in sealed_open + broken_open if (_fbt(r) or 10**9) < AUCTION]
    # 连板 reads from the sealed pool only: a broken name has no board to stand on.
    heights: Dict[int, int] = {}
    for row in sealed:
        lb = row.get("lbc")
        if isinstance(lb, int) and lb > 0:
            heights[str(lb)] = heights.get(str(lb), 0) + 1
    return {
        "sealed_open": len(sealed_open),
        "broken_open": len(broken_open),
        "auction": len(auction),
        "total_sealed": len(sealed),
        "total_broken": len(broken),
        "heights": heights,
        "max_board": max((int(k) for k in heights), default=0),
        # 09:45 时点封板的全部个股（含首板），供早报「条件检验」判未封板/涨停状态。
        "sealed_open_rows": [
            {"n": r.get("n"), "c": r.get("c"), "lbc": r.get("lbc")}
            for r in sealed_open
            if r.get("n")
        ],
        "top_boards": [
            {"name": r.get("n"), "code": r.get("c"), "lbc": r.get("lbc"), "hybk": r.get("hybk")}
            for r in sorted(
                [x for x in sealed if isinstance(x.get("lbc"), int) and x["lbc"] >= 2],
                key=lambda x: (-(x.get("lbc") or 0), _fbt(x) or 10**9),
            )[:6]
        ],
    }


def _ths_fbt(row: Dict[str, Any]) -> Optional[int]:
    """同花顺的 ``first_limit_up_time`` 是秒级时间戳，换成 HHMMSS 再比。"""
    raw = row.get("first_limit_up_time") or row.get("first_seal_time") or row.get("first_limit_time")
    if not raw:
        return None
    try:
        moment = datetime.fromtimestamp(int(raw), CST)
    except (TypeError, ValueError, OSError):
        return None
    return int(moment.strftime("%H%M%S"))


def _ths_board(row: Dict[str, Any]) -> Optional[int]:
    """``high_days`` 写成「4天3板」或「首板」，取最后那个数。"""
    text = str(row.get("high_days") or "")
    if "首板" in text:
        return 1
    match = re.search(r"(\d+)板", text)
    return int(match.group(1)) if match else None


async def _ths_pool(
    client: httpx.AsyncClient, url: str, date: str
) -> Optional[List[Dict[str, Any]]]:
    """One day's pool from 同花顺; ``None`` means the source did not answer.

    ``date`` is honoured here, unlike 东财's — that is the whole reason this
    exists. Rows are returned as-is; the field names differ from 东财's and are
    translated by the caller.
    """
    rows: List[Dict[str, Any]] = []
    page = 1
    while page <= THS_MAX_PAGES:
        params = {
            "page": str(page),
            "limit": str(THS_PAGE_SIZE),
            "field": THS_FIELDS,
            "filter": "HS,GEM2STAR",
            "order_field": "330324",
            "order_type": "0",
            "date": date,
        }
        response = await _get(client, url, params, HEADERS)
        if response is None:
            return None
        try:
            payload = response.json()
        except Exception:  # noqa: BLE001 - a garbled body is a failed read
            return None
        if payload.get("status_code") != 0:
            logger.warning(
                "Opening block 同花顺 returned %s for %s: %s",
                payload.get("status_code"), date, payload.get("status_msg"),
            )
            return None
        data = payload.get("data") or {}
        info = data.get("info") or []
        total = int((data.get("page") or {}).get("total") or 0)
        rows.extend(info)
        if not info or len(rows) >= total:
            break
        page += 1
    return rows


def _norm_fbt(raw: Any) -> Optional[int]:
    """HH:MM / HHMMSS / 秒级时间戳 → HHMMSS 整数。"""
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = int(raw)
        if val > 1_000_000_000:
            try:
                return int(datetime.fromtimestamp(val, CST).strftime("%H%M%S"))
            except (OSError, ValueError):
                return None
        return val if val >= 10000 else val * 100
    text = str(raw).strip()
    if not text:
        return None
    if text.isdigit():
        return _norm_fbt(int(text))
    parts = text.split(":")
    try:
        h, m = int(parts[0]), int(parts[1])
        sec = int(parts[2]) if len(parts) > 2 else 0
    except (ValueError, IndexError):
        return None
    return h * 10000 + m * 100 + sec


def _ths_finance_pool(kind: str, date: str) -> Optional[List[Dict[str, Any]]]:
    """同花顺 Financial-API 池（A1 主源）→ 内部短字段行。

    日期闸：只接受请求日 == 当日的调用（盘中实时池）；非当日、空集、失败均返回 None，
    由调用方降级到同花顺公开接口，再降级东财。
    """
    from . import ths_finance

    today = datetime.now(CST).strftime("%Y%m%d")
    if str(date) != today:
        logger.warning("Opening block ths_finance %s skipped (date %s != today %s)", kind, date, today)
        return None
    iso = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    try:
        raw = ths_finance.fetch_limit_up_pool(iso) if kind == "zt" else ths_finance.fetch_limit_break_pool(iso)
    except Exception as exc:  # noqa: BLE001 - 主源失败按层级降级
        logger.warning("Opening block ths_finance %s failed: %s", kind, exc)
        return None
    if not raw:
        return None
    out: List[Dict[str, Any]] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        code = str(r.get("c") or r.get("ticker") or r.get("thscode") or "").split(".")[0].strip()
        if not code:
            continue
        if kind == "zt":
            fbt_raw = r.get("fbt")
            lbc = r.get("lbc")
        else:
            fbt_raw = r.get("first_seal_time") or r.get("first_limit_time") or r.get("fbt")
            lbc = None
        out.append({"c": code, "n": r.get("n") or r.get("name") or "", "fbt": _norm_fbt(fbt_raw), "lbc": lbc})
    return out or None


def _public_rows(kind: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同花顺公开 dataapi 池（A1 第二层）→ 内部短字段行。"""
    out: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").split(".")[0].strip()
        if not code:
            continue
        out.append({
            "c": code,
            "n": row.get("name") or "",
            "fbt": _ths_fbt(row),
            "lbc": _ths_board(row) if kind == "zt" else None,
        })
    return out



def _backfill_path(store: Optional[Path], date: str) -> Optional[Path]:
    """回填结果的落盘位置；``store`` 为 None（单次调用、测试）时不落盘。"""
    if store is None:
        return None
    return Path(store) / BACKFILL_DIR / f"{date}.json"


def _load_backfill(path: Optional[Path], date: str) -> Optional[Dict[str, Any]]:
    """读回填缓存；日期对不上、或不是回填口径的一律当没有。

    必须校验 ``backfilled``：存档目录里那份是 09:45 的实时快照，两者口径差
    6–7 只（见 ``_ths_previous``）。拿错了就会把回填的数当成实时快照印出去。
    """
    if path is None or not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get("date") != date:
        return None
    if not payload.get("backfilled"):
        return None
    return payload


def _save_backfill(path: Optional[Path], payload: Dict[str, Any]) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:  # noqa: BLE001 - 写不进去只是多花两次请求
        logger.warning("Opening block backfill cache not written (%s)", exc)


async def _ths_previous(
    client: httpx.AsyncClient, date: str, cache: Optional[Path] = None
) -> Optional[Dict[str, Any]]:
    """上一交易日的数，从同花顺按日期回填。

    口径与 09:45 的实时快照**不完全相同**，这一条必须写在返回里：同花顺按
    「首次封板时间」回填全天，09:45 前封过又打开的票也在里面；09:45 那一刻
    的实时池子里，它们已经打开、不在池中。2026-11-30 实测差 7 只（回填 55，
    实时 48），11-27 差 6 只（35 对 29）。竞价段两边完全一致（19 对 19、
    9 对 9），说明差的不是时区也不是竞价口径，就是「封了又开」这一层。

    所以返回值带 ``backfilled``，渲染时把这三个字印在数字后面，让读者知道
    这个基线是回填的，不是那天的 09:45 快照。

    ``cache`` 给了路径就先读它：同一个缺失日期会在早报、晚报、重跑里被反复
    问到，每次都现抓就是每次都多两次请求，而那一天已经收盘，池子不会再变。
    命中缓存时返回的就是当初那份，``backfilled`` 照样带着，不会冒充快照。
    """
    cached = _load_backfill(cache, date)
    if cached is not None:
        logger.warning(
            "Opening block 同花顺 backfill %s: 命中缓存（sealed_open %s, broken_open %s）",
            date, cached.get("sealed_open"), cached.get("broken_open"),
        )
        return cached
    sealed = await _ths_pool(client, THS_ZT_URL, date)
    if not sealed:
        return None
    broken = await _ths_pool(client, THS_ZB_URL, date) or []
    sealed_rows = [
        {
            "n": row.get("name"),
            "c": row.get("code"),
            "fbt": _ths_fbt(row),
            "lbc": _ths_board(row),
        }
        for row in sealed
    ]
    broken_rows = [
        {"n": row.get("name"), "c": row.get("code"), "fbt": _ths_fbt(row)}
        for row in broken
    ]
    logger.warning(
        "Opening block 同花顺 backfill %s: sealed %d, broken %d",
        date, len(sealed_rows), len(broken_rows),
    )
    payload = {
        "date": date,
        **_counts(sealed_rows, broken_rows),
        "from_archive": False,
        "backfilled": True,
    }
    _save_backfill(cache, payload)
    return payload


async def _previous_day(client: httpx.AsyncClient, date: str) -> Optional[Dict[str, Any]]:
    """Walk back to the last day with a pool; the gap can be a weekend or longer."""
    try:
        anchor = datetime.strptime(date, "%Y%m%d")
    except ValueError:
        return None
    for step in range(1, LOOKBACK_DAYS + 1):
        cand = (anchor - timedelta(days=step)).strftime("%Y%m%d")
        sealed = await _pool(client, EM_ZT_URL, cand)
        if not sealed:
            continue
        broken = await _pool(client, EM_ZB_URL, cand) or []
        return {"date": cand, **_counts(sealed, broken), "from_archive": False}
    return None


async def _verified_previous(
    client: httpx.AsyncClient,
    date: str,
    archived: Optional[Dict[str, Any]],
    store: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """The previous trading day's counts, or ``None`` when that cannot be pinned.

    基线有两条来源，顺序不能反：

    1. 归档。每次运行自己写 ``data/opening/YYYYMMDD.json``，两边出自同一份代码、
       同一个时刻、同一个 ``fbt <= 09:45`` 口径。只要那天的文件在，它就是最可信
       的基线，不需要向任何第三方确认。
    2. 东财的 dated pool。它的 ``date`` 参数已失效（2026-11-30 实测：请求
       11-27／11-28／11-30，``qdate`` 全部返回 11-30），所以这条只在归档缺那
       一天时试一次，且必须与日历算出的上一交易日对得上才用。

    「上一交易日」由 ``_prev_trading_day`` 按日历给出，不看归档里最新的是哪天。
    2026-11-28 是周六，却写了一份带完整涨停池的快照；旧逻辑取「比今天新的最新
    文件」，就会把周六那份当成上一交易日，日期一对不上又把比较丢掉。按日历点名
    之后，周六那份文件既不会被选中，也不会再挡住 11-27 的正确基线。
    """
    expected = _prev_trading_day(date)
    if expected is None:
        logger.warning(
            "Opening block: no trading day found within %d days of %s; "
            "comparison dropped",
            LOOKBACK_DAYS, date,
        )
        return None

    if archived is not None and archived.get("date") == expected:
        return archived

    truth = await _previous_day(client, date)
    if truth is not None and truth.get("date") == expected:
        return truth

    # 归档缺那一天、东财又拿不到历史，就只剩同花顺能按日期回填。它给的是
    # 全天回填口径，比 09:45 实时快照高几口（实测 6–7 只），所以带着
    # backfilled 标记回去，渲染时明写「回填」，不冒充实时。
    backfill = await _ths_previous(
        client, expected, cache=_backfill_path(store, expected)
    )
    if backfill is not None:
        return backfill

    logger.warning(
        "Opening block baseline unavailable: last trading day is %s, archive has %s, "
        "dated pool gave %s; comparison dropped",
        expected,
        (archived or {}).get("date") or "nothing",
        (truth or {}).get("date") or "nothing",
    )
    return None


def _parse_gnzjl_rows(html: str) -> List[Dict[str, Any]]:
    """同花顺概念资金流页：第 2 列板块名、第 4 列涨跌幅、第 9/10 列领涨股与涨幅。

    2026-12-28 决定只采用主力净额、不用资金净额替代：gnzjl 只供涨跌幅与领涨股，
    第 7 列资金净额（含中单小单）不解析、不落盘、不展示。
    """
    out: List[Dict[str, Any]] = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells = [
            re.sub(r"<[^>]+>", "", c).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        ]
        if len(cells) < 7 or not cells[1]:
            continue
        try:
            pct = float(cells[3].rstrip("%"))
        except ValueError:
            continue
        leader = cells[8] if len(cells) > 8 else ""
        leader_change = cells[9] if len(cells) > 9 else ""
        out.append({"n": cells[1], "p": pct, "l": leader, "lc": leader_change})
    return out


async def _ths_concept_flow(client: httpx.AsyncClient) -> List[Dict[str, Any]]:
    """同花顺全量概念资金流（8 页 × 50）。失败返回空表，不挡开盘块。"""

    async def one(page: int) -> List[Dict[str, Any]]:
        try:
            response = await client.get(
                THS_GNZJL_URL.format(page=page),
                headers={**HEADERS, "Referer": "https://data.10jqka.com.cn/funds/gnzjl/"},
            )
            response.raise_for_status()
            return _parse_gnzjl_rows(response.content.decode("gbk", "ignore"))
        except Exception as exc:  # noqa: BLE001 - 概念板块是早盘观察的加分项
            logger.warning("Opening block gnzjl page %s failed: %s", page, exc)
            return []

    # 逐页取：2026-12-21 实测并发 8 页时部分页被源站拦掉（只回 324~371/387），
    # 串行 8 页约 1~2 秒，换完整 387 个板块。中间某页失败就停，已拿到的照用。
    seen: set = set()
    rows: List[Dict[str, Any]] = []
    for page in range(1, THS_GNZJL_PAGES + 1):
        chunk = await one(page)
        # 2026-12-21 回验：第 4 页偶发只回 7/50 行（HTTP 200，非空但截断），
        # 信创/AI智能体/数据要素等热点板块因此拿不到净额、被少算 1 分。
        # 空页或前 7 页不足 40 行都按不完整处理，隔 0.5 秒重试一次；仍短则告警并照用。
        if not chunk or (page <= 7 and len(chunk) < 40):
            await asyncio.sleep(0.5)
            retry = await one(page)
            if retry:
                chunk = retry
        if not chunk:
            if page >= 8:
                break
            continue
        if page <= 7 and len(chunk) < 40:
            logger.warning(
                "Opening block gnzjl page %s short: %s rows (expected 50)",
                page, len(chunk),
            )
        for row in chunk:
            if row["n"] in seen:
                continue
            seen.add(row["n"])
            rows.append(row)
    return rows


async def _ths_block_top(client: httpx.AsyncClient, date: str) -> List[Dict[str, Any]]:
    """同花顺概念板块涨停家数前 20（当日实时）。失败返回空表。"""
    try:
        response = await client.get(
            THS_BLOCK_TOP_URL.format(date=date),
            headers={**HEADERS, "Referer": THS_BLOCK_TOP_REFERER},
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Opening block block_top failed: %s", exc)
        return []
    if payload.get("status_code") != 0:
        logger.warning(
            "Opening block block_top status %s: %s",
            payload.get("status_code"), payload.get("status_msg"),
        )
        return []
    out: List[Dict[str, Any]] = []
    for row in payload.get("data") or []:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        try:
            pct = float(row.get("change"))
        except (TypeError, ValueError):
            continue
        out.append(
            {
                "n": name,
                "p": pct,
                "lu": int(row.get("limit_up_num") or 0),
                "lb": int(row.get("continuous_plate_num") or 0),
            }
        )
    return out






def _main_force_errors(
    mf_concept: Dict[str, Any],
    mf_industry: Dict[str, Any],
    *,
    why: str = "同花顺凭证",
) -> List[str]:
    """主力净额取不到时按概念/行业分别记 errors：留空标源，页面不出资金净额列。"""
    errs: List[str] = []
    if not mf_concept:
        errs.append(
            f"ths main_force_net: {why}概念板块主力净额不可用，main_force_net 留空（页面不出资金净额列）"
        )
    if not mf_industry:
        errs.append(
            f"ths main_force_net: {why}行业板块主力净额不可用，main_force_net 留空（页面不出资金净额列）"
        )
    return errs


def _member_table() -> Dict[str, Any]:
    """data/ths_concept_members.json 的 concepts 段（概念→成员）。取不到返回空表。"""
    try:
        raw = json.loads(Path("data/ths_concept_members.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    concepts = raw.get("concepts") if isinstance(raw, dict) else None
    return concepts if isinstance(concepts, dict) else {}


def _full_concepts(
    concept_rows: List[Dict[str, Any]],
    top_rows: List[Dict[str, Any]],
    sealed_rows: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """2026-12-22 审计 P0：09:50 全量概念快照，每个概念一行、带来源与时点。

    涨幅/净额取 gnzjl 全量（367 个）；涨停数/连板数：block_top 前 20 优先（source=block_top），
    其余用 09:45 封板名单 ∩ 当日概念成员表本地计数（source=members）；没有成员表则
    lu=None、source=missing，不补 0。
    """
    members = _member_table()
    top = {str(t.get("n")): t for t in (top_rows or []) if isinstance(t, dict) and t.get("n")}
    sealed: Dict[str, int] = {}
    for r in sealed_rows or []:
        if not isinstance(r, dict):
            continue
        code = str(r.get("c") or "").split(".")[0].strip()
        if code:
            try:
                sealed[code] = int(r.get("lbc") or 1)
            except (TypeError, ValueError):
                sealed[code] = 1
    out: List[Dict[str, Any]] = []
    for row in concept_rows or []:
        name = str(row.get("n") or "")
        if not name:
            continue
        item = {
            "n": name, "p": row.get("p"),
            "main_force_net": row.get("main_force_net"),
            "main_force_net_5d": row.get("main_force_net_5d"),
            "l": row.get("l"), "lc": row.get("lc"),
        }
        if row.get("kind"):
            item["kind"] = row.get("kind")
        if name in top:
            item["lu"] = int(top[name].get("lu") or 0)
            item["lb"] = int(top[name].get("lb") or 0)
            item["lu_source"] = "block_top"
        elif name in members and isinstance(members[name], dict):
            hit = []
            for m in members[name].get("members") or []:
                if isinstance(m, dict):
                    code = str(m.get("code") or "").split(".")[0].strip()
                    if code in sealed:
                        hit.append(sealed[code])
            item["lu"] = len(hit)
            item["lb"] = sum(1 for x in hit if x >= 2)
            item["lu_source"] = "members" if sealed else "missing"
            if not sealed:
                item["lu"] = None
                item["lb"] = None
        else:
            item["lu"] = None
            item["lb"] = None
            item["lu_source"] = "missing"
        out.append(item)
    # 2026-12-23：block_top 前 20 里有概念不在 gnzjl 概念表（12-23 低空经济、数字经济、
    # 芯片概念 3/20），原来会漏出 all。这里补行：涨幅取 top，主力净额取 top，资金净额不采用，
    # 涨停/连板取 top（source=block_top），不补 0。
    seen = {x["n"] for x in out}
    for name, t in top.items():
        if name in seen:
            continue
        out.append({
            "n": name,
            "p": t.get("p"),
            "main_force_net": t.get("main_force_net"),
            "main_force_net_5d": t.get("main_force_net_5d"),
            "l": "",
            "lc": "",
            "lu": int(t.get("lu") or 0),
            "lb": int(t.get("lb") or 0),
            "lu_source": "block_top",
        })
    return out


def _sealed_with_concepts(rows: Optional[List[Dict[str, Any]]]) -> None:
    """给 09:45 封板股逐只补所属同花顺概念（来自当日成员表），供回验留存率与重叠度。"""
    members = _member_table()
    by_code: Dict[str, List[str]] = {}
    for name, entry in members.items():
        if not isinstance(entry, dict):
            continue
        for m in entry.get("members") or []:
            if isinstance(m, dict):
                code = str(m.get("code") or "").split(".")[0].strip()
                if code:
                    by_code.setdefault(code, []).append(str(name))
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        code = str(r.get("c") or "").split(".")[0].strip()
        r["concepts"] = by_code.get(code, [])


async def fetch_opening(
    date: str,
    *,
    at: Optional[tuple[int, int]] = None,
    store: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """One run, a handful of GETs. Returns ``None`` when nothing usable came back.

    ``date`` is YYYYMMDD in Beijing time. ``at`` delays the read to a fixed clock
    time — the digest fires at 09:35, the block describes 09:45 and reads at 09:50
    (``READ_AT``) to leave margin for data publication. ``store``
    enables the archive: yesterday comes from the newest file, and today's counts
    are written back for tomorrow. A weekend or holiday returns no pool, which is
    not a failure: the block simply does not print.
    """
    late = 0.0
    if at is not None:
        late = await _wait_until(*at)
    # 09:45 之后才读到的池子与板块都是实时快照，不能写成 09:45 口径。
    # 2026-12-17 11:32 手动重跑就是这样把 24/6 覆盖成 17/13，晚间又经缓存
    # 恢复进页面；超过 15 分钟直接整段丢弃，既不落盘也不冒充 09:45。
    # 2026-12-21 起定时取数放到 09:50（READ_AT），09:45~09:50 这 5 分钟余量
    # 在 15 分钟容差之内，不改变 09:45 口径。
    if late > LATE_BOARDS_SECONDS:
        logger.warning(
            "Opening block read %.0fs after %s; live snapshot, block dropped",
            late, CUT_LABEL,
        )
        return None
    started = datetime.now()
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
        boards_task = _get(client, THS_URL, {}, HEADERS)
        async def _sealed_task():
            rows = await asyncio.to_thread(_ths_finance_pool, "zt", date)
            if rows:
                return rows, "ths_finance"
            pub = await _ths_pool(client, THS_ZT_URL, date)
            if pub:
                return _public_rows("zt", pub), "ths_public"
            rows = await _pool(client, EM_ZT_URL, date, retries=POOL_RETRIES)
            return rows, ("eastmoney" if rows is not None else "none")

        async def _broken_task():
            rows = await asyncio.to_thread(_ths_finance_pool, "zb", date)
            if rows:
                return rows, "ths_finance"
            pub = await _ths_pool(client, THS_ZB_URL, date)
            if pub:
                return _public_rows("zb", pub), "ths_public"
            rows = await _pool(client, EM_ZB_URL, date, retries=POOL_RETRIES)
            return rows, ("eastmoney" if rows is not None else "none")

        sealed_task = _sealed_task()
        broken_task = _broken_task()
        # 概念板块与涨停数只在开市且有涨停池时才有意义；先并行取，后面按 today 决定用不用。
        concepts_task = _ths_concept_flow(client)
        top_task = _ths_block_top(client, date)
        # 2026-12-29 A5（用户同意）：主力净额退出开盘块同步等待，不再等 thsdk 凭证板块接口。
        boards_resp, (sealed, sealed_source), (broken, broken_source), concept_rows, top_rows = await asyncio.gather(
            boards_task, sealed_task, broken_task, concepts_task, top_task
        )
        today = _counts(sealed or [], broken or []) if sealed else None
        # 炸板池没通时 ``_counts`` 会算出 0，再配上同比就成了「炸板 0 只，-13」
        # 这种假话。把未知写成 None，让 render_block 整行不印。
        if today is not None and broken is None:
            today["broken_open"] = None
        expected = _prev_trading_day(date)
        prev = await _verified_previous(
            client,
            date,
            load_archived(store, expected) if (store and expected) else None,
            store=store,
        )

    boards = parse_boards(boards_resp.content) if boards_resp is not None else []
    if today is None and not boards:
        logger.warning("Opening block unavailable: no pool and no boards")
        return None

    # 2026-12-31：早报板块主力净额改用前日落盘 data/board_flow/<前交易日>.json 自算，
    # 不再实时调用同花顺：main_force_net = 前日主力净额，main_force_net_5d = 前5日主力净额。
    prev_iso = (
        f"{expected[:4]}-{expected[4:6]}-{expected[6:]}" if expected and len(expected) == 8 else ""
    )
    mf_doc: Optional[Dict[str, Any]] = None
    if prev_iso:
        try:
            from .ths_stock_metrics import load_board_flow_doc as _load_board_flow
            mf_doc = _load_board_flow("data", prev_iso)
        except Exception as exc:  # noqa: BLE001 - 落盘读不到按留空处理，不挡早报
            logger.warning("Opening board main_force load failed: %s", exc)
    mf_concept = (mf_doc or {}).get("concept") or {}
    mf_industry = (mf_doc or {}).get("industry") or {}
    if not (mf_concept or mf_industry):
        mf_why = f"前日落盘 data/board_flow/{prev_iso or '缺失'}.json 未取到，"
        logger.warning(
            "Opening main_force unavailable: 前日落盘 data/board_flow/%s.json 未取到，"
            "main_force_net 留空标源，页面不出资金净额列",
            prev_iso or "缺失",
        )
    else:
        mf_why = f"前日落盘 data/board_flow/{prev_iso}.json 缺少"
    mf_errors = _main_force_errors(mf_concept, mf_industry, why=mf_why)
    try:
        from .ths_stock_metrics import board_flow_metrics as _board_flow_metrics
    except Exception:  # noqa: BLE001
        def _board_flow_metrics(doc, nm):
            return {"main_force_net": None, "main_force_net_5d": None, "board": ""}
    for _rows in (concept_rows or [], top_rows or []):
        for r in _rows:
            m = _board_flow_metrics(mf_doc, str(r.get("n") or ""))
            r["main_force_net"] = m["main_force_net"]
            r["main_force_net_5d"] = m["main_force_net_5d"]
    concepts_doc: Optional[Dict[str, Any]] = None
    if today and (concept_rows or top_rows):
        concepts_doc = {
            "window": CUT_LABEL,
            "source": "同花顺概念资金流 + 概念板块涨停家数",
            "main_force_source": (
                f"前日落盘 data/board_flow/{prev_iso}.json（同花顺主力口径）："
                "main_force_net=前日主力净额，main_force_net_5d=前5日主力净额"
            ),
            "main_force_date": prev_iso,
            "errors": list(mf_errors),
            "boards": concept_rows,
            "top": top_rows,
        }
        # 2026-12-22 审计 P0：09:50 全量概念快照 + 封板股概念归属，次日可复算任意概念分数。
        try:
            sealed_rows = (today or {}).get("sealed_open_rows") or []
            _sealed_with_concepts(sealed_rows)
            concepts_doc["all"] = _full_concepts(concept_rows or [], top_rows or [], sealed_rows)
            concepts_doc["built_at"] = datetime.now(CST).isoformat(timespec="seconds")
            concepts_doc["lu_sources"] = {
                "block_top": "同花顺概念板块涨停家数前 20（实时）",
                "members": "09:45 封板名单 ∩ data/ths_concept_members.json 本地计数",
                "missing": "无成员表，未取到（不补 0）",
            }
        except Exception as exc:  # noqa: BLE001 - 留痕失败不挡早报
            logger.warning("Opening full concepts snapshot skipped: %s", exc)

    if today:
        today["sources"] = {"sealed": sealed_source, "broken": broken_source}
    if today and store:
        save_snapshot(date, today, store, concepts=concepts_doc)

    # 审计 12-22 第 3 条：日志要能直接读出开盘块何时读、何时落盘（落盘时刻已有
    # 工作流里的 Copied ZH summary to GitHub Pages 一行），验收不再靠推算。
    logger.warning(
        "Opening block read at %s (Beijing)",
        datetime.now(CST).strftime("%H:%M:%S"),
    )

    result = {
        "concepts": concepts_doc,
        "boards": boards[:TOP_BOARDS],
        "board_count": len(boards),
        "today": today,
        "prev": prev,
        "window": CUT_LABEL,
        "late": round(late, 1),
        "elapsed": round((datetime.now() - started).total_seconds(), 2),
        "errors": list(mf_errors),
        "sources": {
            "boards": bool(boards),
            "pool": sealed is not None,
            "broken": broken is not None,
            "sealed_source": sealed_source,
            "broken_source": broken_source,
            "prev": prev is not None,
        },
    }
    logger.warning(
        "Opening block: boards=%s pool=%s broken=%s prev=%s prev_from=%s today_sealed_open=%s late=%ss elapsed=%ss",
        bool(boards),
        sealed is not None,
        broken is not None,
        prev is not None,
        ("archive" if (prev or {}).get("from_archive") else "eastmoney") if prev else "none",
        (today or {}).get("sealed_open"),
        result["late"],
        result["elapsed"],
    )
    return result


def _delta(today: Optional[int], prev: Optional[int]) -> str:
    """与前值的差，写成「多 5 只／少 3 只」，不写「+5」。

    这三个字夹在两句数字中间（「上一交易日同期 24 只，+5」），读者得自己判断
    是比谁多、多的是什么单位；写成「多 5 只」就不用回头找主语。
    """
    if today is None or prev is None:
        return ""
    diff = today - prev
    if diff == 0:
        return "持平"
    return f"多 {diff} 只" if diff > 0 else f"少 {-diff} 只"


def render_block(data: Optional[Dict[str, Any]], labels: Optional[Dict[str, str]] = None) -> str:
    """A list, not a table: Server酱's desp drops tables into a wall of pipes."""
    if not data:
        return ""
    labels = labels or {}
    title = labels.get("opening_title") or "开盘异动"
    today = data.get("today") or {}
    prev = data.get("prev") or {}
    boards = data.get("boards") or []
    # 当日涨停池为空说明今天不是交易日，或者池子这个源没通。两种情况下都不能
    # 只印板块：同花顺在周末仍挂着上一交易日的收盘榜，配上「09:45」就是把周五
    # 的收盘当成今天的开盘。宁缺不错。
    if not today:
        return ""

    lines = [f"### {title}（{data.get('window') or CUT_LABEL}）", ""]
    if boards:
        parts = []
        for b in boards:
            bit = f"{b['board']} {b['change']}%"
            if b.get("leader"):
                bit += f"（{b['leader']} {b['leader_change']}%）"
            parts.append(bit)
        lines.append("**板块** " + "、".join(parts))
        lines.append("")

    sealed = today.get("sealed_open")
    prev_sealed = prev.get("sealed_open")
    text = f"**开盘封板** {sealed} 只"
    if today.get("auction"):
        text += f"（其中竞价段 {today['auction']} 只）"
    if prev_sealed is not None:
        d = _delta(sealed, prev_sealed)
        text += f"，上一交易日同期 {prev_sealed} 只" + (f"，{d}" if d else "")
    lines.append(text)
    # 三段各占一段。Markdown 里没有空行就是同一段的软换行，封板、炸板、连板
    # 会糊成一整句（「…，+5 炸板 7 只…」），读的人分不清哪个数属于哪件事。
    lines.append("")

    # 炸板池没取到的那天，这一行整行不印：0 会被读成「今天没人炸板」。
    broken = today.get("broken_open")
    if broken is not None:
        prev_broken = prev.get("broken_open")
        text = f"**炸板** {broken} 只"
        if prev_broken is not None:
            d = _delta(broken, prev_broken)
            text += f"，上一交易日同期 {prev_broken} 只" + (f"，{d}" if d else "")
        lines.append(text)
        lines.append("")

    if prev.get("backfilled") and (
        prev_sealed is not None or prev.get("broken_open") is not None
    ):
        lines.append(
            "注：上一交易日为同花顺按日期补录口径（含当日封板后又开板的个股），"
            "与当日 09:45 实时快照略有差异。"
        )
        lines.append("")

    heights = today.get("heights") or {}
    top = today.get("top_boards") or []
    if top:
        head = "、".join(f"{x['name']} {x['lbc']} 板" for x in top if x.get("lbc"))
        if head:
            lines.append(f"**连板** 最高 {today.get('max_board')} 板 — {head}")
    elif heights:
        lines.append(f"**连板** 最高 {today.get('max_board')} 板")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"
