"""Eastmoney as a second source for the evening brief's numbers.

The brief used to take every figure from one site. Most of those figures are
public trading facts with a canonical publisher, not that site's opinion, so
they can be read from Eastmoney instead — and the six breadth counts were
checked against the site's own numbers on 2026-11-19 and matched exactly
(limit-ups 23, limit-downs 68, broken boards 24, seal rate 48.9%, 连续板 5,
highest 3).

What is *not* here is deliberate: the ten-day line matrix, the three screening
templates and the sentiment degree are that site's own taxonomy and scoring,
and no third party publishes them. Swapping those would change the numbers,
not the source.

Every call is one GET with a timeout, and every failure raises: the caller
decides whether a missing block is worth failing over, and here it never is.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
TIMEOUT = 20.0

POOL_URL = "https://push2ex.eastmoney.com/getTopic{topic}Pool"
POOL_UT = "7eea3edcaed734bea9cbfc24409ed989"
DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
CLIST_URL = "https://push2.eastmoney.com/api/qt/clist/get"
KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

# 涨停池按首次封板时间排，跌停池按封单资金排，炸板池按首次封板时间排。
_POOL_SORT = {"ZT": "fbt:asc", "DT": "fund:asc", "ZB": "fbt:asc"}


def _get(url: str, timeout: float = TIMEOUT, retries: int = 1) -> str:
    """一次 GET；超时或连接类错误退避 1.5 秒再试一次。

    runner 在境外，东财偶尔整段慢——2026-11-26 那份晚报 kpi 与 lhb 一起
    "The read operation timed out"，整块退回连板网口径。失败一次就放弃太脆，
    所以给一次重试；4xx 是参数错，重试没有意义，直接抛。
    """
    last: Optional[BaseException] = None
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            return body.decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500:
                raise
            last = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
        if attempt < retries:
            print(f"eastmoney: {last} — 第 {attempt + 1} 次重试", file=sys.stderr)
            time.sleep(1.5)
    assert last is not None
    raise last


def _get_json(url: str, timeout: float = TIMEOUT) -> Dict[str, Any]:
    return json.loads(_get(url, timeout=timeout))


def _day(date: str) -> str:
    """``2026-11-19`` -> ``20261119``, the pool endpoints' date format."""
    return re.sub(r"[^0-9]", "", date)


def _iso(date: str) -> str:
    """``20261119`` or ``2026-11-19`` -> ``2026-11-19``."""
    digits = _day(date)
    if len(digits) != 8:
        return date
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"


def _index_turnover(secid: str, count: int = 260, timeout: float = TIMEOUT) -> Dict[str, float]:
    """一只指数最近 ``count`` 个交易日的成交额（亿元），按日期索引。"""
    query = urllib.parse.urlencode(
        {
            "secid": secid,
            "klt": 101,
            "fqt": 0,
            "beg": 0,
            "end": "20500101",
            "lmt": count,
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f57",
        }
    )
    doc = _get_json(f"{KLINE_URL}?{query}", timeout=timeout)
    data = doc.get("data") or {}
    rows: Dict[str, float] = {}
    for line in data.get("klines") or []:
        parts = str(line).split(",")
        if len(parts) < 2:
            continue
        try:
            amount = float(parts[1])
        except (TypeError, ValueError):
            continue
        if parts[0] and amount > 0:
            rows[parts[0]] = amount / 1e8
    return rows


def market_turnover_history(count: int = 260, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    """沪深两市成交额历史：上证指数 + 深证成指，单位亿元，不含北交所。"""
    sh = _index_turnover("1.000001", count=count, timeout=timeout)
    sz = _index_turnover("0.399001", count=count, timeout=timeout)
    dates = sorted(set(sh) & set(sz))[-count:]
    if len(dates) < 2:
        raise ValueError(f"东财指数日线有效交易日不足 2 天（上证 {len(sh)}、深证 {len(sz)}）")
    return [
        {"date": d, "turnover_yi": round(sh[d] + sz[d], 2)}
        for d in dates
    ]


def pool(topic: str, date: str, page_size: int = 1000) -> Dict[str, Any]:
    """``{"count": int, "rows": [...]}`` for ZT (涨停) / DT (跌停) / ZB (炸板).

    分页必须自己翻。2026-12-06 发现：旧实现只取 Pageindex=0、默认 200 条，
    11-27 涨停 417 只时静默只返回 200 只，而 ``count`` 又是真实总数，
    下游拿到一半名单不知道自己被截断了。涨停家数越多的日子
    越容易中招，而那正是题材统计最需要完整名单的时候。
    """
    rows: List[Dict[str, Any]] = []
    total = 0
    for page in range(20):
        query = urllib.parse.urlencode(
            {
                "ut": POOL_UT,
                "dpt": "wz.ztzt",
                "Pageindex": page,
                "pagesize": page_size,
                "sort": _POOL_SORT.get(topic, "fbt:asc"),
                "date": _day(date),
            }
        )
        doc = _get_json(f"{POOL_URL.format(topic=topic)}?{query}")
        data = doc.get("data") or {}
        if doc.get("rc") not in (0, None):
            raise ValueError(f"pool {topic}: rc={doc.get('rc')}")
        total = int(data.get("tc") or 0)
        chunk = data.get("pool") or []
        rows.extend(chunk)
        if not chunk or len(rows) >= total:
            break
    return {"count": total, "rows": rows}


def kpi(date: str) -> Dict[str, Any]:
    """The six breadth counts, computed the way the site computes them.

    Seal rate is limit-ups over limit-ups plus broken boards — the same ratio
    the site reports, which is why 2026-11-19 comes out at 48.9% on both sides.
    ``连板`` counts boards of two and up; ``最高板`` is the tallest board.
    """
    zt = pool("ZT", date)
    dt = pool("DT", date)
    zb = pool("ZB", date)
    boards = [int(row.get("lbc") or 0) for row in zt["rows"]]
    seal = None
    if zt["count"]:
        seal = round(zt["count"] / (zt["count"] + zb["count"]) * 100, 1)
    return {
        "source": "eastmoney",
        "date": _iso(date),
        "limit_up": zt["count"],
        "limit_down": dt["count"],
        "zhaban": zb["count"],
        "seal_rate_pct": seal,
        "lianban": sum(1 for n in boards if n >= 2),
        "max_board": max(boards) if boards else 0,
    }


def _report(name: str, params: Dict[str, Any], timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    query = urllib.parse.urlencode(
        dict(params, reportName=name, source="WEB", client="WEB", pageNumber=1)
    )
    doc = _get_json(f"{DATACENTER_URL}?{query}", timeout=timeout)
    result = doc.get("result") or {}
    if not result:
        return []
    return result.get("data") or []


def lhb(date: str, limit: int = 15) -> Dict[str, Any]:
    """龙虎榜：净买额前 N，带上榜原因与买一席位名称。

    The detail report lists one row per stock *per reason*, so a name flagged for
    two reasons arrives twice; dedupe by code before ranking, or the top fifteen
    would hold fewer than fifteen names. The seat name lives in a second report,
    fetched once for the whole day rather than once per stock.
    """
    # 两个报表都只取用得上的列。``columns=ALL`` 一份 82 KB、一份 214 KB；
    # 收窄后 12 KB 与 2 KB。境外 runner 上，省的是往返里的传输与解析时间。
    rows = _report(
        "RPT_DAILYBILLBOARD_DETAILSNEW",
        {
            "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,CHANGE_RATE,"
                       "BILLBOARD_NET_AMT,EXPLANATION",
            "filter": f"(TRADE_DATE='{date}')",
            "sortColumns": "BILLBOARD_NET_AMT",
            "sortTypes": "-1",
            "pageSize": "60",
        },
    )

    seen = set()
    items: List[Dict[str, Any]] = []
    for row in rows:
        code = str(row.get("SECURITY_CODE") or "")
        if not code or code in seen:
            continue
        seen.add(code)
        net = row.get("BILLBOARD_NET_AMT")
        items.append(
            {
                "name": str(row.get("SECURITY_NAME_ABBR") or ""),
                "code": code,
                "chg": _signed(row.get("CHANGE_RATE")),
                "net": _amount(net),
                "reason": str(row.get("EXPLANATION") or "").strip(),
                "seat": "",
            }
        )
        if len(items) >= limit:
            break

    seats = _seats(date, [x["code"] for x in items])
    for item in items:
        hit = seats.get(item["code"]) or {}
        item["seat"] = hit.get("name", "")
        item["seat_buy_pct"] = hit.get("buy_pct")
    return {"header": f"净买额前 {len(items)}", "items": items}


def _seats(date: str, codes: List[str]) -> Dict[str, Dict[str, Any]]:
    """买一席位：只查上榜那十几只，失败就当没有席位。

    席位是附加信息——没有它，榜单照样能看；所以这里任何异常都不往上抛，
    只写一行日志。先按代码过滤（2 KB），过滤语法不被接受时退回全量两列
    （36 KB），仍不行就留空。
    """
    if not codes:
        return {}
    quoted = ",".join(f'"{c}"' for c in codes)
    for flt, size in (
        (f"(TRADE_DATE='{date}')(SECURITY_CODE in ({quoted}))", "200"),
        (f"(TRADE_DATE='{date}')", "2000"),
    ):
        try:
            rows = _report(
                "RPT_BILLBOARD_DAILYDETAILSBUY",
                {
                    "columns": "SECURITY_CODE,OPERATEDEPT_NAME,BUY,TOTAL_BUYRIO",
                    "filter": flt,
                    "pageSize": size,
                },
            )
        except Exception as exc:  # noqa: BLE001 - 席位缺失不影响榜单
            print(f"eastmoney lhb seats: {exc}", file=sys.stderr)
            continue
        out: Dict[str, Dict[str, Any]] = {}
        # 买一席位是买入额最大的那个营业部，不是报表里先出现的那行
        for row in sorted(rows, key=lambda r: -(r.get("BUY") or 0)):
            code = str(row.get("SECURITY_CODE") or "")
            name = str(row.get("OPERATEDEPT_NAME") or "").strip()
            if not code or not name or code in out:
                continue
            ratio = row.get("TOTAL_BUYRIO")
            out[code] = {
                "name": name,
                "buy_pct": float(ratio) if isinstance(ratio, (int, float)) else None,
            }
        if out:
            return out
    return {}


def _signed(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return ""
    return f"{value:+.2f}%"


def _amount(value: Any) -> str:
    """Yuan -> 亿 or 万, whichever the reader can hold in their head."""
    if not isinstance(value, (int, float)):
        return ""
    if abs(value) >= 100000000:
        return f"{value / 100000000:+.2f} 亿"
    return f"{value / 10000:+.0f} 万"


def sector_flow(limit: int = 5, descending: bool = True) -> List[Dict[str, Any]]:
    """行业板块主力净额。``descending`` 取净流入榜首，否则取净流出榜首。

    The listing endpoint caps a page at 100 rows and the market has ~500 sector
    rows, so the two ends are two requests rather than one page split in half.
    """
    query = urllib.parse.urlencode(
        {
            "pn": 1,
            "pz": 100,
            "po": 1 if descending else 0,
            "np": 1,
            "fltt": 2,
            "invt": 2,
            "fid": "f62",
            "fs": "m:90+t:2",
            "fields": "f12,f14,f3,f62,f184",
        }
    )
    doc = _get_json(f"{CLIST_URL}?{query}")
    rows = (doc.get("data") or {}).get("diff") or []
    out = []
    for row in rows[:limit]:
        net = row.get("f62")
        if not isinstance(net, (int, float)):
            continue
        out.append(
            {
                "name": str(row.get("f14") or ""),
                "pct": _signed(row.get("f3")),
                "amount": f"{net / 100000000:+.2f} 亿",
                "net_raw": net,
            }
        )
    return out


CONCEPT_FS = "m:90+t:3"


def concept_flow(page_size: int = 100, max_pages: int = 6) -> List[Dict[str, Any]]:
    """概念板块的当日涨跌幅与主力净额。

    连板网 ``#s-strength`` 既不公开算法，板块集合也和它自己的主线趋势对不上，
    主线强度改从这里取：涨跌幅与主力净额都是交易所行情口径，与 kpi、龙虎榜
    同一套接口。一页最多 100 行，概念板块有几百个，所以要翻页。
    """
    out: List[Dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        query = urllib.parse.urlencode(
            {
                "pn": page,
                "pz": page_size,
                "po": 1,
                "np": 1,
                "fltt": 2,
                "invt": 2,
                "fid": "f3",
                "fs": CONCEPT_FS,
                "fields": "f12,f14,f3,f62",
            }
        )
        doc = _get_json(f"{CLIST_URL}?{query}")
        data = doc.get("data") or {}
        rows = data.get("diff") or []
        if not rows:
            break
        for row in rows:
            pct = row.get("f3")
            if not isinstance(pct, (int, float)):
                continue
            net = row.get("f62")
            out.append(
                {
                    "name": str(row.get("f14") or ""),
                    "pct": float(pct),
                    "net": float(net) if isinstance(net, (int, float)) else None,
                }
            )
        total = data.get("total") or 0
        if len(rows) < page_size or (total and len(out) >= total):
            break
    return out


def board_flow() -> Dict[str, Any]:
    """行业/概念板块的当日、近3/5/10日主力净额（东财口径）。

    clist 的 f267/f164/f174 分别是含今日盘中的近3/5/10日主力净额，f62 是当日，
    f204/f205 是领涨股。成交额、涨停数、尾盘Δ 不在这个接口里，留给调用方标缺。
    """
    fields = "f12,f14,f3,f62,f164,f174,f267,f204,f205"

    def _fetch(fs: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for page in range(1, 7):
            query = urllib.parse.urlencode(
                {
                    "pn": page,
                    "pz": 100,
                    "po": 1,
                    "np": 1,
                    "fltt": 2,
                    "invt": 2,
                    "fid": "f62",
                    "fs": fs,
                    "fields": fields,
                }
            )
            doc = _get_json(f"{CLIST_URL}?{query}")
            data = doc.get("data") or {}
            rows = data.get("diff") or []
            if not rows:
                break
            for row in rows:
                name = str(row.get("f14") or "")
                if not name:
                    continue
                def _yi(key: str) -> Optional[float]:
                    value = row.get(key)
                    return round(float(value) / 100000000, 2) if isinstance(value, (int, float)) else None
                out.append(
                    {
                        "id": str(row.get("f12") or ""),
                        "name": name,
                        "pct": float(row["f3"]) if isinstance(row.get("f3"), (int, float)) else None,
                        "net": _yi("f62"),
                        "turnover": None,
                        "leader": str(row.get("f204") or ""),
                        "leader_code": str(row.get("f205") or ""),
                        "limit_up": None,
                        "tail_delta": None,
                        "net_3d": _yi("f267"),
                        "net_5d": _yi("f164"),
                        "net_10d": _yi("f174"),
                    }
                )
            total = data.get("total") or 0
            if len(rows) < 100 or (total and len(out) >= total):
                break
        return out

    industry = _fetch("m:90+t:2")
    concept = _fetch("m:90+t:3")
    if not industry and not concept:
        raise ValueError("eastmoney board flow empty")
    return {
        "source": "eastmoney",
        "fallback_level": 1,
        "industry": industry,
        "concept": concept,
        "missing_fields": ["turnover", "tail_delta", "limit_up"],
    }


def calendar(date: str) -> Dict[str, List[Dict[str, str]]]:
    """当日解禁与除权除息，拼成早报日历块需要的行。"""
    lift = _report(
        "RPT_LIFT_STAGE",
        {
            "columns": "ALL",
            "filter": f"(FREE_DATE='{date}')",
            "pageSize": "100",
            "sortColumns": "LIFT_MARKET_CAP",
            "sortTypes": "-1",
        },
    )
    exdiv = _report(
        "RPT_SHAREBONUS_DET",
        {"columns": "ALL", "filter": f"(EX_DIVIDEND_DATE='{date}')", "pageSize": "100"},
    )
    rows: List[Dict[str, str]] = []
    for row in lift:
        rows.append(
            {
                "code": str(row.get("SECURITY_CODE") or ""),
                "name": str(row.get("SECURITY_NAME_ABBR") or ""),
                "tag": "限售解禁",
                "note": _cap(row.get("LIFT_MARKET_CAP")),
            }
        )
    for row in exdiv:
        rows.append(
            {
                "code": str(row.get("SECURITY_CODE") or ""),
                "name": str(row.get("SECURITY_NAME_ABBR") or ""),
                "tag": "除权除息",
                "note": _bonus(row),
            }
        )
    return {"rows": rows}


def _cap(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return ""
    return f"解禁市值 {value / 10000:.1f} 亿"


def _bonus(row: Dict[str, Any]) -> str:
    cash = row.get("PRETAX_BONUS_RMB")
    if isinstance(cash, (int, float)) and cash:
        return f"每10股派 {cash:g} 元"
    return ""
