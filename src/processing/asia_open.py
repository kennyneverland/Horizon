"""Asia-Pacific prints for the 09:30 bell.

The digest now starts at 09:02, before any of these markets have rung in, so the
read waits for Hong Kong's 09:30 rather than taking whatever the tape holds when
the news work happens to finish. Tokyo and Seoul opened at 08:00 Beijing (09:00
local), Taiwan at 09:00, Hong Kong at 09:30 — so the block carries each market's
*opening* print rather than the latest one. A "当日开盘" row showing whatever
level the tape happened to hold when the digest was built would be a different
number from what its own label promises. The opening print is a fixed value once
the bell rings, which is why a run that is late still reads correctly here.

Since 2026-12-30 (C2) the first source for the two 09:00 exchanges is
ThinkHorse's ``thsdk.asia_pacific_index_quotes`` snapshot — ``open`` against
``previous_close``, real levels, no scaling. That snapshot carries no quote
date, so it is never admitted on its own: a row is taken only when Sina's quote
date (``session_days``, already fetched every run) also says today. Without
that corroboration the snapshot is skipped whole and Eastmoney takes over:
``f46`` is the day's open and ``f60`` the previous close, stamped ``f86``. Sina's
``b_NKY`` / ``b_KOSPI`` feeds are the last fallback (field 8 open, field 9
previous close) — not the ``int_*`` codes, which still carry a 44,946 Nikkei
print while the live index trades at 56,436.

Two gates keep the row honest:

* The session date must be today. A Saturday run, or a run before the bell,
  sees the previous session's close, and printing that under "today's open"
  would be wrong.
* A row prints the opening print and nothing else. When a market has no opening
  print for today's session — before its bell, on a holiday, or because the
  source answered without an open field — the row is dropped and the log names
  the market that went missing. A live print under a "今日开盘" header is a
  different number from what the label promises, and this block never wants one:
  it reports where each market opened, not where it stands now.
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

BEIJING = timezone(timedelta(hours=8))
TIMEOUT_SECONDS = 12.0

EM_URL = "https://push2.eastmoney.com/api/qt/ulist.np/get"
# (label, Eastmoney secid, Sina fallback code)
ASIA = (
    ("日经225", "100.N225", "b_NKY"),
    ("韩国KOSPI", "100.KS11", "b_KOSPI"),
)

# 2026-12-30 C2：日经/韩国首选同花顺凭证快照（push2 在 CI 偶发超时）。快照
# 不带报价日期，必须由新浪报价日期（``session_days``）旁证「今天开了」才收下；
# 旁证缺失或不是今天时整源跳过，交给东财的 f86 时间戳接手。
THS_CODE_BY_LABEL = {"日经225": "N225", "韩国KOSPI": "KS11"}
# 2026-12-31：原 10s 同时包住 auth() 与取数，auth 一慢外层 wait_for 就在取数完成前
# 触发，且 TimeoutError 文本为空，日志分不清是限时到了还是接口报错。拆开预算：
# 认证 5s + 取数 10s，外层总限时 15s；异常按类型打印。
THSDK_TIMEOUT_SECONDS = 10.0
THSDK_AUTH_TIMEOUT_SECONDS = 5.0
THSDK_TOTAL_TIMEOUT_SECONDS = THSDK_AUTH_TIMEOUT_SECONDS + THSDK_TIMEOUT_SECONDS

# Hong Kong rings in at 09:30, which is what OPEN_BELL below waits for. A run
# that reads before the bell gets no Hong Kong row at all: the open field is a
# zero until the bell, and yesterday's close is not today's open.
HK = (("恒生指数", "rt_hkHSI"), ("恒生科技", "rt_hkHSTECH"))

# Taiwan rings in at 09:00 like Tokyo and Seoul, but Sina's b_TWSE feed still
# answers with a 2025-09 print. The exchange's own quote endpoint carries the
# open, the previous close and the session date, so it is read directly.
TWSE_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
TWSE_LABEL = "台湾加权"
SINA_URL = "https://hq.sinajs.cn/list="

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
EM_HEADERS = {"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"}
SINA_HEADERS = {"User-Agent": UA, "Referer": "https://finance.sina.com.cn"}
# The exchange answers a bare UA but returns an empty body when the request
# carries another site's Referer — so it must not borrow SINA_HEADERS.
TWSE_HEADERS = {"User-Agent": UA}

_SINA_RE = re.compile(r'var hq_str_(\w+)="([^"]*)";')

# 早报 09:02 触发，比港股开盘早 28 分钟；新闻处理快的日子会在这里撞上还没开盘
# 的港股，那一格当日没有开盘价就不出这一行。等 09:30 再读，行上就是当日的开盘价。
OPEN_BELL = (9, 30)
# 等待上限：超过说明这次运行本来就晚了，再等没有意义。
MAX_WAIT_SECONDS = 3600
# 取不到时的重试间隔（源偶发空 body 时用）。
RETRY_SECONDS = 15.0


def _today_beijing() -> str:
    return datetime.now(BEIJING).strftime("%Y-%m-%d")


def _stamp(value: Any) -> str:
    """Unix seconds → Beijing ``YYYY-MM-DD HH:MM``, or ``""``."""
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return ""
    if seconds <= 0:
        return ""
    return datetime.fromtimestamp(seconds, BEIJING).strftime("%Y-%m-%d %H:%M")


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _scaled(value: Any, decimals: Optional[int] = None) -> Optional[float]:
    """Eastmoney ships integers scaled by the instrument's decimal places;
    Sina ships the real number. ``decimals=None`` means "already real"."""
    number = _num(value)
    if number is None:
        return None
    return number if decimals is None else number / (10**decimals)


def _quote(
    open_raw: Any,
    prev_raw: Any,
    decimals: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """The opening print measured against yesterday's close, or ``None``.

    No live fallback on purpose: the header promises today's open, and a print
    read at 09:45 is not the number the bell produced. A market without an
    opening print gets no row rather than a number that misreads the label.
    """
    open_price = _scaled(open_raw, decimals)
    prev = _scaled(prev_raw, decimals)
    if not open_price or not prev or open_price <= 0 or prev <= 0:
        return None
    return {"price": open_price, "pct": (open_price / prev - 1) * 100, "mode": "open"}


def _row(label: str, quote: Dict[str, Any]) -> Dict[str, Any]:
    """``last`` keeps its name so the renderer needs no change; it is the price
    this row prints, which is always that market's opening print."""
    return {"name": label, "last": quote["price"], "pct": quote["pct"], "mode": "open"}


def _thsdk_snapshot() -> List[Dict[str, Any]]:
    """同花顺亚太指数快照（同步阻塞调用，由调用方放进线程并限时）。

    认证与取数在同一线程里串行：取数自带 timeout=THSDK_TIMEOUT_SECONDS（10s），
    外层总限时 THSDK_TOTAL_TIMEOUT_SECONDS（认证 5s + 取数 10s = 15s），避免认证耗时
    挤占取数预算导致 10s 提前超时。
    """
    import thsdk  # noqa: PLC0415 - 可选依赖，未装或未授权时由调用方降级

    thsdk.auth()
    rows = thsdk.asia_pacific_index_quotes(timeout=THSDK_TIMEOUT_SECONDS) or []
    out: List[Dict[str, Any]] = []
    for row in rows:
        if hasattr(row, "to_dict"):
            item = row.to_dict()
        elif isinstance(row, dict):
            item = row
        else:
            item = getattr(row, "__dict__", {}) or {}
        if isinstance(item, dict):
            out.append(item)
    return out


async def _from_thsdk(
    client: httpx.AsyncClient, today: str, session_days: Optional[Dict[str, str]] = None
) -> List[Dict[str, Any]]:
    """同花顺亚太指数快照作日经/韩国首选源（2026-12-30 C2）。

    ``open`` / ``previous_close`` 是真实点位，但整份快照不带报价日期：休市日
    它停在上一交易日，单看数值分不出是不是今天开的（2026-11-23 日本勤劳感谢
    日东财 f86 时间戳就是这么差点印错的）。所以这一源不独立放行，必须拿新浪
    报价日期（``session_days``）当旁证：只有新浪也报今天才收；旁证缺失或不
    是今天，整源放弃，交给东财的 ``f86`` 时间戳接手。
    """
    del client  # 走 SDK，不用 httpx
    if not session_days:
        logger.warning("Asia open: thsdk skipped, no Sina session-day corroboration")
        return []
    try:
        raw_rows = await asyncio.wait_for(
            asyncio.to_thread(_thsdk_snapshot), timeout=THSDK_TOTAL_TIMEOUT_SECONDS
        )
    except TimeoutError as exc:
        logger.warning(
            "Asia open via thsdk failed: %s (outer limit %.1fs = auth %.1fs + fetch %.1fs)",
            type(exc).__name__, THSDK_TOTAL_TIMEOUT_SECONDS,
            THSDK_AUTH_TIMEOUT_SECONDS, THSDK_TIMEOUT_SECONDS,
        )
        return []
    except Exception as exc:  # noqa: BLE001 - 主源失败立刻降级，不拖早报
        logger.warning(
            "Asia open via thsdk failed: %s: %s",
            type(exc).__name__, str(exc).strip() or "(empty message)",
        )
        return []
    by_code = {
        str(item.get("code") or "").strip().upper(): item
        for item in raw_rows
        if isinstance(item, dict)
    }
    rows: List[Dict[str, Any]] = []
    for label, _, _ in ASIA:
        item = by_code.get(THS_CODE_BY_LABEL[label])
        if not item:
            logger.warning("Asia open: %s missing from thsdk snapshot", label)
            continue
        session = session_days.get(label)
        if session != today:
            logger.warning(
                "Asia open: %s thsdk row not admitted (Sina session date %s != %s)",
                label,
                session or "none",
                today,
            )
            continue
        quote = _quote(item.get("open"), item.get("previous_close"))
        if not quote:
            logger.warning("Asia open: %s has no opening print on thsdk", label)
            continue
        rows.append(_row(label, quote))
    return rows


async def _from_eastmoney(
    client: httpx.AsyncClient, today: str, session_days: Optional[Dict[str, str]] = None
) -> List[Dict[str, Any]]:
    """``f46`` open, ``f60`` previous close, ``f86`` the quote stamp.

    2026-12-30 C2 起为日经/韩国的第二源（thsdk 需新浪日期旁证，东财自带 f86）。

    ``session_days`` is the gate that keeps a closed market out. Eastmoney stamps
    its rows with the current time even on a holiday and hands back a quote from
    the previous session, so ``f86`` alone cannot tell today's open from an old
    print — on 2026-11-23 (Japan's Labour Thanksgiving, no JPX session) it would
    have printed 58,434.04 as the Nikkei open, a level from the 11-20 range.
    """
    response = await client.get(
        EM_URL,
        params={
            "fields": "f12,f46,f60,f86",
            "secids": ",".join(secid for _, secid, _ in ASIA),
        },
        headers=EM_HEADERS,
    )
    response.raise_for_status()
    payload = json.loads(response.text)
    diff = (payload.get("data") or {}).get("diff") or []
    if isinstance(diff, dict):  # some endpoints key the rows by index
        diff = list(diff.values())
    by_code = {str(row.get("f12")): row for row in diff if isinstance(row, dict)}
    rows: List[Dict[str, Any]] = []
    for label, secid, _ in ASIA:
        row = by_code.get(secid.split(".", 1)[1])
        if not row:
            continue
        session = (session_days or {}).get(label)
        if session and session != today:
            logger.warning(
                "Asia open: %s has no session today (Sina quotes %s); Eastmoney row dropped",
                label,
                session,
            )
            continue
        stamp = _stamp(row.get("f86"))
        if not stamp.startswith(today):
            continue
        quote = _quote(row.get("f46"), row.get("f60"), decimals=2)
        if not quote:
            logger.warning("Asia open: %s has no opening print on Eastmoney", label)
            continue
        rows.append(_row(label, quote))
    return rows


async def _sina_session_days(client: httpx.AsyncClient) -> Dict[str, str]:
    """Each market's quote date as Sina stamps it, used as the session calendar.

    A closed exchange simply stops updating, so the date stays on the last
    session (``b_NKY`` read 2026-11-20 all through Japan's 11-23 holiday) —
    which is exactly the evidence needed to drop a stale Eastmoney row. If this
    call fails the gate is skipped rather than guessed: losing the cross-check
    must not cost the whole block.
    """
    codes = [code for _, _, code in ASIA] + [code for _, code in HK]
    try:
        response = await client.get(SINA_URL + ",".join(codes), headers=SINA_HEADERS)
        response.raise_for_status()
        parsed = dict(_SINA_RE.findall(response.content.decode("gbk", "replace")))
    except Exception as exc:  # noqa: BLE001 - 旁证源，取不到就放弃这层校验
        logger.warning("Sina session days unavailable: %s", exc)
        return {}
    days: Dict[str, str] = {}
    for label, _, code in ASIA:
        parts = (parsed.get(code) or "").split(",")
        if len(parts) > 6 and parts[6].strip():
            days[label] = parts[6].strip()
    for label, code in HK:
        parts = (parsed.get(code) or "").split(",")
        if len(parts) > 17 and parts[17].strip():
            days[label] = parts[17].replace("/", "-").strip()
    return days


async def _from_sina(
    client: httpx.AsyncClient, today: str, session_days: Optional[Dict[str, str]] = None
) -> List[Dict[str, Any]]:
    """``b_NKY`` / ``b_KOSPI``: 6 date, 8 open, 9 prev."""
    codes = ",".join(code for _, _, code in ASIA)
    response = await client.get(SINA_URL + codes, headers=SINA_HEADERS)
    response.raise_for_status()
    parsed = dict(_SINA_RE.findall(response.content.decode("gbk", "replace")))
    rows: List[Dict[str, Any]] = []
    for label, _, code in ASIA:
        parts = (parsed.get(code) or "").split(",")
        if len(parts) < 12 or parts[6].strip() != today:
            continue
        quote = _quote(parts[8], parts[9])
        if not quote:
            logger.warning("Asia open: %s has no opening print on Sina", label)
            continue
        rows.append(_row(label, quote))
    return rows


async def _from_sina_hk(
    client: httpx.AsyncClient, today: str
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """``rt_hkHSI`` / ``rt_hkHSTECH``: 2 open, 3 prev, 17 date.

    Unlike the ``b_*`` feeds these carry the session date as ``YYYY/MM/DD``.
    An opening print only exists once the 09:30 bell has rung; before that the
    open field is a zero, and a zero open is no row at all — the previous close
    under a "今日开盘" header is the mix-up this block exists to avoid.

    Returns ``(rows, closed)``: ``closed`` names the indices whose session date
    is older than today, which is Hong Kong telling us it did not open. A feed
    that answers with no date at all is a failed call, not a holiday, and is
    left out of both.
    """
    codes = ",".join(code for _, code in HK)
    response = await client.get(SINA_URL + codes, headers=SINA_HEADERS)
    response.raise_for_status()
    parsed = dict(_SINA_RE.findall(response.content.decode("gbk", "replace")))
    rows: List[Dict[str, Any]] = []
    closed: List[str] = []
    for label, code in HK:
        parts = (parsed.get(code) or "").split(",")
        if len(parts) < 19:
            continue
        day = (parts[17] or "").replace("/", "-").strip()
        prev = _num(parts[3])
        if not day or not prev or prev <= 0:
            continue
        open_price = _num(parts[2])
        if day != today:
            if day < today:
                closed.append(label)
            continue
        if not open_price or open_price <= 0:
            logger.warning("Asia open: %s has no opening print for %s", label, today)
            continue
        rows.append(
            {
                "name": label,
                "last": open_price,
                "pct": (open_price / prev - 1) * 100,
                "mode": "open",
            }
        )
    return rows, closed


async def _from_twse(
    client: httpx.AsyncClient, today: str
) -> Tuple[List[Dict[str, Any]], bool]:
    """Taiwan's own quote: ``o`` open, ``y`` previous close, ``d`` date.

    Returns ``(rows, closed)``. ``closed`` is True only when the exchange
    answered with a session date older than today — a holiday, not a failed
    call. An empty body or a missing previous close says nothing about whether
    the market opened, so it stays ``False``.
    """
    response = await client.get(
        TWSE_URL,
        params={"ex_ch": "tse_t00.tw", "json": "1", "delay": "0"},
        headers=TWSE_HEADERS,
    )
    response.raise_for_status()
    payload = json.loads(response.text.strip())
    rows = payload.get("msgArray") or []
    if not rows or not isinstance(rows[0], dict):
        return []
    row = rows[0]
    raw_day = str(row.get("d") or "")
    if len(raw_day) != 8 or not raw_day.isdigit():
        return [], False
    day = f"{raw_day[:4]}-{raw_day[4:6]}-{raw_day[6:8]}"
    prev = _num(row.get("y"))
    if not prev or prev <= 0:
        return [], False
    open_price = _num(row.get("o"))
    if day != today:
        # 休市日台交所停更，``d`` 停在上一交易日：日期更早就说明今天没开市。
        return [], day < today
    if not open_price or open_price <= 0:
        logger.warning("Asia open: %s has no opening print for %s", TWSE_LABEL, today)
        return [], False
    return [
        {
            "name": TWSE_LABEL,
            "last": open_price,
            "pct": (open_price / prev - 1) * 100,
            "mode": "open",
        }
    ], False


async def _wait_until(hour: int, minute: int) -> None:
    """Sleep to the opening bell, or read now if it has already rung."""
    now = datetime.now(BEIJING)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    wait = (target - now).total_seconds()
    if 0 < wait <= MAX_WAIT_SECONDS:
        logger.warning("Asia open waits %.0fs for %02d:%02d", wait, hour, minute)
        await asyncio.sleep(wait)
    elif wait > MAX_WAIT_SECONDS:
        logger.warning(
            "Asia open: %02d:%02d is %.0fs away, past the %.0fs cap; reading now",
            hour, minute, wait, MAX_WAIT_SECONDS,
        )


def _save_closed(day: str, closed: List[Dict[str, str]]) -> None:
    """把「今天哪些市场休市」落一份给晚报。

    早报 09:30 判的是报价日期：市场给了昨天或更早的日期就是今天没开市，
    这是凭据。晚报 21:40 手上只有 K 线，K 线缺失分不清休市与取数失败——
    2026-12-08 就因此把韩国、台湾印成了「今日休市」，而那天是周二。

    同一件事不该有两套判断。早报判一次，落在这里；晚报只读。

    存市场代码（JP/KR/HK/TW），不存名字：早报说「日经225」，晚报说「日经」，
    名字对不上，代码对得上（``market_calendar.INDEX_MARKETS`` 就是那层翻译）。

    休市列表是空的也要写：空表表示「今天五个市场都开了」，晚报读到它才能
    把缺数归为取数失败。写不了不报错：晚报读不到就什么都不说，比说错好。
    """
    if not day:
        return
    try:
        from . import market_calendar as cal

        codes: List[str] = []
        for item in closed:
            code = cal.market_of(item.get("name"))
            if code and code not in codes:
                codes.append(code)
        folder = Path("data") / "asia_closed"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{day}.json").write_text(
            json.dumps({"date": day, "closed": codes}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001 - 这只是给晚报的旁证
        # 2026-12-09 这个文件没落下来，而日志只有一行没有堆栈，查不出原因。
        # 旁证写不了不影响早报，但必须留下能查的痕迹。
        logger.warning("Asia open: could not save closed list for %s: %s", day, exc,
                       exc_info=True)

async def fetch_asia_open(
    today: Optional[str] = None, at: Optional[tuple[int, int]] = None
) -> Optional[Dict[str, Any]]:
    """Tokyo, Seoul, Taiwan and Hong Kong prints for today's session, or ``None``.

    ThinkHorse (thsdk) then Eastmoney then Sina for the two 09:00 exchanges;
    thsdk is only admitted with Sina's session date as corroboration, and it is
    tried once (attempt 1) so a slow SDK cannot stretch the fallback chain;
    Taiwan is read from its own
    exchange endpoint and Hong Kong from Sina's ``rt_hk`` feeds. The three
    groups fail independently — losing Taiwan must not take the Nikkei row with
    it — and a source that answers with a print dated before today is treated as
    not having opened yet, not as a quote.

    ``closed`` names the markets that answered with an older session date. Until
    2026-11-28 those markets simply vanished from the row: a reader could not
    tell a Japanese holiday from a broken feed, and the digest said nothing at
    all. The row now carries them as ``closed`` so the renderer can print
    「日经225 因勤劳感谢日休市」 in the place the number would have been.

    A market is only listed as closed when a date was actually returned for it.
    No date means the call failed, which is not evidence of a holiday — those
    stay out of both lists and the log keeps the warning.
    """
    if at is not None:
        await _wait_until(*at)
    # 日期在等待之后再取：等待可能跨到第二天（手动触发）。
    today = today or _today_beijing()
    async with httpx.AsyncClient(
        timeout=TIMEOUT_SECONDS, follow_redirects=True
    ) as client:
        rows: List[Dict[str, Any]] = []
        closed: List[Dict[str, str]] = []
        session_days = await _sina_session_days(client)
        for attempt in (1, 2):
            sources = (
                (
                    ("thsdk", _from_thsdk),
                    ("eastmoney", _from_eastmoney),
                    ("sina", _from_sina),
                )
                if attempt == 1
                else (("eastmoney", _from_eastmoney), ("sina", _from_sina))
            )
            for source, fetch in sources:
                try:
                    got = await fetch(client, today, session_days)
                except Exception as exc:  # noqa: BLE001 - the block is optional
                    logger.warning("Asia open via %s failed: %s", source, exc)
                    continue
                if got:
                    logger.warning(
                        "Asia open %s: %d rows via %s", today, len(got), source
                    )
                    rows = got
                    break
            if rows:
                break
            if attempt == 1:
                await asyncio.sleep(RETRY_SECONDS)
        # 东京与首尔走同一份新浪旁证：报价日期停在上一交易日就是今天没开市。
        # 这一层判在取数之后，因为东财与新浪两条路谁答上来都行，只有都没给出
        # 当日开盘价时，才轮到「是不是休市」这个问题。
        got = {str(row["name"]) for row in rows}
        for label, _, _ in ASIA:
            if label in got:
                continue
            session = session_days.get(label)
            if session and session < today:
                closed.append({"name": label, "session": session})
        for source, fetch in (("twse", _from_twse), ("sina-hk", _from_sina_hk)):
            try:
                extra_rows, shut = await fetch(client, today)
            except Exception as exc:  # noqa: BLE001 - one market must not sink the row
                logger.warning("Asia open via %s failed: %s", source, exc)
                continue
            rows.extend(extra_rows)
            if shut is True:
                closed.append({"name": TWSE_LABEL, "session": ""})
            elif isinstance(shut, list):
                closed.extend({"name": name, "session": ""} for name in shut)
        if not rows and not closed:
            logger.warning("Asia open tape unavailable for %s; block skipped", today)
            return None
        # 一个开盘价都没有，却有一批市场被标成休市：这是 2026-12-09 那次
        # 「亚太今日休市」误报的形态。要么取数全断、只剩报价日期这一层，
        # 要么这份早报跑在那些市场开盘之前——两种都不是真休市。
        # 不改判断（没有证据前不调门槛），但把现场记下来。
        if not rows:
            logger.warning(
                "Asia open %s: no open prints at all but %d markets dated older; "
                "closed = %s. Check whether this run started before those sessions "
                "opened, and whether the quote feeds failed.",
                today,
                len(closed),
                "、".join(item["name"] for item in closed),
            )
        logger.warning(
            "Asia open %s: %s%s",
            today,
            " ".join(
                f"{row['name']} {row['last']:,.2f} {row['pct']:+.2f}%" for row in rows
            )
            or "(no open prints)",
            (
                " | closed: " + "、".join(item["name"] for item in closed)
                if closed
                else ""
            ),
        )
        _save_closed(today, closed)
        return {"rows": rows, "closed": closed, "source": "mixed", "date": today}
