#!/usr/bin/env python3
"""Post-close brief: the mainline matrix, the screened names, and a written read.

The morning digest answers "what happened". This one answers "where did the money
go today, and is that direction still alive tomorrow" — a question the matrix
alone cannot answer, because a count says a line was bought and nothing about
whether it was bought for the third day running.

Sources, all public:

  mainline.html   the 10-day matrix, the session's 情绪, and each line's driver
  opendata/       the site's own KPI block (limit-ups, seal rate, breadth)
  filter.html     the three screening templates' top five, with 60-day gain
  today.html      ｜主线强度 and 主力资金动向, which exist only as rendered DOM
  market.html     60 sessions of breadth, embedded as JSON
  lhb.html        龙虎榜 net-buy top fifteen, with reason and buy-side top seat
  zaopan.html     监管异动（异常波动公告提醒），只作风险展示，不进候选
  MCP             lianban's own written review, published for agents

The written read is the model's, not this script's: it is handed the numbers and
lianban's own rotation rule (a line needs three consecutive days of leading to
count as a mainline; a one-day theme is next-day supply) and asked for a short
judgement. Nothing here is a trading instruction.

    python scripts/post_market.py --out-dir docs/post-market
    python scripts/post_market.py --no-llm --no-push    # numbers only
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import html as _html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# scripts/ 只作兜底放末尾：这 5 个模块只住在 scripts/ 下，仓库根置顶供 `from src...` 解析。
sys.path.append(str(Path(__file__).resolve().parent))
# 东财客户端住在 digest 包里（早报的日历块也用它），从脚本目录再上一层才够得着。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mainline_matrix import build as build_matrix  # noqa: E402
from src.processing import (  # noqa: E402
    eastmoney,
    failure_stats,
    focus_ledger,
    laggard_broken,
    macro,
    market_calendar,
    market_cap_loop,
    next_day,
    opening,
    price_stage,
    prior_review,
    resonance,
    resonance_judge,
    session,
    theme_alias,
    theme_next_day,
    theme_streak,
    ths_finance,
    ths_members,
    ths_quotes,
    zt_pool,
)
from src.processing.theme_key import normalize_theme_name, unescape_markdown_label  # noqa: E402
from src.processing.weekend import weekend_notice  # noqa: E402
from lianban_extra import (  # noqa: E402
    _prev_value,
    _row_by_prefix,
    _strength_sorted,
    board_flow_excluded,
    board_flow_rank,
    board_flow_visible,
    collect_extra,
    fetch_board_flow,
    fetch_overseas,
    high_position,
    mcp_review,
    parse_signals,
    pct_text,
    render_day,
)
from renqi import collect as collect_renqi, push_lines as renqi_push_lines  # noqa: E402
from catalysts import collect as collect_catalysts  # noqa: E402
from catalysts import push_lines as catalyst_push_lines  # noqa: E402
from focus_themes import dump as dump_focus_themes  # noqa: E402
from post_market_page import (  # noqa: E402
    _dissent_view,
    _filter_pos,
    _is_bond,
    _lhb_map,
    _loose,
    _theme_meta,
    render_html,
)
from stock_concepts import _is_weak as _concept_is_weak  # noqa: E402
from stock_concepts import _norm as _theme_key  # noqa: E402
from stock_concepts import load_index as load_concept_index  # noqa: E402
from stock_concepts import fetch_stock as concept_fetch  # noqa: E402
from stock_concepts import load_theme_names, lookup as concept_lookup  # noqa: E402
from stock_concepts import write_index as write_concept_index  # noqa: E402

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
BASE = "https://lianban.net"
MAINLINE_URL = f"{BASE}/mainline.html"
FILTER_URL = f"{BASE}/filter.html"
OPENDATA_URL = f"{BASE}/opendata/latest.json"
LHB_URL = f"{BASE}/lhb.html"
# 监管异动只出现在晚报：早盘页 09:25 定版，08:00 的早报看到的还是半成品，
# 19:10 再取才是当天完整的一份。
ZAOPAN_URL = f"{BASE}/zaopan.html"

# Only these three panels are wanted; the page renders ten, each showing its
# top five for free. The map is data-p -> label as the page spells it.
FILTER_PANES = {"0": "主线强攻", "1": "优选蓄势", "3": "放量上攻"}

# 2026-12-22：优选蓄势面板不再按 60 日涨幅预筛（第三方三块不做筛选/剔除/去重）。
# 自有「明日关注·蓄势」档的 60 日涨幅上限规则不受影响。
# 2026-12-17 晚用户改判：撤销「距 60 日高点 ≤ -5%」位置门槛。
# 该条件会误杀前期长时间大跌后开始爬升、60 日高点远低于年内高点的票；
# 蓄势只保留 60 日涨幅上限，位置仅展示不筛选。12-25 复盘回验时一并回看。


def _pct_value(raw: Any) -> Optional[float]:
    """把 ``+45.6%`` / ``45.6%`` / ``—`` 转成数字；认不出返回 None。"""
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(raw or ""))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None

_TAG_RE = re.compile(r"<[^>]+>")
_PANE_RE = re.compile(
    r'<div class="ppane" data-p="(\d+)"[^>]*>(.*?)(?=<div class="ppane"|<div class="pfoot"|</section>|$)',
    re.S,
)
_TR_RE = re.compile(r"<tr>(.*?)</tr>", re.S)
_TD_RE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_STK_RE = re.compile(r'data-stk="(\d{6})"\s+data-nm="([^"]+)"')
_BKT_RE = re.compile(r'<i class="bkt">([^<]+)</i>')
_MLT_RE = re.compile(r'<i class="mlt">([^<]+)</i>')
_PWHY_RE = re.compile(r'<div class="pwhy">(.*?)</div>', re.S)
_LHB_ITEM_RE = re.compile(r'<div class="lr1">(.*?)</div></div>', re.S)
_LHB_STK_RE = re.compile(r'data-stk="(\d{6})"\s+data-nm="([^"]+)"')
_LHB_CHG_RE = re.compile(r'<span class="cg mono[^"]*">([^<]+)</span>')
_LHB_NET_RE = re.compile(r'<span class="net mono[^"]*">([^<]+)</span>')
_LHB_RS_RE = re.compile(r'<span class="rs">([^<]*)</span>')
# 早盘页把当天快照日期印在标题旁，取它来挡住跨日误印。
_ZAOPAN_SNAPSHOT_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*早盘情报快照")
_ALERT_RE = re.compile(
    r'<span class="pmk warn" data-stk="(\d{6})" data-nm="([^"]+)">[^<]*<i>([^<]+)</i></span>'
)


def _text(raw: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(_TAG_RE.sub(" ", raw))).strip()


def fetch(url: str, referer: Optional[str] = None, timeout: float = 30.0) -> str:
    """Read a page as text. A gzip body is decompressed; other encodings pass through."""
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip"}
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def parse_filter(page: str) -> Dict[str, Dict[str, Any]]:
    """``{label: {why, total, rows}}`` for the three wanted panels.

    Each row carries the 60-day gain and the distance from the 60-day high,
    which is what turns a name into a position: +113% and 7.6% off the high is
    a different object from +15% and 4% off.
    """
    panes = {pid: body for pid, body in _PANE_RE.findall(page)}
    out: Dict[str, Dict[str, Any]] = {}
    for pid, label in FILTER_PANES.items():
        body = panes.get(pid)
        if not body:
            continue
        why = _PWHY_RE.search(body)
        rows = []
        for raw in _TR_RE.findall(body):
            stk = _STK_RE.search(raw)
            if not stk:
                continue
            cells = [_text(cell) for cell in _TD_RE.findall(raw)]
            if len(cells) < 8:
                continue
            bkt = _BKT_RE.search(raw)
            mlt = _MLT_RE.search(raw)
            rows.append(
                {
                    "rank": cells[0],
                    "code": stk.group(1),
                    "name": stk.group(2),
                    "sector": bkt.group(1).strip() if bkt else "",
                    "mark": mlt.group(1).strip() if mlt else "",
                    "s1m": cells[3],
                    "s3m": cells[4],
                    "s1y": cells[5],
                    "gain60": cells[6],
                    "from_high60": cells[7],
                    "ma20": cells[8] if len(cells) > 8 else "",
                    "vol_ud": cells[9] if len(cells) > 9 else "",
                }
            )
        # 2026-12-22 用户拍板：第三方信源选股参考三块（主线强攻、优选蓄势、放量上攻）
        # 不做任何筛选、剔除、去重，抓取到几行就完整呈现几行；原来按 60 日涨幅
        # 预筛优选蓄势的逻辑已取消。自有「明日关注」的筛选规则不受影响。

        # The page states how many names the template picked; the free view
        # shows five. Keeping the total keeps the page from implying five is all.
        total = None
        hit = re.search(r'data-tpl="' + re.escape(label) + r'"\s+data-total="(\d+)"', body)
        if hit:
            total = int(hit.group(1))
        out[label] = {
            "why": _text(why.group(1)) if why else "",
            "total": total,
            "rows": rows,
        }
    return out


def parse_kpi(doc: Dict[str, Any]) -> Dict[str, Any]:
    """The site's own KPI block, kept verbatim plus its attribution."""
    kpi = dict(doc.get("kpi") or {})
    kpi["_source"] = doc.get("source")
    kpi["_license"] = doc.get("license")
    kpi["_updated_at"] = doc.get("updated_at")
    kpi["_status"] = doc.get("status_label")
    # 当日题材的涨停家数：用来核第三方复盘正文里自报的数字，不用于展示。
    kpi["_themes"] = doc.get("themes") or []
    return kpi


def parse_lhb(page: str) -> Dict[str, Any]:
    """龙虎榜：净买额前 15 只，带净额、上榜原因与买一席位。

    The board answers a question the theme panels cannot: who was on the other
    side of today's move. A name can be limit-up with a net *outflow* — the
    buying seats were retail and the selling seat was a known 游资 — and that is
    a different object from a limit-up with a net inflow. Only the top fifteen by
    net amount are server-rendered; the full list loads on demand and is not
    fetched here, because fifteen is already more than the brief can use.
    """
    head = re.search(r'<div class="shh">([^<]+)</div>', page)
    items: List[Dict[str, Any]] = []
    for block in _LHB_ITEM_RE.findall(page):
        stk = _LHB_STK_RE.search(block)
        if not stk:
            continue
        chg = _LHB_CHG_RE.search(block)
        net = _LHB_NET_RE.search(block)
        rs = _LHB_RS_RE.search(block)
        reason = (rs.group(1) if rs else "").strip()
        seat = ""
        # The page glues the buy-side top seat onto the reason with a " · "
        if " · " in reason:
            reason, seat = reason.rsplit(" · ", 1)
        items.append(
            {
                "name": stk.group(2),
                "code": stk.group(1),
                "chg": chg.group(1).strip() if chg else "",
                "net": net.group(1).strip() if net else "",
                "reason": reason.strip(),
                "seat": seat.strip(),
            }
        )
    return {"header": head.group(1).strip() if head else "", "items": items}


def parse_alerts(page: str) -> Dict[str, Any]:
    """监管异动：交易所异常波动公告提醒，按今年连板数排序。

    This is a risk roster, not a candidate pool. Every name is on it because the
    exchange flagged an abnormal move, which is the opposite of a reason to buy
    tomorrow; the list is parsed and printed as-is and never enters
    ``theme_watch``, ``candidates`` or the model's input, so it cannot leak into
    the 活跃 bucket.

    排序要自己做。站点那份把当天最扎眼的一只（通常是跌停或严重异常波动）
    置顶，后面才是按连板数降序——2026-11-26 首行华东重机 9 板，后面
    26/22/17/14…，标题写「按今年连板数排序」就成了假话。这里按板数重排，
    同板数保持站点原序，没有板数的排最后。
    """
    stamp = _ZAOPAN_SNAPSHOT_RE.search(page)
    items: List[Dict[str, Any]] = []
    for code, name, note in _ALERT_RE.findall(page):
        kind, _, boards = _text(note).partition("·")
        hit = re.search(r"(\d+)", boards)
        items.append(
            {
                "code": code,
                "name": _text(name),
                "kind": kind.strip(),
                "boards": int(hit.group(1)) if hit else None,
            }
        )
    ordered = sorted(items, key=lambda x: -(x.get("boards") or 0))
    if ordered != items:
        print(
            "regulatory: 站点顺序不是按板数降序（首行 "
            f"{(items[0].get('name') if items else '')} {items[0].get('boards') if items else ''}板），"
            "已按今年连板数重排",
            file=sys.stderr,
        )
    return {"snapshot": stamp.group(1) if stamp else "", "items": ordered}


def _secid(code: str) -> str:
    """6 开头是沪市，其余按深市算。北交所 4/8 开头暂不覆盖。"""
    return f"1.{code}" if code.startswith("6") else f"0.{code}"


_STOCK_CODES_FALLBACK: Optional[Dict[str, str]] = None


def _stock_codes_fallback() -> Dict[str, str]:
    """全市场票名→代码兜底，供昨日推荐票（不在今日 payload 里）回查涨跌幅。"""
    global _STOCK_CODES_FALLBACK
    if _STOCK_CODES_FALLBACK is not None:
        return _STOCK_CODES_FALLBACK
    out: Dict[str, str] = {}
    path = Path(__file__).resolve().parents[1] / "data" / "stock_codes.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    rows = doc.get("rows") if isinstance(doc, dict) else {}
    if isinstance(rows, dict):
        for name, info in rows.items():
            code = info.get("code") if isinstance(info, dict) else info
            key = str(name or "").replace(" ", "")
            val = str(code or "").strip()
            if key and len(val) == 6 and val.isdigit():
                out[key] = val
    _STOCK_CODES_FALLBACK = out
    return out


def _name_code_map(payload: Dict[str, Any]) -> Dict[str, str]:
    """票名 → 代码。focus 里的个股只有名字，取日线前得先把代码找回来。"""
    out: Dict[str, str] = {}

    def put(name: Any, code: Any) -> None:
        key = str(name or "").replace(" ", "")
        val = str(code or "").strip()
        if key and len(val) == 6 and val.isdigit():
            out.setdefault(key, val)

    for item in (payload.get("lhb") or {}).get("items") or []:
        put(item.get("name"), item.get("code"))
    for block in (payload.get("filter") or {}).values():
        for row in block.get("rows") or []:
            put(row.get("name"), row.get("code"))
    for card in (payload.get("extra") or {}).get("theme_members") or []:
        for member in card.get("members") or []:
            put(member.get("name"), member.get("code"))
    for row in payload.get("em_zt") or []:
        put(row.get("n"), row.get("c"))
    for name, code in _stock_codes_fallback().items():
        out.setdefault(name, code)
    return out


_SINA_KLINE = (
    "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php"
    "/CN_MarketData.getKLineData"
)


def _sina_symbol(code: str) -> str:
    """6 位代码 → 新浪的 sh／sz／bj 前缀。北交所 92 开头要先于沪市 9 判断。"""
    code = str(code or "").strip()
    if code.startswith("92") or code.startswith(("4", "8")):
        return "bj" + code
    if code.startswith(("6", "9")):
        return "sh" + code
    return "sz" + code


def _net_to_wan(t):
    m = re.search(r"([+-]?\d+(?:\.\d+)?)\s*(亿|万)?", str(t or "").replace(",", ""))
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    return v * 10000 if m.group(2) == "亿" else v


def _seat_kind(s):
    s = str(s or "")
    if "股通" in s:
        return "股通"
    if "机构专用" in s:
        return "机构"
    return "游资" if s else ""


def _fmt_net_yuan(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return ""
    if abs(value) >= 100000000:
        return f"{value / 100000000:+.2f} 亿"
    return f"{value / 10000:+.0f} 万"


def _is_org_seat(dept: Any) -> bool:
    if not isinstance(dept, dict):
        return False
    return str(dept.get("name") or "") == "机构专用" or str(dept.get("department_id") or "") == "THS59"


def _ths_lhb(date: str, errors: Optional[List[str]] = None, limit: int = 15) -> Dict[str, Any]:
    """2026-12-27 A4：同花顺龙虎榜（Financial API）→ 与东财 lhb 同结构的 items。

    2026-12-30 起降为兜底（东财当日榜为主源）：同花顺席位只有名称、没有买入额，
    因此走这条时 seat_buy_pct 为空，属预期。

    席位类型占比口径 = 机构专用席位数 ÷ 买卖席位总数（dragon-tiger-stock-institution，
    同一股票一日榜与三日榜并存时取当日榜 range_days=1）。机构数据缺失不补 0，留空。
    """
    data = ths_finance.fetch_dragon_tiger(date, "all")
    by_code: Dict[str, Dict[str, Any]] = {}
    for row in data.get("stock_items") or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("ticker") or str(row.get("thscode") or "").split(".")[0]).strip()
        if not code:
            continue
        prev = by_code.get(code)
        if prev is None or (prev.get("range_days") != 1 and row.get("range_days") == 1):
            by_code[code] = row
    ordered = sorted(by_code.values(), key=lambda r: -(r.get("net_value") or 0))[:limit]
    items: List[Dict[str, Any]] = []
    for row in ordered:
        code = str(row.get("ticker") or str(row.get("thscode") or "").split(".")[0]).strip()
        chg = row.get("change")
        items.append({
            "name": str(row.get("name") or ""),
            "code": code,
            "chg": f"{chg * 100:+.2f}%" if isinstance(chg, (int, float)) else "",
            "net": _fmt_net_yuan(row.get("net_value")),
            "reason": str(row.get("limit_reason") or "").strip(),
            "seat": "",
            "range_days": row.get("range_days"),
            "org_net_value": row.get("org_net_value"),
            "org_buy_num": row.get("org_buy_num"),
            "org_sell_num": row.get("org_sell_num"),
        })
    for item in items:
        try:
            recs = ths_finance.fetch_lhb_institution(item["code"], date, range_days=item.get("range_days"))
        except Exception as exc:  # noqa: BLE001 - 席位缺失不影响榜单
            if errors is not None:
                errors.append(f"ths lhb institution {item['code']}: {exc}")
            continue
        pick = None
        for rec in recs:
            if rec.get("range_days") == (item.get("range_days") or 1):
                pick = rec
                break
        if pick is None and recs:
            pick = recs[0]
        if not isinstance(pick, dict):
            continue
        buy = [d for d in pick.get("buy_departments") or [] if isinstance(d, dict)]
        sell = [d for d in pick.get("sell_departments") or [] if isinstance(d, dict)]
        total = len(buy) + len(sell)
        if total:
            org = sum(1 for d in buy + sell if _is_org_seat(d))
            item["seat_total"] = total
            item["seat_org_count"] = org
            item["seat_org_ratio"] = f"{org / total * 100:.1f}%"
        if buy and buy[0].get("name"):
            item["seat"] = str(buy[0].get("name") or "")
    return {
        "header": f"净买额前 {len(items)}",
        "items": items,
        "source": "ths_finance",
        "seat_caliber": "机构专用席位数 ÷ 买卖席位总数（同花顺个股机构交易详情，当日榜优先）",
    }


def _resolve_ths_flows(
    payload: Dict[str, Any], fetch: Optional[Callable[[], Dict[str, Any]]] = None
) -> bool:
    """2026-12-27 C3：主源 flows 缺失时用同花顺凭证板块主力净额 Top5（只取当日）补齐。

    主源 extra.flows 已存在则不动；同花顺取不到或抛异常时只写 errors，不降东财、
    不拿资金净额顶替。返回是否写入了同花顺兜底块。"""
    if (payload.get("extra") or {}).get("flows"):
        return False
    try:
        if fetch is None:
            from src.processing import ths_stock_metrics as _tsm  # noqa: PLC0415
            fetch = _tsm.fetch_board_main_force
        mf = fetch() or {}
        rows_mf = [
            (name, hit) for name, hit in (mf.get("industry") or {}).items()
            if isinstance(hit, dict) and isinstance(hit.get("net"), (int, float))
        ]
        if not rows_mf:
            rows_mf = [
                (name, hit) for name, hit in (mf.get("concept") or {}).items()
                if isinstance(hit, dict) and isinstance(hit.get("net"), (int, float))
            ]
        if not rows_mf:
            payload["errors"].append("ths flow: 同花顺凭证板块主力净额不可用，资金面块不出")
            return False
        rows_mf.sort(key=lambda x: x[1]["net"], reverse=True)

        def _flow_row(name: str, hit: Dict[str, Any]) -> Dict[str, Any]:
            pct = hit.get("pct")
            return {
                "name": name,
                "amount": f"{hit['net']:+.2f} 亿",
                "pct": f"{pct:+.2f}%" if isinstance(pct, (int, float)) else "",
                "net_raw": hit["net"],
            }

        inflow = [_flow_row(n, h) for n, h in rows_mf if h["net"] > 0][:5]
        outflow = [_flow_row(n, h) for n, h in reversed(rows_mf) if h["net"] < 0][:5]
        if not (inflow or outflow):
            return False
        extra = payload.get("extra")
        if not isinstance(extra, dict):
            extra = {}
            payload["extra"] = extra
        extra["flows"] = {
            "主力净流入（同花顺）": inflow,
            "主力净流出（同花顺）": outflow,
        }
        extra["flows_source"] = "ths"
        return True
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"ths flow: {exc}")
        return False


def _resolve_lhb(
    date: str, errors: List[str], site_lhb: Dict[str, Any]
) -> Tuple[Dict[str, Any], str]:
    """2026-12-30：龙虎榜东财当日榜为主源，同花顺 Financial-API 兜底，站点页最末。

    东财是唯一能给「买一席位买入额 ÷ 当日总成交额」（seat_buy_pct）的源，且买卖
    前五明细可同时复算 seat_org_ratio（口径不变：机构专用席位数 ÷ 买卖席位总数）。
    东财或同花顺不足 10 只就不换，保留站点 lhb.html，宁缺勿错挂。
    """
    try:
        em = eastmoney.lhb(date)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"eastmoney lhb: {exc}")
        em = {}
    if len(em.get("items") or []) >= 10:
        return em, "eastmoney"
    if em:
        errors.append(f"eastmoney lhb: 仅 {len(em.get('items') or [])} 只，转同花顺兜底")
    try:
        ths = _ths_lhb(date, errors)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"ths lhb: {exc}")
        ths = {}
    if len(ths.get("items") or []) >= 10:
        return ths, "ths_finance"
    if ths:
        errors.append(f"ths lhb: 仅 {len(ths.get('items') or [])} 只，保留站点龙虎榜")
    return site_lhb, ""


def _quote_extras(codes):
    out = {}
    u = [c for c in dict.fromkeys(codes) if c and str(c).isdigit()]
    for i in range(0, len(u), 40):
        q = ",".join(("sh" if c[:1] in "69" else "sz") + c for c in u[i:i + 40])
        try:
            r = urllib.request.Request("https://qt.gtimg.cn/q=" + q, headers={"User-Agent": UA})
            t = urllib.request.urlopen(r, timeout=12).read().decode("gbk", "replace")
        except Exception as e:
            print(f"quote extras failed: {e}", file=sys.stderr)
            continue
        for ln in t.split(";"):
            if '"' not in ln:
                continue
            f = ln.split('"')[1].split("~")
            if len(f) < 50:
                continue
            try:
                out[f[2]] = {
                    "turnover": float(f[38]),
                    "fmcap_yi": float(f[45]),
                    "vol_ratio": float(f[49]),
                    "vol_hand": float(f[6]),
                    "amount_wan": float(f[37]),
                    "date": f[30][0:4] + "-" + f[30][4:6] + "-" + f[30][6:8],
                }
            except ValueError:
                pass
    return out


_VOL_KLINE = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"


def _vol_ma20(code: str, date: str) -> Optional[float]:
    """今日量/20 日均量：腾讯日线取 30 根，剔掉当日那根后取最近 20 根均量（单位：手）。

    与行情同一个源、同一个单位，省得再折一次股与手。日线最后一根就是当日，
    盘后跑时它已收盘，但也不能算进 20 日均量——否则放量的票自己抬高了分母。
    """
    sym = ("sh" if code[:1] in "69" else "sz") + code
    # 2026-12-24：主域名在 GitHub runner 批量 501，按 K 线同一套备用入口重试。
    urls = (
        f"{_VOL_KLINE}?param={sym},day,,,30,qfq",
        f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={sym},day,,,30,qfq",
    )
    doc = None
    last_exc = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=12) as resp:
                doc = json.loads(resp.read().decode("utf-8", "replace"))
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    if doc is None:
        print(f"vol_ma20({code}) failed: {last_exc}", file=sys.stderr)
        return None
    node = (doc.get("data") or {}).get(sym) or {}
    bars = node.get("qfqday") or node.get("day") or []
    rows = []
    for bar in bars:
        if not isinstance(bar, (list, tuple)):
            continue
        try:
            rows.append((str(bar[0]), float(bar[5])))
        except (TypeError, ValueError, IndexError):
            continue
    if date and rows and rows[-1][0] == date:
        rows = rows[:-1]
    if len(rows) in range(20):
        return None
    return sum(v for _, v in rows[-20:]) / 20


def _attach_lhb_strength(payload):
    rows = [x for x in ((payload.get("lhb") or {}).get("items") or []) if isinstance(x, dict)]
    if not rows:
        return
    ex = _quote_extras([str(r.get("code") or "") for r in rows])
    for r in rows:
        k = _seat_kind(r.get("seat"))
        if k:
            r["seat_kind"] = k
        w = _net_to_wan(r.get("net"))
        info = ex.get(str(r.get("code") or "")) or {}
        c = info.get("fmcap_yi")
        if w is not None and c:
            r["net_pct_fmcap"] = f"{w / 10000 / c * 100:+.2f}%"
        if info.get("turnover") is not None:
            r["turnover"] = f"{info['turnover']:.2f}%"
        if info.get("vol_ratio") is not None:
            r["vol_ratio"] = f"{info['vol_ratio']:.2f}"
        v = info.get("vol_hand")
        if v:
            r["vol_today"] = f"{v / 10000:.1f}万手"
            ma = _vol_ma20(str(r.get("code") or ""), str(info.get("date") or ""))
            if ma:
                r["vol_ma20"] = f"{ma / 10000:.1f}万手"
                r["vol_vs_ma20"] = f"{v / ma:.2f}"
        sp = r.get("seat_buy_pct")
        if isinstance(sp, (int, float)):
            r["seat_buy_pct"] = f"{sp * 100:.2f}%"


def _stage_from_closes(
    closes: List[float], code: str, source: str
) -> Tuple[Optional[Dict[str, str]], str]:
    """收盘序列 → 今日／60 日涨幅／距 60 日高点。两个源共用这一套口径。"""
    if not closes:
        # 一根 K 线都没有：这个代码在源站查不到（写错、退市、换了市场），不是次新股。
        print(f"kline({code}) {source}: empty klines", file=sys.stderr)
        return None, "bad_code"
    if len(closes) < 61:
        return None, "short_history"
    last, base, high = closes[-1], closes[-61], max(closes[-60:])
    prev = closes[-2]
    if base <= 0 or high <= 0 or prev <= 0:
        print(
            f"kline({code}) {source}: non-positive price (base={base} high={high} prev={prev})",
            file=sys.stderr,
        )
        return None, "bad_code"
    gain10 = None
    if len(closes) >= 11 and closes[-11] > 0:
        gain10 = f"{(last / closes[-11] - 1) * 100:+.1f}%"
    return {
        "today": f"{(last / prev - 1) * 100:+.1f}%",
        "gain10": gain10,
        "gain60": f"{(last / base - 1) * 100:+.1f}%",
        "from_high": f"{(last / high - 1) * 100:+.1f}%",
    }, "ok"


def _kline_60_sina(code: str) -> Tuple[Optional[Dict[str, str]], str]:
    """新浪日线兜底，与东财同一套 60 日收盘口径。

    这个接口不返回复权价：60 日窗口内没有除权日时与前复权一致；窗口跨到
    5–7 月除权季时，除权当天的跳空会让 gain60／from_high 偏一点。东财连得上
    时优先走东财，就是为了拿到复权价。
    """
    sym = _sina_symbol(code)
    url = f"{_SINA_KLINE}?symbol={sym}&scale=240&ma=no&datalen=70"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            rows = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        print(f"kline({code}) sina failed: {exc}", file=sys.stderr)
        return None, "net_error"
    if not isinstance(rows, list):
        print(f"kline({code}) sina failed: unexpected payload", file=sys.stderr)
        return None, "bad_code"
    closes: List[float] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            closes.append(float(row.get("close")))
        except (TypeError, ValueError):
            continue
    return _stage_from_closes(closes, code, "sina")


def _kline_60(code: str) -> Tuple[Optional[Dict[str, str]], str]:
    """60 日位置：走早报同一份实现，东财拿不到时换新浪。

    口径由 ``src/processing/price_stage.stage()`` 单点定义——晚报用当日收盘、
    早报用前一交易日收盘，对同一根 K 线两边看到的是同一个收盘价，阈值才能共用。
    两套代码各写一遍迟早漂移成两个标准，所以这里不再自己算一遍。

    东财整段不可用时不能对它重试——2026-12-01 26 只票各试 3 次，白等 78 次
    TLS 超时。东财拿不到就换新浪；两个源都失败才返回失败，``short_history``
    不换源（东财已经拿到数据，只是不够 61 根，换源也是同一个结果）。
    """
    hit, reason = price_stage.stage(code)
    if hit:
        # price_stage 还给了 gain60_num／from_high_num／close／limit_up，
        # 晚报这一块只用这三项。
        return {
            "today": hit["today"],
            "gain10": hit.get("gain10"),
            "gain60": hit["gain60"],
            "from_high": hit["from_high"],
        }, "ok"
    if reason == "short_history":
        return None, reason
    alt, alt_reason = _kline_60_sina(code)
    if alt:
        return alt, "ok"
    return None, reason if reason == "net_error" else alt_reason


# 两个源都失败才重试一次：单源时代要 3 次，双源之后重试一次就够。
_KLINE_RETRY_DELAYS = (0.5,)


def _kline_60_with_retry(code: str) -> Tuple[Optional[Dict[str, str]], str]:
    """取 60 日位置；只有 ``net_error`` 退避重试，另外两类直接返回。"""
    hit, reason = _kline_60(code)
    for delay in _KLINE_RETRY_DELAYS:
        if reason != "net_error":
            break
        time.sleep(delay)
        hit, reason = _kline_60(code)
    return hit, reason


def _drop_regulatory_focus(payload: Dict[str, Any], read: Dict[str, Any]) -> None:
    """明日关注里剔掉监管异动名单上的票。

    监管异动是「异常波动公告提醒」，是风险提示不是候选。一只票今天刚被点名，
    第二天还写进「明日关注」，等于把风险标的当机会推给读者。题材下所有票都
    被剔掉时，这条题材没有内容可看，整条去掉，不留空壳。
    """
    items = (payload.get("regulatory") or {}).get("items") or []
    if not items:
        return
    blocked = {
        str(it.get("name") or "").strip() for it in items if it.get("name")
    }
    blocked.discard("")
    if not blocked:
        return
    focus = (read or {}).get("focus") or {}
    dropped: List[str] = []
    for bucket in ("主线", "活跃", "潜伏"):
        for row in focus.get(bucket) or []:
            if not isinstance(row, dict):
                continue
            kept = []
            for st in row.get("stocks") or []:
                name = str((st or {}).get("name") or "").strip()
                if name in blocked:
                    dropped.append(f"{bucket}/{name}")
                    continue
                kept.append(st)
            row["stocks"] = kept
        focus[bucket] = [r for r in (focus.get(bucket) or []) if r.get("stocks")]
    if dropped:
        print(
            f"focus: 监管异动名单剔票 {len(dropped)} 只 " + "、".join(dropped),
            file=sys.stderr,
        )


def _drop_st_and_chasing_focus(payload: Dict[str, Any], read: Any) -> None:
    """明日关注的身份硬伤与追高剔除（2026-12-23）。

    ST／退市风险股一律不进出「明日关注」；活跃档另按「刚动」口径剔追高：
    连板 ≥2、10 日涨幅 > +15%、60 日涨幅 > +30%、距 60 日高点 > -5%
    （即已在 60 日高点 5% 以内）。指标缺失的票不在这里拦，由提示词要求
    模型不得选择无法核对的票。
    """
    if not isinstance(read, dict):
        return
    focus = read.get("focus") or {}
    xushi_rows: Dict[str, Dict[str, Any]] = {}
    for r in ((payload.get("filter") or {}).get("优选蓄势") or {}).get("rows") or []:
        nm = str(r.get("name") or "").replace(" ", "").strip()
        if nm:
            xushi_rows[nm] = r
    dropped: List[str] = []
    for bucket in ("主线", "活跃", "潜伏", "外溢"):
        rows = focus.get(bucket)
        if not rows:
            continue
        kept_rows = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            kept = []
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                name = str(st.get("name") or "").replace(" ", "").strip()
                bad = ""
                if _is_st_name(name):
                    bad = "ST"
                elif bucket == "潜伏":
                    if _boards_at_least_two(st.get("board")) or _boards_at_least_two(st.get("tag")):
                        bad = "连板≥2"
                    else:
                        row = xushi_rows.get(name) or {}
                        g10 = _pct_num_or_none(st.get("gain10") if st.get("gain10") is not None else row.get("gain10"))
                        g60 = _pct_num_or_none(row.get("gain60"))
                        fh = _pct_num_or_none(row.get("from_high60"))
                        if g10 is not None and g10 > ACTIVE_GAIN10_MAX:
                            bad = f"10日涨幅 {g10:+.1f}%"
                        elif g60 is not None and g60 > XUSHI_GAIN60_MAX:
                            bad = f"60日涨幅 {g60:+.1f}%"
                        elif fh is not None and fh > XUSHI_FROM_HIGH_MAX:
                            bad = f"距60日高点 {fh:+.1f}%"
                if bad:
                    dropped.append(f"{bucket}/{name}({bad})")
                    continue
                kept.append(st)
            if not kept:
                continue
            item["stocks"] = kept
            kept_rows.append(item)
        focus[bucket] = kept_rows
    if dropped:
        print("focus: ST／追高／高位已移出 " + " · ".join(dropped), file=sys.stderr)

    # 2026-12-24：模型可能只给了 2 只，过滤后整档为空；从「优选蓄势」前 5
    # 按同一套四条条件补位（不补 0、不编造），按 sector 合并，最多补到 5 只。
    try:
        xushi = focus.get("潜伏") if isinstance(focus.get("潜伏"), list) else []
        total = sum(len(i.get("stocks") or []) for i in xushi if isinstance(i, dict))
        if total < 5:
            used = {str(st.get("name") or "").replace(" ", "").strip()
                    for i in xushi for st in (i.get("stocks") or []) if isinstance(st, dict)}
            dropped_names = {x.split("/", 1)[-1].split("(", 1)[0] for x in dropped if x.startswith("潜伏/")}
            pool_rows = ((payload.get("filter") or {}).get("优选蓄势") or {}).get("rows") or []
            cands = []
            for row in pool_rows[:5]:
                if not isinstance(row, dict):
                    continue
                nm = str(row.get("name") or "").replace(" ", "").strip()
                if not nm or nm in used or nm in dropped_names or _is_st_name(nm):
                    continue
                g10 = _pct_num_or_none(row.get("gain10"))
                g60 = _pct_num_or_none(row.get("gain60"))
                fh = _pct_num_or_none(row.get("from_high") if row.get("from_high") is not None else row.get("from_high60"))
                if g10 is not None and g10 > ACTIVE_GAIN10_MAX:
                    continue
                if g60 is not None and g60 > XUSHI_GAIN60_MAX:
                    continue
                if fh is not None and fh > XUSHI_FROM_HIGH_MAX:
                    continue
                cands.append(row)
            added_n = 0
            for row in cands[: max(0, 5 - total)]:
                nm = str(row.get("name") or "").replace(" ", "").strip()
                sec = str(row.get("sector") or "").strip()
                if not sec:
                    th = row.get("themes") or []
                    sec = str(th[0]).strip() if isinstance(th, list) and th else "其他"
                bits = []
                g60 = _pct_num_or_none(row.get("gain60"))
                fh = _pct_num_or_none(row.get("from_high") if row.get("from_high") is not None else row.get("from_high60"))
                if g60 is not None:
                    bits.append(f"60日 {g60:+.1f}%")
                if fh is not None:
                    bits.append(f"距高点 {fh:+.1f}%")
                st = {"name": nm, "tag": "", "note": " · ".join(bits)}
                hit = next((it for it in xushi if isinstance(it, dict) and str(it.get("theme") or "").strip() == sec), None)
                if hit is not None:
                    hit.setdefault("stocks", []).append(st)
                else:
                    xushi.append({"theme": sec, "signal": f"{nm}若放量启动则关注；否则放弃。", "reason": "", "stocks": [st]})
                used.add(nm)
                total += 1
                added_n += 1
            focus["潜伏"] = xushi
            if added_n:
                print(f"focus: 蓄势过滤后从优选蓄势补位 {added_n} 只", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - 补位失败不阻断出报
        print(f"focus: 蓄势补位失败 {type(exc).__name__}: {exc}", file=sys.stderr)


def _known_stock_names(payload: Dict[str, Any], read: Any) -> List[str]:
    """全篇出现过的股票名，用来认出 signal 里点到的票。

    signal 是一句中文，没有字段标明哪几个字是股票名，只能拿本篇已有的名字去
    比对。名字来源限定在结构化字段：三类 focus 的票、题材成员、三张候选表、
    龙虎榜、监管异动。不扫正文——正文里的公司名常是行业代称，扫进来会把
    「光通信」当成票名从标题里剔掉。
    """
    if not isinstance(read, dict):
        return []
    names = set()

    def add(raw: Any) -> None:
        text = str(raw or "").replace(" ", "").strip()
        # 两个字以下不当股名：单字会把普通词当票名剔掉。
        if len(text) >= 2:
            names.add(text)

    for rows in (read.get("focus") or {}).values():
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            for st in item.get("stocks") or []:
                if isinstance(st, dict):
                    add(st.get("name"))
    for card in payload.get("theme_watch") or []:
        if not isinstance(card, dict):
            continue
        for m in card.get("members") or []:
            if isinstance(m, dict):
                add(m.get("name"))
    for block in (payload.get("filter") or {}).values():
        if not isinstance(block, dict):
            continue
        for r in block.get("rows") or []:
            if isinstance(r, dict):
                add(r.get("name"))
    for r in (payload.get("lhb") or {}).get("items") or []:
        if isinstance(r, dict):
            add(r.get("name"))
    for r in (payload.get("regulatory") or {}).get("items") or []:
        if isinstance(r, dict):
            add(r.get("name"))
    # 长名在前：先剔「东方财富」，短名「东方」才不会误伤。
    return sorted(names, key=len, reverse=True)


def _ensure_focus_signal_subject(summary: Dict[str, Any]) -> int:
    """兜底：signal 里一个本条票池的名字都没有时，把首只票补在句首。"""
    fixed = 0
    focus = summary.get("focus") if isinstance(summary, dict) else None
    if not isinstance(focus, dict):
        return 0
    for bucket, rows in focus.items():
        if bucket == "外溢":
            continue
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            sig = str(item.get("signal") or "").strip()
            if not sig:
                continue
            own = [str(st.get("name") or "").strip() for st in item.get("stocks") or [] if isinstance(st, dict)]
            own = [n for n in own if n]
            if not own or any(n in sig for n in own):
                continue
            item["signal"] = _tidy_signal(own[0] + sig) or (own[0] + sig)
            fixed += 1
    return fixed


def _tidy_signal(text: str) -> str:
    """剔名之后收拾句子：悬空的「等」「和」、重复与首尾的标点。"""
    out = re.sub(r"\s{2,}", " ", str(text or "")).strip()
    out = re.sub(r"^[，、,；;：:\s]+", "", out)
    out = re.sub(r"^(等|以及|和|与)", "", out)
    out = re.sub(r"[，、,；;：:\s]+$", "", out)
    out = re.sub(r"[，、,；;：:]{2,}", "，", out)
    out = out.strip()
    # 剔完只剩「机构票走强」这类四字以下的残句，不如不印。
    return out if len(out) >= 4 else ""


def _zt_board_map(payload: Dict[str, Any]) -> Dict[str, int]:
    """当日涨停池的连板高度；缺文件返回空表，不影响推荐块。"""
    day = _payload_date(payload)
    if not day:
        return {}
    path = Path("data") / "zt_pool" / f"{day}.json"
    try:
        if not path.exists():
            return {}
        with path.open(encoding="utf-8") as fh:
            rows = (json.load(fh) or {}).get("rows") or []
        out: Dict[str, int] = {}
        for row in rows:
            name = str(row.get("name") or "").replace(" ", "")
            if name:
                try:
                    out[name] = int(row.get("boards") or 0)
                except (TypeError, ValueError):
                    out[name] = 0
        return out
    except Exception:  # noqa: BLE001 - 缺涨停池不影响推荐块
        return {}


def _theme_member_map(payload: Dict[str, Any]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """theme_watch → {题材键: {股票名: 成员记录}}，用于把信号点到的同题材龙头补回票池。"""
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for card in payload.get("theme_watch") or []:
        if not isinstance(card, dict):
            continue
        key = _theme_key(card.get("theme"))
        if not key:
            continue
        bucket: Dict[str, Dict[str, Any]] = {}
        for m in list(card.get("members") or []) + list(card.get("full_members") or []):
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or "").replace(" ", "").strip()
            if name:
                bucket[name] = m
        out[key] = bucket
    return out


def _drop_nonmember_focus(payload: Dict[str, Any], read: Any) -> None:
    """主线与活跃的主攻票必须是这条题材当日的成员（与页面同一张名单）。

    2026-12-15：模型把新疆火炬（收 +8.58%，未涨停，不在天然气 3 家涨停里）写成
    天然气主攻。页面按 theme_watch 成员把整块滤掉，台账与 focus_themes 却照记，
    次日早报的三档回验与次日晚报的昨日推荐兑现都会按「天然气 主线」去评一条读者
    没看到的推荐（12-14 电力同此）。这里把同一道成员校验前移到落盘前：主线/活跃
    里不是成员的主攻票删掉，删空的题材整条去掉；主线只剩补涨时清空信号——页面
    不展示它的主线块，信号也就不该在次日被引用。
    """
    if not isinstance(read, dict):
        return
    focus = read.get("focus") or {}
    member_map = _theme_member_map(payload)
    if not member_map:
        return
    dropped: List[str] = []
    for bucket in ("主线", "活跃"):
        if bucket not in focus:
            continue
        kept_rows = []
        for item in focus.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            theme = str(item.get("theme") or "").strip() or bucket
            allowed = member_map.get(_theme_key(theme))
            if allowed is None:
                kept_rows.append(item)
                continue
            kept = []
            has_main = False
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                name = str(st.get("name") or "").replace(" ", "").strip()
                role = str(st.get("role") or "").strip()
                if bucket == "主线" and role == "补涨":
                    kept.append(st)
                    continue
                if name in allowed:
                    kept.append(st)
                    if bucket == "主线":
                        has_main = True
                else:
                    dropped.append(f"{bucket}/{theme}/{name}")
            if not kept:
                continue
            item["stocks"] = kept
            if bucket == "主线" and not has_main:
                item["signal"] = ""
            kept_rows.append(item)
        focus[bucket] = kept_rows
    if dropped:
        print(
            "focus: 主攻票不是该题材当日成员，已移出 " + " · ".join(dropped),
            file=sys.stderr,
        )


def _prune_focus_signal_names(payload: Dict[str, Any], read: Any) -> None:
    """signal 里点到的票，必须是这一条下面挂着的票。

    2026-12-02 的「光通信/芯片」写的是「光迅科技等机构票能否延续强势」，下面
    挂的却是华工科技（龙虎榜净买 +2.47 亿）——标题的票和票池的票不是同一只，
    读者会照着标题去买另一只。signal 同时进页面、进 Markdown、还进早报的
    next-day-brief JSON，错一次就顺三条链路传下去。

    处理只动 signal：对不上的名字剔掉，留下剩下的条件句；剔完不足 4 个字就
    整条不印。stocks 不碰——票池是别处的复核结果，不在这里改。

    剔名之后句子可能没有主语（2026-12-14 主线「机器人概念」剔掉「华新精科」后
    只剩「若无法晋级5板，则需警惕板块退潮风险。」；12-11 已有 4 处同类）。
    句子不含本条 stocks 任一票名时，用本条第一只票名补在句首；补了什么与剔了
    什么一起写进 data/focus_prune/<date>.json（subject_filled 字段）。

    2026-12-15：
    - 信号点到的票若本来就是同题材 theme_watch 成员（如 12-14 机器人概念的
      华新精科 4连板），不再当错名剔掉，而是补进本条票池，避免龙头被信号
      点名却从名单里消失。
    - 主语补齐时强制带当前板数（「华新精科（4连板）」），不再只写名字。

    2026-12-16：涨停（池未收录）的票不在当日涨停池里，板数未知，signal 点它名时
    不写板数：附着在票名后的（首板）/（N连板）与「晋级首板」这类说法一并去掉
    （12-15 华新精科「若晋级首板」就是池未收录却写了首板）。
    """
    if not isinstance(read, dict):
        return
    focus = read.get("focus") or {}
    if not focus:
        return
    known = _known_stock_names(payload, read)
    boards = _zt_board_map(payload)
    member_map = _theme_member_map(payload)
    regulatory = {
        str(x.get("name") or "").replace(" ", "").strip()
        for x in (payload.get("regulatory") or {}).get("items") or []
        if isinstance(x, dict)
    }
    dropped: List[Dict[str, Any]] = []
    added: List[Dict[str, Any]] = []
    if known:
        for bucket, rows in focus.items():
            if bucket == "外溢":
                continue
            for item in rows or []:
                if not isinstance(item, dict):
                    continue
                signal = str(item.get("signal") or "").strip()
                if not signal:
                    continue
                own = {
                    str(st.get("name") or "").replace(" ", "").strip()
                    for st in item.get("stocks") or []
                    if isinstance(st, dict)
                }
                hits = [n for n in known if n in signal and n not in own]
                if not hits:
                    continue
                theme = str(item.get("theme") or "").strip() or bucket
                members = member_map.get(_theme_key(theme)) or {}
                to_drop = []
                for name in hits:
                    member = members.get(name)
                    # 监管异动名单上的票不补回：_drop_regulatory_focus 刚剔掉它，
                    # 这里再补回来等于没剔（2026-12-15 华新精科：监管名单 8 板，
                    # 信号点名后被补回，页面同时挂「监管异动」与「明日关注·主线」）。
                    if not member or name in regulatory:
                        to_drop.append(name)
                        continue
                    board = str(member.get("board") or "").strip()
                    sub = str(member.get("sub") or "").strip()
                    tag = " · ".join(x for x in [board or "未在涨停池", sub] if x)
                    item.setdefault("stocks", []).append(
                        {
                            "name": name,
                            "role": "主攻" if bucket == "主线" else "",
                            "tag": tag,
                            "note": "",
                        }
                    )
                    own.add(name)
                    added.append(
                        {
                            "bucket": bucket,
                            "theme": theme,
                            "name": name,
                            "tag": tag,
                        }
                    )
                if not to_drop:
                    continue
                before = signal
                for name in to_drop:
                    signal = signal.replace(name, "")
                item["signal"] = _tidy_signal(signal)
                dropped.append(
                    {
                        "bucket": bucket,
                        "theme": theme,
                        "names": to_drop,
                        "signal_before": before,
                        "signal_after": item["signal"],
                    }
                )
    filled: List[Dict[str, Any]] = []
    for bucket, rows in focus.items():
        if bucket == "外溢":
            continue
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            signal = str(item.get("signal") or "").strip()
            if not signal:
                continue
            own = [
                str(st.get("name") or "").replace(" ", "").strip()
                for st in item.get("stocks") or []
                if isinstance(st, dict)
            ]
            own = [n for n in own if n]
            if not own:
                continue
            flat = signal.replace(" ", "")
            present = [n for n in own if n in flat]
            subject = present[0] if present else own[0]
            board = boards.get(subject.replace(" ", "")) or 0
            board_label = f"{board}连板" if board > 1 else ("首板" if board == 1 else "")
            before = signal
            if not present:
                prefix = subject + (f"（{board_label}）" if board_label else "")
                signal = _tidy_signal(prefix + signal) or (prefix + signal)
            elif board_label and board_label not in signal:
                signal = signal.replace(subject, f"{subject}（{board_label}）", 1)
            if signal == before:
                continue
            item["signal"] = signal
            theme = str(item.get("theme") or "").strip() or bucket
            filled.append(
                {
                    "bucket": bucket,
                    "theme": theme,
                    "subject": subject,
                    "board": board_label,
                    "signal_before": before,
                    "signal_after": item["signal"],
                }
            )
    board_cleaned: List[Dict[str, Any]] = []
    for bucket, rows in focus.items():
        if bucket == "外溢":
            continue
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            signal = str(item.get("signal") or "").strip()
            if not signal:
                continue
            own = [
                (
                    str(st.get("name") or "").replace(" ", "").strip(),
                    str(st.get("tag") or ""),
                )
                for st in item.get("stocks") or []
                if isinstance(st, dict)
            ]
            own = [(n, t) for n, t in own if n]
            missing = [n for n, t in own if "未在涨停池" in t]
            if not missing:
                continue
            flat = signal.replace(" ", "")
            present = [n for n, _ in own if n in flat]
            subject = present[0] if present else own[0][0]
            if subject not in missing:
                continue
            before = signal
            for n in missing:
                signal = re.sub(
                    re.escape(n) + r"\s*[（(]\s*(?:首板|\d+\s*连板|\d+\s*板)\s*[）)]",
                    n,
                    signal,
                )
                signal = re.sub(
                    re.escape(n) + r"\s*(?:首板|\d+\s*连板|\d+\s*板)",
                    n,
                    signal,
                )
            signal = re.sub(r"晋级\s*(?:首板|\d+\s*连板|\d+\s*板|连板)", "晋级", signal)
            signal = _tidy_signal(signal)
            if signal == before:
                continue
            item["signal"] = signal
            board_cleaned.append(
                {
                    "bucket": bucket,
                    "theme": str(item.get("theme") or "").strip() or bucket,
                    "subject": subject,
                    "signal_before": before,
                    "signal_after": signal,
                }
            )
    board_fixed: List[Dict[str, Any]] = []
    for bucket, rows in focus.items():
        if bucket == "外溢":
            continue
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            signal = str(item.get("signal") or "").strip()
            if not signal:
                continue
            own = [
                str(st.get("name") or "").replace(" ", "").strip()
                for st in item.get("stocks") or []
                if isinstance(st, dict) and st.get("name")
            ]
            before = signal
            for name in own:
                board = int(boards.get(name) or 0)
                if board <= 0:
                    continue
                correct = "首板" if board == 1 else f"{board}连板"
                signal = re.sub(
                    re.escape(name) + r"\s*[（(]\s*(?:首板|\d+\s*连板|\d+\s*板)\s*[）)]",
                    f"{name}（{correct}）",
                    signal,
                )
                # 2026-12-15 审计 P1-5：已涨停的票不得写「若晋级首板」。
                if "晋级首板" in signal:
                    signal = re.sub(r"晋级\s*首板", "继续晋级", signal)
            signal = _tidy_signal(signal)
            if signal == before:
                continue
            item["signal"] = signal
            board_fixed.append(
                {
                    "bucket": bucket,
                    "theme": str(item.get("theme") or "").strip() or bucket,
                    "signal_before": before,
                    "signal_after": signal,
                }
            )
    if dropped:
        print(
            f"focus: signal 点到的票不在本条票池，已剔名 {len(dropped)} 处 "
            + "、".join(f"{d['theme']}→{'/'.join(d['names'])}" for d in dropped),
            file=sys.stderr,
        )
    if added:
        print(
            f"focus: signal 点到的同题材龙头已补回票池 {len(added)} 只 "
            + "、".join(f"{d['theme']}→{d['name']}" for d in added),
            file=sys.stderr,
        )
    if filled:
        print(
            f"focus: signal 缺主语/板数已补 {len(filled)} 处 "
            + "、".join(f"{d['theme']}→{d['subject']}({d['board']})" for d in filled),
            file=sys.stderr,
        )
    if board_cleaned:
        print(
            f"focus: 涨停（池未收录）票的信号已去板数 {len(board_cleaned)} 处 "
            + "、".join(f"{d['theme']}→{d['subject']}" for d in board_cleaned),
            file=sys.stderr,
        )
    if board_fixed:
        print(
            f"focus: 已涨停票的 signal 板数写法已修正 {len(board_fixed)} 处",
            file=sys.stderr,
        )
    if dropped or filled or board_cleaned or board_fixed:
        _save_focus_prune(payload, dropped, filled, board_cleaned, board_fixed)


def _check_turnover_wording(payload: Dict[str, Any], read: Any) -> None:
    """2026-12-22 审计 P1-3：成交额方向词必须与量差同号。

    只当哨兵：breadth.turnover_change 为正（放量）时正文出现「缩量」，或为负时
    出现「放量」，记一条 WARNING 供复盘，不改正文（措辞由提示词约束）。
    """
    if not isinstance(read, dict):
        return
    try:
        breadth = (build_model_input(payload).get("breadth") or {})
        sub_text = str(breadth.get("turnover_change") or "")
    except Exception:  # noqa: BLE001 - 取不到量差就不检查
        return
    hit = re.search(r"([+-]?\d[\d,]*)\s*亿", sub_text)
    if not hit:
        return
    try:
        change = float(hit.group(1).replace(",", ""))
    except ValueError:
        return
    wrong = "缩量" if change > 0 else ("放量" if change < 0 else None)
    if not wrong:
        return
    texts: List[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, str):
            texts.append(node)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(read)
    # 2026-12-23 验收：条件句里的「若放量站上…」是个股触发条件，不是大盘量能方向词，先剔再查。
    cond = re.compile(r"(?:若|如果|如|一旦|倘若)[^，。；！？\n]{0,16}?(?:放量|缩量)")
    for text in texts:
        if "20日均值" in text or "20日均量" in text or "较20日均" in text:
            continue
        if wrong in cond.sub("", text):
            print(
                f"turnover: 成交额较前日 {change:+.0f}亿，正文却写「{wrong}」：{text[:80]}",
                file=sys.stderr,
            )
    # 2026-12-24：缩量日写「放量修复」是最常见的错法，直接改成「缩量修复」；
    # 只改这一个固定搭配，不动「放量上攻」等题材名与个股条件句。
    if change < 0:
        def _fix(node: Any) -> Any:
            if isinstance(node, str):
                return node.replace("放量修复", "缩量修复")
            if isinstance(node, dict):
                for k in list(node):
                    node[k] = _fix(node[k])
            elif isinstance(node, list):
                for i in range(len(node)):
                    node[i] = _fix(node[i])
            return node
        _fix(read)


def _check_focus_contract(read: Any) -> None:
    """明日关注的硬合同：signal 必须带「若」触发条件，活跃档不得整档缺失。

    2026-12-22 晚报：主线机器人概念的 signal 写成「则需警惕板块退潮风险；否则主线延续。」
    （缺「若…」前提，读者不知道什么条件下退潮），且活跃档整档没有——两处都没有任何日志。
    残缺的条件句不印：以「则」「否则」开头、没有「若/如果」的句子，整句置空并告警，
    宁可只列票也不给一句没前提的话。活跃为空同样告警，不静默。
    """
    if not isinstance(read, dict):
        return
    focus = read.get("focus")
    if not isinstance(focus, dict):
        return
    bad = []
    for bucket in ("主线", "活跃", "潜伏"):
        for item in focus.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            signal = str(item.get("signal") or "").strip()
            if not signal:
                continue
            if "若" in signal or "如果" in signal:
                continue
            item["signal"] = ""
            bad.append(
                {
                    "bucket": bucket,
                    "theme": str(item.get("theme") or ""),
                    "signal": signal,
                }
            )
    if bad:
        print(
            "focus: signal 缺「若」触发条件，整句不印："
            + " · ".join(f"{x['bucket']}/{x['theme']}「{x['signal']}」" for x in bad),
            file=sys.stderr,
        )
    if not (focus.get("活跃") or []):
        print("focus: 活跃档为空（模型未给出题材）；本期不印活跃块", file=sys.stderr)


def _sanitize_focus_notes(payload: Dict[str, Any], read: Any) -> None:
    """清洗模型写在个股 note 里的时点与板数错误（2026-12-15 审计 P1-6）。

    - 首板票不可能「昨日已封板」，删掉该分句；
    - 晚报收盘后写，统一写「明日看溢价与承接」，不写「今日看…」。
    """
    if not isinstance(read, dict):
        return
    changed: List[str] = []
    for bucket, rows in (read.get("focus") or {}).items():
        if bucket == "外溢":
            continue
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                note = str(st.get("note") or "")
                if not note:
                    continue
                new = note
                tag = str(st.get("tag") or "")
                if "首板" in tag and "昨日已封板" in new:
                    new = re.sub(r"昨日已封板[，,、]?", "", new)
                new = new.replace("今日看溢价", "明日看溢价").replace("今日看承接", "明日看承接")
                new = re.sub(r"^[，,、\s]+", "", new).strip()
                if new != note:
                    st["note"] = new
                    changed.append(str(st.get("name") or ""))
    if changed:
        print("focus: 个股 note 时点/板数已清洗 " + "、".join(changed), file=sys.stderr)


_BOARD_TAG_RE = re.compile(r"^(?:首板|\d+连板|\d+板|\d+天\d+板)$")


def _drop_promotion(text: str) -> str:
    """非涨停票不写「晋级」「溢价」：删掉含这两个词的分句（12-18 审计 P1-5）。"""
    if not text or not any(k in text for k in ("晋级", "溢价")):
        return text
    parts = re.split(r"([，,；;。])", text)
    out = []
    for i in range(0, len(parts), 2):
        seg = parts[i]
        sep = parts[i + 1] if i + 1 < len(parts) else ""
        if "晋级" in seg or "溢价" in seg:
            continue
        out.append(seg + sep)
    new = "".join(out).strip("，,；; ")
    return new or "明日看承接与量能"


def _canonical_board_label(boards: int) -> str:
    return "首板" if boards <= 1 else f"{boards}连板"


def _normalize_board_tags(payload: Dict[str, Any], read: Any) -> None:
    """首板/连板标注只认当日涨停池，不认涨幅或模型记忆（2026-12-17 审计 P1-3/P1-8）。

    20cm 票 +16% 不是涨停；涨停池里的票按涨停池的连板数统一写法。
    """
    if not isinstance(read, dict):
        return
    zt_rows = zt_pool.normalize_rows(payload.get("em_zt") or [])
    zt_boards: Dict[str, int] = {}
    for r in zt_rows:
        nm = str(r.get("name") or "").strip()
        if not nm:
            continue
        try:
            zt_boards[nm] = max(int(r.get("boards") or 1), 1)
        except (TypeError, ValueError):
            zt_boards[nm] = 1
    if not zt_boards:
        return
    non_zt: set = set()
    changed: List[str] = []

    def _fix_signal(text: str, name: str) -> str:
        new = text
        new = re.sub(r"（首板）\s*（首板）", "（首板）", new)
        new = re.sub(r"\(首板\)\s*\(首板\)", "(首板)", new)
        if name and name not in zt_boards:
            for pat in (r"（首板）", r"\(首板\)", r"（\d+连板）", r"（\d+板）"):
                new = re.sub(pat, "", new)
        return new

    def _fix_stock(st: Dict[str, Any]) -> None:
        name = str(st.get("name") or "").strip()
        if not name:
            return
        old_tag = str(st.get("tag") or "").strip()
        parts = [p.strip() for p in re.split(r"[·・]", old_tag) if p.strip()]
        board_part = next((p for p in parts if _BOARD_TAG_RE.match(p)), "")
        others = [p for p in parts if p not in (board_part, "未在涨停池")]
        # 去重（保留原顺序）
        dedup: List[str] = []
        for p in others:
            if p not in dedup:
                dedup.append(p)
        if name in zt_boards:
            label = _canonical_board_label(zt_boards[name])
            new_parts = [label] + dedup
        else:
            non_zt.add(name)
            new_parts = dedup
        new_tag = " · ".join(new_parts)
        if new_tag != old_tag:
            st["tag"] = new_tag
            changed.append(name)
        sig = str(st.get("signal") or "")
        if sig:
            new_sig = _fix_signal(sig, name)
            if new_sig != sig:
                st["signal"] = new_sig
        if name not in zt_boards:
            # 2026-12-18 审计 P1-5：非涨停票不写「晋级」「溢价」（涨停状态以涨停池为准）。
            for key in ("note", "signal"):
                old_txt = str(st.get(key) or "")
                new_txt = _drop_promotion(old_txt)
                if old_txt and new_txt != old_txt:
                    st[key] = new_txt
                    changed.append(name)

    for bucket, rows in (read.get("focus") or {}).items():
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            if item.get("signal"):
                sig = str(item.get("signal") or "")
                new_sig = _fix_signal(sig, "")
                if new_sig != sig:
                    item["signal"] = new_sig
            for st in item.get("stocks") or []:
                if isinstance(st, dict):
                    _fix_stock(st)
    for item in read.get("watchlist") or []:
        if not isinstance(item, dict):
            continue
        if item.get("signal"):
            sig = str(item.get("signal") or "")
            new_sig = _fix_signal(sig, "")
            if new_sig != sig:
                item["signal"] = new_sig
        for st in item.get("stocks") or []:
            if isinstance(st, dict):
                _fix_stock(st)
    # 正文与 signal 里点到未涨停票的「（首板）」也去掉。
    if non_zt:
        def _strip_non_zt(text: str) -> str:
            new = text
            for nm in non_zt:
                new = new.replace(f"{nm}（首板）", nm).replace(f"{nm}(首板)", nm)
            return new
        for bucket, rows in (read.get("focus") or {}).items():
            for item in rows or []:
                if isinstance(item, dict) and item.get("signal"):
                    item["signal"] = _strip_non_zt(str(item.get("signal")))
        for item in read.get("watchlist") or []:
            if isinstance(item, dict) and item.get("signal"):
                item["signal"] = _strip_non_zt(str(item.get("signal")))
        for sec in read.get("sections") or []:
            if not isinstance(sec, dict) or not sec.get("p"):
                continue
            text = str(sec.get("p") or "")
            new = _strip_non_zt(text)
            if new != text:
                sec["p"] = new
    # 题材 signal 的主语是非涨停票时，同样不写「晋级」「溢价」。
    if non_zt:
        for _bucket, rows in (read.get("focus") or {}).items():
            for item in rows or []:
                if not isinstance(item, dict) or not item.get("signal"):
                    continue
                sig = str(item.get("signal") or "")
                hit_non = [nm for nm in non_zt if nm in sig]
                hit_zt = [nm for nm in zt_boards if nm in sig]
                if hit_non and not hit_zt:
                    new_sig = _drop_promotion(sig)
                    if new_sig != sig:
                        item["signal"] = new_sig
                        changed.append(hit_non[0])
    if changed:
        print("board tags: 按涨停池统一首板/连板标注 " + "、".join(dict.fromkeys(changed)), file=sys.stderr)


def _validate_headline(
    payload: Dict[str, Any], read: Any, model_input: Optional[Dict[str, Any]] = None
) -> None:
    """标题与宽度数据同向校验（2026-12-15 审计 P0-2）。

    涨跌比较前值下降时禁用「修复」「回升」「回暖」「反弹」。
    """
    if not isinstance(read, dict):
        return
    head = str(read.get("headline") or "").strip()
    if not head:
        return
    # 2026-12-16 红项：payload 顶层没有 breadth_history（只在模型输入里），
    # 原先恒空导致校验直接 return、从未生效（12-16 headline 含「修复」而涨跌比 27.7% < 39.7%）。
    bh = payload.get("breadth_history") or (model_input or {}).get("breadth_history") or {}
    today = (bh.get("today") or {}).get("up_ratio_pct")
    recent = bh.get("recent5") or []
    prev = recent[-2].get("up_ratio_pct") if len(recent) >= 2 and isinstance(recent[-2], dict) else None
    if today is None or prev is None:
        return
    try:
        t_val, p_val = float(today), float(prev)
    except (TypeError, ValueError):
        return
    if t_val >= p_val:
        return
    words = ("修复", "回升", "回暖", "反弹")
    if not any(w in head for w in words):
        return
    new = head
    if "宽度修复" in new:
        new = new.replace("宽度修复", "宽度走弱")
    else:
        for w in words:
            new = new.replace(w, "走弱")
    read["headline"] = new
    print(
        f"headline: 涨跌比 {t_val}% 低于前值 {p_val}%，标题由「{head}」改为「{new}」",
        file=sys.stderr,
    )


def _save_focus_prune(
    payload: Dict[str, Any],
    dropped: List[Dict[str, Any]],
    filled: Optional[List[Dict[str, Any]]] = None,
    board_cleaned: Optional[List[Dict[str, Any]]] = None,
    board_fixed: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """剔名留痕：写 ``data/focus_prune/<date>.json``。

    剔名只动 signal、不动 stocks，页面与 Markdown 上都看不出剔掉了谁。
    2026-12-10 的日志只有一句「已剔名 4 处」，事后无从核对剔掉的到底是不是
    真不在票池——所以把原句、被剔的票、剔后剩下的句子一起落盘。
    补主语（subject_filled）同理：记下补了哪只票、补前补后的句子。
    写不了只告警，不拖垮晚报。
    """
    day = _payload_date(payload)
    if not day:
        return
    path = Path("data") / "focus_prune" / f"{day}.json"
    data: Dict[str, Any] = {"date": day, "dropped": dropped}
    if filled:
        data["subject_filled"] = filled
    if board_cleaned:
        data["board_claims_removed"] = board_cleaned
    if board_fixed:
        data["board_claims_fixed"] = board_fixed
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:  # noqa: BLE001 - 留痕写不了不该拖垮晚报
        print(f"focus: 剔名留痕写不了: {exc}", file=sys.stderr)


def _attach_fund_note(payload: Dict[str, Any], read: Any) -> None:
    """给推荐票补一句业绩风险提示，只提示不拦票。

    数据来自 scripts/fundamentals.py（东财业绩报表，一次拉全市场）。取不到就
    什么都不写——宁可没有这一句，也不拿旧报告或 0 顶上。经营指标不参与排序、
    不做闸门：A 股炒的是预期和题材，业绩差常常正是弹性的来源。
    """
    try:
        import fundamentals as _fund
    except Exception:  # noqa: BLE001
        print("fund_note: 0 只（fundamentals 未就绪）", file=sys.stderr)
        return
    try:
        rows = _fund.load_or_fetch()
    except Exception:  # noqa: BLE001
        print("fund_note: 0 只（业绩面板拉取失败）", file=sys.stderr)
        return
    if not rows:
        print("fund_note: 0 只（业绩面板为空）", file=sys.stderr)
        return
    codes = _name_code_map(payload)
    filled = 0
    for _bucket, items in ((read or {}).get("focus") or {}).items():
        for item in items or []:
            if not isinstance(item, dict):
                continue
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                name = str(st.get("name") or "").replace(" ", "")
                code = str(st.get("code") or "").strip() or str(codes.get(name) or "")
                note = _fund.note_for(rows.get(code))
                if note:
                    st["fund_note"] = note
                    filled += 1
    if filled:
        print(f"fund_note: {filled} 只带业绩风险提示", file=sys.stderr)
    else:
        print("fund_note: 0 只（无票命中业绩行）", file=sys.stderr)


def _overflow_name(st: Any) -> str:
    return str(st.get("name") or "").replace(" ", "") if isinstance(st, dict) else ""


def _assert_no_overflow_overlap(
    pre_overlap: List[str], removed: List[str], overflow: List[Any]
) -> None:
    """外溢表剔除后的后置校验。

    pre_overlap 是剔除前快照中与主线/活跃/蓄势票池重名的票；removed 是剔除时实际
    删掉的票；overflow 是最终外溢表。三者对不上（快照里的票没被记入剔除名单，
    或仍留在最终外溢表里）就报错中止，不再静默放过。
    """
    done = set(removed)
    final_names = {
        _overflow_name(st)
        for x in overflow or []
        for st in (x.get("stocks") or [])
        if _overflow_name(st)
    }
    left = sorted(n for n in pre_overlap if n not in done or n in final_names)
    if left:
        raise RuntimeError(f"外溢表与主线票池重复：{left}")


_OVERFLOW_LOG_PATH = Path(__file__).resolve().parents[1] / "data" / "theme_gate_overflow.jsonl"


def _append_overflow_log(hits: List[Dict[str, Any]]) -> None:
    """把每次「概念外溢」命中追加进 JSONL：票、模型题材名、归属题材、强概念名单。

    写不进去不影响出报，只报一条 WARNING。
    """
    if not hits:
        return
    try:
        _OVERFLOW_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _OVERFLOW_LOG_PATH.open("a", encoding="utf-8") as fh:
            for row in hits:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"theme gate: 外溢日志写入失败：{exc}", file=sys.stderr)


def _mark_theme_overflow(payload: Dict[str, Any], read: Any) -> None:
    """给每只推荐票标一下题材归属有没有证据。

    只标注，不删票、不改推荐顺序：题材名既不在该股的强概念里，也不在它自己的
    sector／themes 里，就打上「概念外溢（不作推荐依据）」。一个标签都查不到时
    不动（fail-open）——索引没覆盖不等于这只票错了。

    2026-12-15 起，外溢票不再留在原题材的「主攻」位，统一移到独立的
    「概念外溢（不作推荐依据）」分区；它仍然保留，只是不再借用原题材当推荐理由。
    2026-12-22 起，外溢票的归属题材取该股同花顺强概念第一条（无覆盖时退回板块），
    同一只票只占一行；每次命中写入 data/theme_gate_overflow.jsonl。
    """
    concepts = payload.get("concepts") or {}
    codes = _name_code_map(payload)
    focus = (read or {}).get("focus") or {}
    overflow = focus.setdefault("外溢", [])
    flagged = []
    candidates: List[Any] = []
    for bucket in ("主线", "活跃", "潜伏"):
        rows = focus.get(bucket) or []
        kept_rows = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            theme = str(item.get("theme") or "").strip() or str(bucket)
            kept = []
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                name = str(st.get("name") or "").replace(" ", "")
                hit = concepts.get(codes.get(name) or "") or {}
                labels = [
                    c.get("name") or ""
                    for c in (hit.get("concepts") or [])
                    if c.get("name") and not _concept_is_weak(c.get("name") or "")
                ]
                labels += [str(x) for x in (st.get("themes") or []) if x]
                if str(st.get("sector") or "").strip():
                    labels.append(str(st.get("sector")))
                if not labels:
                    kept.append(st)
                    continue
                if _theme_match(theme, labels):
                    st["theme_flag"] = ""
                    kept.append(st)
                    continue
                st["theme_flag"] = "概念外溢（不作推荐依据）"
                st["overflow_from"] = theme
                st["role"] = ""
                flagged.append(f"{name}→{theme}")
                candidates.append((st, name, hit, theme, bucket))
            if kept:
                item["stocks"] = kept
                kept_rows.append(item)
        focus[bucket] = kept_rows

    # 模型自己写进「外溢」的条目也按同一口径归位：原题材名留作「外溢自」。
    for item in overflow:
        if not isinstance(item, dict):
            continue
        item_theme = str(item.get("theme") or "").strip()
        for st in item.get("stocks") or []:
            if not isinstance(st, dict):
                continue
            name = str(st.get("name") or "").replace(" ", "")
            hit = concepts.get(codes.get(name) or "") or {}
            if not str(st.get("overflow_from") or "").strip():
                st["overflow_from"] = item_theme
            if not str(st.get("theme_flag") or "").strip():
                st["theme_flag"] = "概念外溢（不作推荐依据）"
            candidates.append((st, name, hit, item_theme, "外溢"))

    # 2026-12-22 用户拍板：外溢票的归属题材改由数据决定——取该股同花顺强概念
    # 的第一条（F10 顺序，排除弱概念）；同花顺无覆盖时退回板块，再退回模型原题材。
    # 同一只票只占外溢表一行，跨题材重复的按票合并（P2-1 红太阳）。
    # 每次命中记一条 JSONL，供题材词表桥接复盘：模型写的题材名对不上同花顺
    # 词表的地方，就是词表缺口。
    overflow[:] = []
    grouped: Dict[str, Dict[str, Any]] = {}
    placed = set()
    hits: List[Dict[str, Any]] = []
    for st, name, hit, theme, bucket in candidates:
        strong = [
            str(c.get("name") or "")
            for c in (hit.get("concepts") or [])
            if c.get("name") and not _concept_is_weak(c.get("name") or "")
        ]
        sector = str(st.get("sector") or "").strip() or str(
            hit.get("sector") or ""
        ).strip()
        if strong:
            owner, owner_src = strong[0], "同花顺强概念"
        elif sector:
            owner, owner_src = sector, "板块"
        else:
            owner, owner_src = (theme or "未归类"), "模型题材"
        hits.append(
            {
                "date": str(payload.get("date") or (read or {}).get("date") or ""),
                "name": name,
                "code": codes.get(name) or "",
                "bucket": bucket,
                "model_theme": theme,
                "owner_theme": owner,
                "owner_source": owner_src,
                "strong_concepts": strong,
                "sector": sector,
            }
        )
        if name and name in placed:
            continue
        if name:
            placed.add(name)
        target = grouped.get(owner)
        if target is None:
            target = {"theme": owner, "signal": "", "stocks": []}
            grouped[owner] = target
            overflow.append(target)
        target["stocks"].append(st)
    _append_overflow_log(hits)
    focus["外溢"] = [x for x in overflow if x.get("stocks")]
    # 2026-12-18 审计 P1-6：进了主线/活跃/蓄势票池的票不再留在外溢表（海能达类）。
    # 12-19 复核整改：原断言在剔除之后才取交集，永远为空、形同虚设。改为两段式后置校验：
    # 先对剔除前的外溢表拍快照，记下「本应被剔除」的票；剔除完成后再核对这批票
    # 既已记入剔除名单，也确已不在最终外溢表里，否则直接报错中止。
    in_pool = set()
    for bucket in ("主线", "活跃", "潜伏"):
        for item in focus.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            for st in item.get("stocks") or []:
                nm = _overflow_name(st)
                if nm:
                    in_pool.add(nm)
    pre_overlap = sorted(
        {
            _overflow_name(st)
            for x in focus["外溢"]
            for st in (x.get("stocks") or [])
            if _overflow_name(st) in in_pool
        }
    )
    removed = []
    for x in focus["外溢"]:
        kept = []
        for st in x.get("stocks") or []:
            nm = _overflow_name(st)
            if nm and nm in in_pool:
                removed.append(nm)
                continue
            kept.append(st)
        x["stocks"] = kept
    focus["外溢"] = [x for x in focus["外溢"] if x.get("stocks")]
    if removed:
        print(
            "theme gate: 已进主线票池的票从外溢表剔除 " + "、".join(dict.fromkeys(removed)),
            file=sys.stderr,
        )
    _assert_no_overflow_overlap(pre_overlap, removed, focus["外溢"])
    if flagged:
        print("theme gate: 标注概念外溢 " + " · ".join(flagged), file=sys.stderr)


_AI_TRACE_DIR = ("data", "ai_trace")

# 一位两位的整数满地都是（0、1、5、13），拿它们比对等于必然命中，覆盖率就废了。
# 带小数的、三位以上的整数才有辨识度：352 家涨停、18.7%、4.873。
_FINGERPRINT_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _fingerprints(text: str, limit: int = 60) -> List[str]:
    """从一块输入里抽可核对的数字指纹，按出现顺序去重。"""
    out: List[str] = []
    for m in _FINGERPRINT_RE.finditer(text or ""):
        tok = m.group(0)
        head = tok.lstrip("-")
        if "." not in head and len(head) < 3:
            continue
        if tok not in out:
            out.append(tok)
        if len(out) >= limit:
            break
    return out


# 日期、时刻、纯数字串不作名称指纹：它们出现在正文里也说明不了用了哪一块。
_SKIP_NAME_RE = re.compile(r"^[\d\-:/.\s]+$")


def _names(value: Any, limit: int = 40) -> List[str]:
    """一块输入里的名称指纹：题材名、个股名、板块名、阶段名这类字符串值。

    名称比数字可靠得多：正文写「机器人线」「费城半导体」就是用了那一块，而
    「涨停 9 家」里的 9 是一位数，拿它比对等于必然命中。键名不算，只取值。
    """
    out: List[str] = []

    def walk(v: Any) -> None:
        if len(out) >= limit:
            return
        if isinstance(v, str):
            t = v.strip()
            if len(t) >= 2 and not _SKIP_NAME_RE.match(t) and t not in out:
                out.append(t)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(value)
    return out


def _input_coverage(model_input: Dict[str, Any], body: str) -> List[Dict[str, Any]]:
    """每一块输入被模型正文用到了多少：名称优先，数字补充。

    这是「模型对某一块保持静默」的可观测抓手：某块长期 0 命中，说明它要么没被
    读到、要么被判定无关——两种情况都该在优化时看一眼，而不是继续白喂。

    只做字符串比对，不下结论，也不能当精确使用率看：
    - 名称命中是较强的证据（正文点了这个题材/个股/因子名）；
    - 数字命中较弱（模型常把 4.877 写成 4.87，或只写方向不写数）；
    - 主命中率把两者合起来算，两列明细仍分开印：只按名称算会把「名称没提、
      数字提了」的块误标成 0 命中（如板块强度那块只写了涨幅）。
    按命中率升序排，最靠前的就是这一期最被忽略的块。
    """
    rows: List[Dict[str, Any]] = []
    for key, value in (model_input or {}).items():
        if str(key).startswith("_"):
            continue
        # 标量块（date、settled 这类元信息）没有可核对的实体，永远 0 命中，
        # 留在表里只会污染「哪块被忽略」的判断。
        if not isinstance(value, (dict, list)):
            continue
        names = _coverage_names(key, value)
        nums = _fingerprints(json.dumps(value, ensure_ascii=False))
        nh = sum(1 for t in names if t in body)
        mh = sum(1 for t in nums if _num_in_text(t, body))
        total = len(names) + len(nums)
        ratio: Optional[float] = round((nh + mh) / total, 3) if total else None
        rows.append(
            {
                "key": key,
                "names": len(names),
                "names_hit": nh,
                "numbers": len(nums),
                "numbers_hit": mh,
                "ratio": ratio,
            }
        )
    rows.sort(key=lambda r: (r["ratio"] if r["ratio"] is not None else -1.0))
    return rows


def _macro_hits(body: str, macro: Dict[str, Any]) -> List[Dict[str, Any]]:
    """输入里的外部因子，在模型正文里出现了没有：只做字符串比对，不下判断。

    这是「模型到底用没用这组数」唯一可靠的机械抓手：4.873、-5.6 这种数它编不
    出来，出现就是读到了输入那一项。反过来「没出现」不等于「没用」——模型可能
    只写方向（「美债收益率继续走低」）不写数值，那正是要人看一眼的地方，所以
    名称与数值分开记两列，别合成一个布尔值。
    """
    hits: List[Dict[str, Any]] = []
    for x in macro.get("items") or []:
        name = str(x.get("name") or "")
        prints: List[str] = []
        value = x.get("value")
        if isinstance(value, (int, float)):
            # 两位小数与原文都试：模型常把 8794.9454 写成 8794.95。
            prints.append(f"{value:.2f}")
            prints.append(str(value))
        elif value is not None:
            prints.append(str(value))
        if x.get("bp") is not None:
            prints.append(f"{abs(float(x['bp'])):.1f}")
        if x.get("pct") is not None:
            # 2026-12-30：正文写「费城半导体前夜下跌1.94%」引的是 pct，不是 value/bp；
            # 旧口径只比 value/bp，把真实引用判成没引。pct 两位小数（带符号与不带符号）都认。
            try:
                _pct = float(x["pct"])
            except (TypeError, ValueError):
                _pct = None
            if _pct is not None:
                prints.append(f"{_pct:.2f}")
                prints.append(f"{abs(_pct):.2f}")
        hits.append(
            {
                "name": name,
                "named": bool(name) and name in body,
                "value_hit": [
                    t for t in dict.fromkeys(prints) if t and _num_in_text(t, body)
                ],
            }
        )
    return hits


# 2026-12-30：三块引用（strength_trend/overseas/external_macro）落位。
# 12-29 只在提示词里加了引用要求，12-30 首验 overseas 仍 0 命中、strength_trend/external_macro
# 只各剩 1 个数字命中——约束不是校验。改法：模型把三句写进 block_refs 字段（模型选哪条、
# 怎么措辞），代码原样接在对应段落末尾；字段缺了用模板句兜底（只陈述输入里已有的名称与
# 数字，不替模型做判断）；正文已引用过的不重复拼。逐块来源写进 ai_trace.block_refs。
_BLOCK_REF_KEYS = ("strength_trend", "overseas", "external_macro")
_BLOCK_REF_TARGET = {
    "strength_trend": "盘面总结",
    "overseas": "趋势展望",
    "external_macro": "趋势展望",
}


def _num_in_text(tok: str, body: str) -> bool:
    """数字指纹在正文里独立出现：前后不能紧挨数字或小数点。

    旧口径是子串比对：「1.2」（美债 bp）会命中「1.25 万亿」，把假命中算成引用了。
    负号兼容正文里的 U+2212。
    """
    if not tok or not body:
        return False
    text = body.replace("\u2212", "-")
    if tok.startswith("-"):
        pattern = r"(?<![0-9])" + re.escape(tok) + r"(?![0-9.])"
    else:
        pattern = r"(?<![0-9.])" + re.escape(tok) + r"(?![0-9.])"
    return re.search(pattern, text) is not None


def _coverage_names(key: str, value: Any) -> List[str]:
    """一块输入里的名称指纹。

    overseas 是「组名 → 指数名 → 涨跌幅」的映射，指数名是键不是值；旧口径只抓值
    （抓到的全是「+1.01%」这类涨跌幅字符串），名称命中永远对不上「点了哪个指数」。
    这里对 overseas 取二级键（指数名）当名称指纹，其余块仍用 _names。
    """
    if key == "overseas" and isinstance(value, dict):
        out: List[str] = []
        for v in value.values():
            if isinstance(v, dict):
                for name in v:
                    t = str(name).strip()
                    if len(t) >= 2 and t not in out:
                        out.append(t)
        return out[:40]
    return _names(value)


def _clean_block_refs(raw: Any) -> Dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, str] = {}
    for k in _BLOCK_REF_KEYS:
        v = raw.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = re.sub(r"\s+", " ", v.strip())[:120]
    return out


def _block_nonempty(key: str, value: Any) -> bool:
    if key == "external_macro":
        return bool(isinstance(value, dict) and (value.get("items") or []))
    if key == "strength_trend":
        return bool(
            isinstance(value, dict)
            and ((value.get("strengthening") or []) or (value.get("weakening") or []))
        )
    if key == "overseas":
        return bool(
            isinstance(value, dict)
            and any(isinstance(v, dict) and v for v in value.values())
        )
    return bool(value)


def _block_cited(key: str, value: Any, body: str) -> bool:
    names = _coverage_names(key, value)
    nums = _fingerprints(json.dumps(value, ensure_ascii=False))
    if any(t and t in body for t in names):
        return True
    return any(_num_in_text(t, body) for t in nums)


def _fmt_num(x: Any) -> str:
    """原样短写：1.18 写 1.18、1.1 写 1.1，不补零（补零后与输入指纹对不上）。"""
    try:
        return f"{float(x):g}"
    except (TypeError, ValueError):
        return ""


def _block_ref_fallback(key: str, value: Any) -> str:
    """模型没填 block_refs 时的兜底句：只用输入里已有的名称与数字，不写判断。"""
    if key == "strength_trend" and isinstance(value, dict):
        bits: List[str] = []
        for side, word, cmp_word in (
            ("strengthening", "收正", "高于"),
            ("weakening", "收跌", "低于"),
        ):
            rows = value.get(side) or []
            if not rows or not isinstance(rows[0], dict):
                continue
            r = rows[0]
            name = str(r.get("name") or "").strip()
            try:
                gap = _fmt_num(abs(float(r.get("gap"))))
            except (TypeError, ValueError):
                gap = ""
            try:
                run = abs(int(r.get("run") or 0))
                days = int(r.get("days") or 0)
            except (TypeError, ValueError):
                run, days = 0, 0
            if not name or not gap:
                continue
            if days >= 3 and run >= 1:
                bits.append(
                    f"{name}连续 {run} 天{word}、今日{cmp_word}区间均值 {gap} 个百分点"
                )
            else:
                bits.append(f"{name}今日{cmp_word}区间均值 {gap} 个百分点")
        return ("板块层面，" + "；".join(bits) + "。") if bits else ""
    if key == "overseas" and isinstance(value, dict):
        bits = []
        for grp, v in value.items():
            if not isinstance(v, dict) or not v:
                continue
            name, pct = next(iter(v.items()))
            label = str(grp)
            if "亚太" in label:
                bits.append(f"亚太同日{name} {pct}")
            elif "美股" in label:
                bits.append(f"美股前夜{name} {pct}")
            elif "期指" in label:
                bits.append(f"期指（发报时点）{name} {pct}")
        return ("外盘方面，" + "，".join(bits) + "。") if bits else ""
    if key == "external_macro" and isinstance(value, dict):
        items = [x for x in (value.get("items") or []) if isinstance(x, dict)]
        picked: List[str] = []
        by_name = {str(x.get("name") or ""): x for x in items}
        order = [by_name.get("美债10年")] + [
            x for x in items if x.get("name") != "美债10年"
        ]
        for x in order:
            if not x:
                continue
            name = str(x.get("name") or "").strip()
            if not name:
                continue
            if name == "美债10年" and x.get("bp") is not None:
                try:
                    picked.append(f"{name} {float(x['bp']):+.1f}bp")
                except (TypeError, ValueError):
                    pass
            elif isinstance(x.get("value"), (int, float)):
                unit = str(x.get("unit") or "")
                pct = x.get("pct")
                tail = ""
                if isinstance(pct, (int, float)):
                    tail = f"（{pct:+.2f}%）"
                picked.append(f"{name} {float(x['value']):.2f}{unit}{tail}")
            if len(picked) >= 2:
                break
        return ("明早外部变量：" + "、".join(picked) + "。") if picked else ""
    return ""


def _finish_ref_sentence(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "").strip()).strip("；;，, ")
    if not t:
        return ""
    if len(t) > 118:
        t = t[:118].rstrip("；;，, ")
    if t[-1] not in "。！？!?":
        t += "。"
    return t


def _apply_block_refs(read: Any, model_input: Any) -> "tuple[Any, List[Dict[str, str]]]":
    """把三块引用落进正文：模型句优先、模板兜底、已引用不重复。

    返回 (read, trace)。trace 逐块记 source：
    model_body（正文已引用）、model_field（block_refs 模型句）、fallback（代码模板句）、
    dup_in_body（模型句与正文重复）、skipped（兜底句为空）。
    """
    trace: List[Dict[str, str]] = []
    if not isinstance(read, dict) or not read:
        return read, trace
    sections = [dict(s) for s in (read.get("sections") or []) if isinstance(s, dict)]
    if not sections:
        return read, trace
    body = " ".join(str(s.get("p") or "") for s in sections)
    body += " " + str(read.get("risk") or "")
    body += " " + json.dumps(read.get("watch") or [], ensure_ascii=False)
    refs = read.get("block_refs") if isinstance(read.get("block_refs"), dict) else {}
    changed = False
    for key in _BLOCK_REF_KEYS:
        value = (model_input or {}).get(key) if isinstance(model_input, dict) else None
        if not _block_nonempty(key, value):
            continue
        if _block_cited(key, value, body):
            trace.append({"key": key, "source": "model_body", "sentence": "", "target": ""})
            continue
        sentence = _finish_ref_sentence(str(refs.get(key) or ""))
        source = "model_field"
        if not sentence:
            sentence = _finish_ref_sentence(_block_ref_fallback(key, value))
            source = "fallback"
        if not sentence:
            trace.append({"key": key, "source": "skipped", "sentence": "", "target": ""})
            continue
        if sentence in body:
            trace.append(
                {"key": key, "source": "dup_in_body", "sentence": sentence, "target": ""}
            )
            continue
        head = _BLOCK_REF_TARGET.get(key) or ""
        idx = next(
            (i for i, s in enumerate(sections) if head and head in str(s.get("h") or "")),
            None,
        )
        if idx is None:
            idx = len(sections) - 1
        p = str(sections[idx].get("p") or "").strip()
        sections[idx]["p"] = (p + sentence) if p else sentence
        body += " " + sentence
        changed = True
        trace.append(
            {
                "key": key,
                "source": source,
                "sentence": sentence,
                "target": str(sections[idx].get("h") or ""),
            }
        )
    out = dict(read)
    if changed:
        out["sections"] = sections
    out["block_refs_trace"] = trace
    return out, trace


def _save_ai_trace(
    payload: Dict[str, Any], read: Any, model_input: Optional[Dict[str, Any]] = None
) -> None:
    """把这一期喂进去的外部因子和模型写出来的四段一起落盘，供事后核对。

    2026-12-11 加：外部因子改成「只作参考输入」之后，模型用不用它没有任何记录，
    事后只能从页面正文反推，而正文看不出「这个数是输入给的还是模型自己想的」。
    这里只存事实——输入是什么、答了什么、输入的数值有没有出现在正文里——不参与
    取舍，也不影响页面。落盘失败只告警：它是核对用的，不是产物。
    """
    date = _payload_date(payload)
    if not date or not isinstance(read, dict) or not read:
        return
    macro_in = _external_macro_input(payload)
    sections = [
        {"h": x.get("h"), "p": x.get("p")}
        for x in (read.get("sections") or [])
        if isinstance(x, dict)
    ]
    body = " ".join(str(x.get("p") or "") for x in sections)
    body += " " + str(read.get("risk") or "")
    body += " " + json.dumps(read.get("watch") or [], ensure_ascii=False)
    hits = _macro_hits(body, macro_in)
    coverage = _input_coverage(model_input or {}, body)
    try:
        folder = os.path.join(*_AI_TRACE_DIR)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{date}.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "date": date,
                    "external_macro": macro_in,
                    "macro_hits": hits,
                    "input_bytes": len(
                        json.dumps(model_input or {}, ensure_ascii=False)
                    ),
                    "input_coverage": coverage,
                    # 整份输入原样留一份：没有它，覆盖率对不上号，也没法复盘
                    # 「当时它到底看到了什么」。一天约 13 KB，250 天 3 MB 量级。
                    "model_input": model_input or {},
                    "headline": read.get("headline") or "",
                    "sections": sections,
                    "risk": read.get("risk") or "",
                    "watch": read.get("watch") or [],
                    # 2026-12-15：watch 回检也要留痕，否则仓库里看不到 review 结论。
                    "review": read.get("review") or [],
                    # 2026-12-30：三块引用落位留痕（model_body/model_field/fallback）。
                    "block_refs": read.get("block_refs_trace") or [],
                },
                fh,
                ensure_ascii=False,
                indent=1,
            )
    except Exception as exc:  # noqa: BLE001 - 留痕失败不该挡出报
        print(f"ai trace: 落盘失败 ({exc})", file=sys.stderr)
        return
    named = sum(1 for x in hits if x["named"])
    valued = sum(1 for x in hits if x["value_hit"])
    silent = [r["key"] for r in coverage if r["ratio"] == 0]
    print(
        f"ai trace: {path} (外部因子 {len(hits)} 项，名称命中 {named}，数值命中 {valued}；"
        f"输入 {len(coverage)} 块，0 命中 {len(silent)} 块"
        + (f"：{'、'.join(silent[:6])}" if silent else "")
        + ")",
        file=sys.stderr,
    )
    refs = read.get("block_refs_trace") or []
    if refs:
        print(
            "ai trace: block_refs "
            + " ".join(f"{r.get('key')}={r.get('source')}" for r in refs),
            file=sys.stderr,
        )


def _save_verify_rows(payload: Dict[str, Any], read: Any) -> None:
    """把明日关注的票落盘到 data/verify/<date>.json，供次日回验。

    六类字段分两种口径（2026-12-11 验收偏差 2）：

    * 行情类（换手率、量比、今日量/20 日均量）与业绩类（营收同比、净利同比、
      毛利率）按代码取，对**每只**推荐票都回填——它们与是否上龙虎榜无关。原先
      一律从 ``lhb`` 条目取，12-11 的 12 只推荐票里 7 只四项全空；
    * 龙虎榜类（净额、净买/流通市值、席位类型、席位买入占比）只有上榜票才有。
      未上榜写 ``null`` 并标 ``lhb_listed=false``，不写空字符串：读者要能分清
      「没有这个数」与「数是 0」。

    取不到的行情或业绩写 ``null``，不填 0、不拿别的票的值顶替。同一天重跑整份
    覆盖：2026-12-15 晚报跑了两次，按 (code, date) 去重把第一轮已不在最终名单
    里的我武生物留了下来，次日回验会多算一只读者没看到的票。
    """
    date = _payload_date(payload)
    if not date:
        return
    codes = _name_code_map(payload)
    lhb: Dict[str, Any] = {}
    for x in (payload.get("lhb") or {}).get("items") or []:
        if isinstance(x, dict):
            lhb[str(x.get("code") or "")] = x

    picked: List[Tuple[str, str, str, Dict[str, Any]]] = []
    seen = set()
    for bucket, items in ((read or {}).get("focus") or {}).items():
        for item in items or []:
            if not isinstance(item, dict):
                continue
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                name = str(st.get("name") or "").replace(" ", "")
                code = str(st.get("code") or "").strip() or str(codes.get(name) or "")
                if len(code) != 6 or code in seen:
                    continue
                seen.add(code)
                picked.append((bucket, name, code, st))
    if not picked:
        print(
            "verify: 0 rows, focus 里没有可回验的票，data/verify/%s.json 未生成" % date,
            file=sys.stderr,
        )
        return

    # 行情：一次批量取（每 40 只一个请求），非龙虎榜票也要有换手率与量比。
    try:
        quotes = _quote_extras([code for _, _, code, _ in picked]) or {}
    except Exception as exc:  # noqa: BLE001 - 行情取不到就留空，不挡落盘
        print(f"verify: 行情批量取失败 {exc}", file=sys.stderr)
        quotes = {}
    # 业绩：一次读全市场一期（fundamentals 自带缓存），取不到就是空。
    try:
        import fundamentals as _fund  # noqa: PLC0415 - 与 _fund_note 同一处局部导入

        books = _fund.load_or_fetch() or {}
    except Exception as exc:  # noqa: BLE001
        print(f"verify: fundamentals 未就绪 {exc}", file=sys.stderr)
        books = {}

    rows = []
    for bucket, name, code, st in picked:
        q = quotes.get(code) or {}
        ref = lhb.get(code) or {}
        book = books.get(code) or {}
        turnover = f"{q['turnover']:.2f}%" if q.get("turnover") is not None else None
        vol_ratio = f"{q['vol_ratio']:.2f}" if q.get("vol_ratio") is not None else None
        vol_vs_ma20 = None
        hand = q.get("vol_hand")
        if hand:
            ma = _vol_ma20(code, str(q.get("date") or date))
            if ma:
                vol_vs_ma20 = f"{hand / ma:.2f}"
        rows.append(
            {
                "date": date,
                "name": name,
                "code": code,
                "bucket": bucket,
                "theme_flag": st.get("theme_flag") or "",
                # 龙虎榜类：未上榜写 null，并用 lhb_listed 说明是「没有这个数」。
                "lhb_listed": bool(ref),
                "net": ref.get("net") or None,
                "net_pct_fmcap": ref.get("net_pct_fmcap") or None,
                "seat_kind": ref.get("seat_kind") or None,
                "seat_buy_pct": ref.get("seat_buy_pct") or None,
                # 行情类：每只票都有，取不到才是 null。
                "turnover": turnover,
                "vol_ratio": vol_ratio,
                "vol_vs_ma20": vol_vs_ma20,
                # 业绩类：东财一期，report 标明哪一期，不拿别的期顶替。
                "rev_yoy": book.get("ystz"),
                "profit_yoy": book.get("sjltz"),
                "gross_margin": book.get("xsmll"),
                "report": book.get("report") or "",
            }
        )
    folder = os.path.join("data", "verify")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{date}.json")
    old = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            old = data.get("rows", data) if isinstance(data, dict) else data
        except Exception:  # noqa: BLE001
            old = []
    old = [r for r in old if isinstance(r, dict)]
    merged = [r for r in old if r.get("date") != date] + rows
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"rows": merged}, fh, ensure_ascii=False, indent=1)
    n_quote = sum(1 for r in rows if r.get("turnover") is not None)
    n_book = sum(1 for r in rows if r.get("profit_yoy") is not None)
    n_lhb = sum(1 for r in rows if r.get("lhb_listed"))
    print(
        f"verify: 落盘 {len(rows)} 只（行情 {n_quote}、业绩 {n_book}、"
        f"龙虎榜 {n_lhb}） -> {path}",
        file=sys.stderr,
    )


def _unify_from_high(payload: Dict[str, Any]) -> None:
    """面板票的 from_high 一律改用本地 60 日收盘口径。

    第三方模板那一列口径不明（很可能含当日最高价），与本地收盘口径并列时，
    同一只票会出现两个数（2026-12-04 拓维信息 −0.4% 与 −4.4%）。这里统一按
    本地收盘序列重算；取不到日线的写 None，不回填源站值。
    """
    rows = []
    for block in (payload.get("filter") or {}).values():
        rows.extend(r for r in (block.get("rows") or []) if isinstance(r, dict))
    if not rows:
        print("from_high: 0 只（无面板票），不改口径", file=sys.stderr)
        return
    ok = 0
    for row in rows:
        code = str(row.get("code") or "").strip()
        hit = None
        if len(code) == 6:
            hit, _reason = _kline_60_with_retry(code)
        val = (hit or {}).get("from_high")
        row["from_high60"] = val
        row["from_high"] = val
        name = str(row.get("name") or "").replace(" ", "")
        pos = (payload.get("focus_pos") or {}).get(name)
        if isinstance(pos, dict):
            pos["from_high"] = val
        ok += 1 if val else 0
    print(f"from_high: 面板 {ok}/{len(rows)} 只用本地收盘口径，其余留空", file=sys.stderr)


def _sort_lhb_by_ratio(payload: Dict[str, Any]) -> None:
    """龙虎榜按净买/流通市值排序，绝对净额只作展示。

    绝对净额奖励的是市值，不是资金强度：华胜天成净买/市值 0.86% 被写成
    「介入深」，荣联 3.57% 反而排在后面。这里把排序键换成比例，拿不到比例
    的票排在末尾，不猜。
    """
    items = (payload.get("lhb") or {}).get("items") or []
    if not items:
        return

    def key(x: Any) -> float:
        try:
            return -float(str(x.get("net_pct_fmcap") or "").rstrip("%"))
        except ValueError:
            return 1e9

    items.sort(key=key)


def _align_signal_with_position(read: Any, pos: Dict[str, Any]) -> None:
    """已在 60 日最高收盘的票，signal 不得再写「站上/突破前期平台」。"""
    for bucket in ((read or {}).get("focus") or {}).values():
        for item in bucket or []:
            if not isinstance(item, dict):
                continue
            signal = str(item.get("signal") or "").strip()
            if not signal:
                continue
            own = [str(st.get("name") or "").strip() for st in item.get("stocks") or [] if isinstance(st, dict)]
            subject = next((n for n in own if n and n in signal), own[0] if own else "")
            p = pos.get(subject) or {}
            raw = str(p.get("from_high") or "").replace("%", "").replace("+", "").strip()
            try:
                from_high = float(raw)
            except (TypeError, ValueError):
                continue
            if from_high < -0.5:
                continue
            new = re.sub(r"若放量站上[^，,。；;]*", "若继续放量走强", signal)
            new = re.sub(r"若[^，,。；;]*(?:突破|站上)[^，,。；;]*", "若继续放量走强", new)
            if new != signal:
                item["signal"] = _tidy_signal(new)


def _fill_focus_position(payload: Dict[str, Any], read: Any) -> None:
    """给明日关注里不在三张面板的票补 60 日位置。

    面板免费只给前 5，模型从题材 members 选的票大多不在里面，页面上就少了
    60日涨幅与距60日高点两项。这里按代码取日线现算，已有的一律不覆盖。
    """
    pos = payload.setdefault("focus_pos", {})
    focus = (read or {}).get("focus") or {}
    if not focus:
        return
    # 补涨票来自题材池完整成员，当日不在涨停池，龙虎榜／三张面板／涨停明细卡／
    # 涨停池四个代码来源一个都不命中，下面的按名取数会静默跳过，页面上就只剩
    # 一个名字（2026-12-09 三只全是这样）。筛选阶段已经算过这三项，直接并进来，
    # 不重复取数、口径同源。
    for pb_rows in (payload.get("mainline_pullback") or {}).values():
        for r in pb_rows or []:
            pb_name = str(r.get("name") or "").replace(" ", "")
            if not pb_name or pb_name in pos:
                continue
            pos[pb_name] = {
                "gain60": r.get("gain60"),
                "from_high": r.get("from_high"),
                "today": r.get("today"),
            }
    codes = _name_code_map(payload)
    missing = 0

    counts = {"ok": 0, "net_error": 0, "short_history": 0, "bad_code": 0}

    def merge(name: str, code: str, keep: set) -> None:
        """取日线，把缺的补上。keep 里的字段不覆盖——面板那份是源站原值。"""
        nonlocal missing
        hit, reason = _kline_60_with_retry(code)
        counts[reason] += 1
        if not hit:
            missing += 1
            return
        cur = dict(pos.get(name) or {})
        for key, val in hit.items():
            if key not in keep and val:
                cur[key] = val
        pos[name] = cur

    # 面板票的 60 日两项是源站原值，只补今日涨幅，不重算。
    for block in (payload.get("filter") or {}).values():
        for row in block.get("rows") or []:
            name = str(row.get("name") or "").replace(" ", "")
            code = str(row.get("code") or "").strip()
            if name and len(code) == 6 and not (pos.get(name) or {}).get("today"):
                merge(name, code, {"gain60", "from_high"})

    # 模型选的票三项都缺，全补。
    for bucket in focus.values():
        for item in bucket or []:
            for st in item.get("stocks") or []:
                name = str(st.get("name") or "").replace(" ", "")
                if not name:
                    continue
                cur = pos.get(name) or {}
                if all(cur.get(k) for k in ("today", "gain60", "from_high")):
                    continue
                code = codes.get(name)
                if not code:
                    continue
                merge(name, code, set())

    _align_signal_with_position(read, pos)
    if missing or counts["ok"]:
        print(
            f"focus_pos: 未取到日线 {missing} 只"
            f"（net_error={counts['net_error']}, short_history={counts['short_history']}"
            f", bad_code={counts['bad_code']}），取到 {counts['ok']} 只",
            file=sys.stderr,
        )
    if counts["net_error"]:
        print(
            f"::warning::focus_pos: {counts['net_error']} 只因子线接口网络错误未取到，"
            f"已退避重试 {len(_KLINE_RETRY_DELAYS)} 次",
            file=sys.stderr,
        )


_PCT_2PLUS_RE = re.compile(r"(\d+\.\d{2,})%")
# 活跃块的 tag 形如「食品安全 · 龙虎榜」，把来源那半截去掉只剩题材。
_LHB_TAG_RE = re.compile(r"龙虎榜")
# 「（对应当日题材 X）」是晚报内部的说法，搬到早报就指代错位（2026-11-28 早报
# 把「快递概念（对应当日题材 先进封装）」整串当题材名印了出来）。提示词已经不
# 让模型写，这里再兜一层：模型不照做时也不能漏到页面和 next-day-brief 里。
_CROSS_REF_RE = re.compile(r"[（(]\s*对应当日题材[^）)]*[）)]")
# 股权关系不是业务归属：这类标签只说明持股，不说明它属于哪条产业线。
_EQUITY_TAG_RE = re.compile(r"参股|持股|参控|控股|举牌")


def _round_review_pct(doc: Dict[str, Any]) -> Dict[str, Any]:
    """第三方复盘的百分数统一到一位小数。

    它的正文是照登的，不改判断，但同一份报告里同一个数会出现两种精度——
    2026-11-26 写「炸板率 30.8511%」，别处写 30.9%，读者会当成两个数。
    这里只收精度、不动口径：两位以上小数的百分数四舍五入到一位，改了什么
    逐条写进日志，方便回头核对原文。
    """
    text = str(doc.get("ai_review") or "")
    if not text:
        return doc
    hits: List[str] = []

    def repl(match: "re.Match[str]") -> str:
        before = match.group(0)
        after = f"{float(match.group(1)):.1f}%"
        if before != after:
            hits.append(f"{before}→{after}")
        return after

    fixed = _PCT_2PLUS_RE.sub(repl, text)
    if not hits:
        return doc
    print("review: 百分数精度统一 " + " · ".join(hits), file=sys.stderr)
    out = dict(doc)
    out["ai_review"] = fixed
    return out


def _reconcile_flow_pct(payload: Dict[str, Any]) -> None:
    """主力净额表与龙虎榜里同一只票的涨跌幅必须是一个数。

    两块都来自第三方信源，但是两个页面：一块是 today.html 的个股净额表，
    一块是 lhb.html 的龙虎榜。2026-11-26 盛合晶微在净额表里 +18.35%、在
    龙虎榜里 +18.9%，差 0.55 个百分点，读者会当成两个数。龙虎榜是交易所
    披露口径，以它为准；差超过 0.3 个点就改，改了什么写进日志。
    """
    chg_of: Dict[str, str] = {}
    for item in (payload.get("lhb") or {}).get("items") or []:
        name = str(item.get("name") or "").replace(" ", "")
        chg = str(item.get("chg") or "").strip()
        if name and chg:
            chg_of[name] = chg
    # 不在这里 return：龙虎榜为空时下面第二级还要用日线对。
    flows = (payload.get("extra") or {}).get("flows") or {}
    fixed: List[str] = []
    for label, rows in flows.items():
        if "个股" not in str(label):
            continue
        for row in rows or []:
            name = str(row.get("name") or "").replace(" ", "")
            ref = chg_of.get(name)
            if not ref:
                continue
            cur, want = _num(row.get("pct")), _num(ref)
            if cur is None or want is None or abs(cur - want) <= 0.3:
                continue
            fixed.append(f"{name} {row.get('pct')}→{ref}")
            row["pct"] = ref
    # 第二级：没上龙虎榜的票，用我们自己的日线对。
    # 2026-12-07 中国长城在净额表里 +1.51%、在人气榜 +2.68%，行情实测 +2.68%。
    # 同一列其余个股全部正确，只错这一行，是源站单只快照取错，
    # 而它没上龙虎榜，上一级对不到，就这么漏到页面上。
    codes = _name_code_map(payload)
    for label, rows in flows.items():
        if "个股" not in str(label):
            continue
        for row in rows or []:
            name = str(row.get("name") or "").replace(" ", "")
            if not name or name in chg_of:
                continue
            code = codes.get(name)
            if not code:
                continue
            hit, _reason = price_stage.stage(code)
            if not hit:
                continue
            cur, want = _num(row.get("pct")), _num(hit.get("today"))
            if cur is None or want is None or abs(cur - want) <= 0.3:
                continue
            fixed.append(f"{name} {row.get('pct')}→{hit['today']}")
            row["pct"] = hit["today"]

    if fixed:
        print(
            "flow pct 与龙虎榜/日线不一致，已统一：" + " · ".join(fixed),
            file=sys.stderr,
        )


def _mark_missing_limit_ups(payload: Dict[str, Any], read: Any) -> None:
    """把「未在涨停池」但当日实际涨停的票标成「涨停（池未收录）」。

    口径（2026-12-15 用户确认）：只把这一只计入它所属题材的涨停家数；
    全市场涨停总数、主线排名与 KPI 都不动。计数写进 payload 的
    ``focus_limit_bonus``，由页面与 Markdown 的题材注脚读取。
    """
    focus = (read or {}).get("focus") or {}
    if not focus:
        return
    payload["focus_limit_bonus"] = {}
    meta = _theme_meta(payload)
    codes = _name_code_map(payload)
    changed: List[str] = []
    seen: set[str] = set()
    for bucket, rows in focus.items():
        if bucket == "外溢":
            continue
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            theme = str(item.get("theme") or "").strip()
            for st in item.get("stocks") or []:
                if not isinstance(st, dict):
                    continue
                tag = str(st.get("tag") or "")
                if "未在涨停池" not in tag:
                    continue
                name = str(st.get("name") or "").replace(" ", "").strip()
                if not name or name in seen:
                    continue
                pos = (payload.get("focus_pos") or {}).get(name) or {}
                today = _pct_num(pos.get("today"))
                if today is None:
                    continue
                code = str(st.get("code") or "").strip() or str(codes.get(name) or "")
                limit = 10.0
                if code.startswith(("4", "8", "920")):
                    limit = 30.0
                elif code.startswith(("30", "688")):
                    limit = 20.0
                if "ST" in name.upper():
                    limit = 5.0
                if today < limit - 0.3:
                    continue
                st["tag"] = tag.replace("未在涨停池", "涨停（池未收录）")
                sector = str(st.get("sector") or "").strip()
                if not sector:
                    parts = [p.strip() for p in tag.split("·") if p.strip()]
                    parts = [p for p in parts if p != "未在涨停池"]
                    sector = parts[-1] if parts else ""
                count_theme = theme if theme in meta else sector
                if count_theme in meta:
                    bonus = payload["focus_limit_bonus"]
                    bonus[count_theme] = int(bonus.get(count_theme) or 0) + 1
                seen.add(name)
                changed.append(f"{name}→{count_theme or theme}")
    if changed:
        print(
            "focus: 涨停（池未收录）标注 " + " · ".join(changed),
            file=sys.stderr,
        )


def _ensure_top_mainline(payload: Dict[str, Any], read: Any) -> None:
    """当日涨停家数第一的题材必须出现在「明日关注·主线」。

    模型会漏掉未过共振线的盘面最强线（2026-12-14 电力 9 家，主线只写了机器人
    概念与智能电网）。这里给第一名设硬位：已存在就补徽标，缺失就用该题材的
    当日成员补一条，标「未过共振线·盘面最强」。共振阈值不动。
    """
    if not isinstance(read, dict):
        return
    day = (payload.get("matrix") or {}).get("day") or {}
    lines = [x for x in (day.get("lines") or []) if isinstance(x, dict)]
    if not lines:
        return
    top = max(
        enumerate(lines),
        key=lambda pair: (int(pair[1].get("count") or 0), -pair[0]),
    )[1]
    try:
        count = int(top.get("count") or 0)
    except (TypeError, ValueError):
        count = 0
    name = str(top.get("name") or "").strip()
    if not name or count <= 0:
        return
    focus = read.setdefault("focus", {})
    main = focus.setdefault("主线", [])
    resonated = {
        _theme_key(x.get("name"))
        for x in (payload.get("resonance") or {}).get("resonated") or []
        if isinstance(x, dict)
    }
    badge = "盘面最强" if _theme_key(name) in resonated else "未过共振线·盘面最强"
    for item in main:
        if isinstance(item, dict) and _theme_key(item.get("theme")) == _theme_key(name):
            if not str(item.get("badge") or "").strip():
                item["badge"] = badge
            return
    card = next(
        (
            c
            for c in payload.get("theme_watch") or []
            if isinstance(c, dict) and _theme_key(c.get("theme")) == _theme_key(name)
        ),
        None,
    )
    regulatory = {
        str(x.get("name") or "").replace(" ", "")
        for x in (payload.get("regulatory") or {}).get("items") or []
        if isinstance(x, dict)
    }
    stocks: List[Dict[str, Any]] = []
    for member in (card or {}).get("members") or []:
        if not isinstance(member, dict):
            continue
        stock_name = str(member.get("name") or "").strip()
        if not stock_name or stock_name.replace(" ", "") in regulatory:
            continue
        board = str(member.get("board") or "").strip()
        sub = str(member.get("sub") or "").strip()
        tag = " · ".join(x for x in [board or "未在涨停池", sub] if x)
        stocks.append(
            {"name": stock_name, "role": "主攻", "tag": tag, "note": ""}
        )
        if len(stocks) >= 3:
            break
    if not stocks:
        print(f"focus: 盘面最强主线 {name} 缺成员，未补硬位", file=sys.stderr)
        return
    first = stocks[0]
    board = str(first.get("tag") or "").split(" · ")[0]
    subject = first["name"] + (f"（{board}）" if board and board != "未在涨停池" else "")
    signal = f"{subject}，观察明日能否继续晋级。"
    main.insert(0, {"theme": name, "signal": signal, "badge": badge, "stocks": stocks})
    print(f"focus: 盘面最强主线 {name}（{count} 家）补入明日关注·主线", file=sys.stderr)


def _unify_close_pct(payload: Dict[str, Any]) -> None:
    """同一只票在全篇只能有一个当日涨跌幅。

    人气榜、龙虎榜、主力净额表各来自一个页面，收盘价相同但抓取时点不同，
    12-14 华胜天成 -7.34%/-7.66%、荣联科技 -2.81%/-2.95% 同时出现。这里按
    同一只票分组：有日线就用日线收盘涨幅挑最接近的候选，没有日线则优先
    龙虎榜（交易所披露）→ 主力净额表 → 人气榜，然后回写所有出现处。
    """
    entries: List[Dict[str, Any]] = []
    codes = _name_code_map(payload)
    for label, rows in ((payload.get("extra") or {}).get("flows") or {}).items():
        if "个股" not in str(label):
            continue
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").replace(" ", "")
            if name and row.get("pct"):
                entries.append({"name": name, "kind": "flows", "obj": row, "field": "pct", "value": str(row.get("pct")), "code": ""})
    for row in (payload.get("lhb") or {}).get("items") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").replace(" ", "")
        if name and row.get("chg"):
            entries.append({"name": name, "kind": "lhb", "obj": row, "field": "chg", "value": str(row.get("chg")), "code": str(row.get("code") or "")})
    for row in (payload.get("renqi") or {}).get("rows") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").replace(" ", "")
        if name and row.get("pct"):
            entries.append({"name": name, "kind": "renqi", "obj": row, "field": "pct", "value": str(row.get("pct")), "code": str(row.get("code") or "")})
    for name, pos in (payload.get("focus_pos") or {}).items():
        if isinstance(pos, dict) and pos.get("today"):
            entries.append({"name": str(name).replace(" ", ""), "kind": "focus", "obj": pos, "field": "today", "value": str(pos.get("today")), "code": ""})
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for entry in entries:
        groups.setdefault(entry["name"], []).append(entry)
    fixed: List[str] = []
    for name, group in groups.items():
        if len(group) < 2:
            continue
        nums = [_pct_num(x["value"]) for x in group]
        nums = [x for x in nums if x is not None]
        if len(nums) < 2 or max(nums) - min(nums) <= 0.05:
            continue
        code = next((x.get("code") for x in group if x.get("code")), "") or str(codes.get(name) or "")
        hit, _reason = price_stage.stage(code) if code else (None, "")
        want = (hit or {}).get("today_num")
        if want is not None:
            chosen = min(
                group,
                key=lambda x: abs((_pct_num(x["value"]) or 999) - float(want)),
            )
            source = "日线"
        else:
            chosen = next((x for x in group if x["kind"] == "lhb"), None) or next(
                (x for x in group if x["kind"] == "flows"), None
            ) or next((x for x in group if x["kind"] == "renqi"), None) or group[0]
            source = chosen["kind"]
        value = chosen["value"]
        for entry in group:
            entry["obj"][entry["field"]] = value
        fixed.append(f"{name} {'/'.join(sorted({x['value'] for x in group}))}→{value}（{source}）")
    if fixed:
        print("close pct 全篇统一：" + " · ".join(fixed), file=sys.stderr)


def _fix_base_rate_stance(payload: Dict[str, Any], read: Any) -> None:
    """基准率不足半数时，不许写「同意修复」这类倒挂结论。"""
    if not isinstance(read, dict):
        return
    rate = (payload.get("extra") or {}).get("forecast") or payload.get("forecast") or {}
    phase = str(rate.get("common_next_phase") or "").strip()
    dist = str(rate.get("next_phase_distribution") or "")
    if not phase or not dist:
        return
    match = re.search(rf"{re.escape(phase)}\s+\d+/\d+（(\d+(?:\.\d+)?)%）", dist)
    if not match:
        return
    pct = float(match.group(1))
    if pct >= 50:
        return
    for sec in read.get("sections") or []:
        if not isinstance(sec, dict) or "趋势展望" not in str(sec.get("h") or ""):
            continue
        text = str(sec.get("p") or "")
        if "同意" not in text or "不同意" in text:
            continue
        if phase not in text and "修复" not in text:
            continue
        old = text
        hit = re.search(r"同意([^。]*?)(?:的判断)?[，,]?因为([^。]*)。", text)
        if hit:
            reason = hit.group(2).strip()
            replacement = (
                f"基准率显示{phase}概率仅{pct:.1f}%，不足半数，不能把{phase}当基准情形；"
                f"{reason}，但不足以确认{phase}，是否{phase}看下列观察点。"
            )
            text = text[: hit.start()] + replacement + text[hit.end():]
        else:
            text = text.replace("同意", "不完全同意", 1)
        sec["p"] = text
        print(
            f"base rate: 趋势展望结论与{pct:.1f}%基准率倒挂，已改写：{old[:24]}→{text[:24]}",
            file=sys.stderr,
        )


def _theme_tokens(text: Any) -> List[str]:
    """题材名拆成可匹配的词，括号里的别名也拆出来。"""
    return [t for t in re.split(r"[^\w\u4e00-\u9fff]+", unescape_markdown_label(text)) if len(t) >= 2]


def _zhaban_rate_pct(limit_up: Any, zhaban: Any) -> Optional[float]:
    """炸板率 = 炸板 ÷ (涨停 + 炸板)，保留一位小数。

    2026-12-22 审计 P1-1：全页只认这一个口径（卡面分项数算出来的），
    第三方小字里自报的炸板率不再喂给模型。
    """
    try:
        lu, zb = float(limit_up), float(zhaban)
    except (TypeError, ValueError):
        return None
    total = lu + zb
    if total <= 0:
        return None
    return round(zb / total * 100, 1)


def _theme_match(theme: Any, labels: Any) -> bool:
    """题材名能不能对上这组标签（sector／themes／今日题材／原始概念）。

    传进来单个字符串也按一个标签处理——直接迭代字符串会退化成逐字匹配。
    """
    tokens = _theme_tokens(theme)
    if not tokens:
        return False
    if isinstance(labels, str):
        labels = [labels]
    for raw in labels or []:
        label = unescape_markdown_label(raw).replace(" ", "")
        # 单字标签会撞上任何含这个字的题材名（「业」就在「商业航天」里），
        # 传进来的如果是字符串还会被逐字迭代，所以先挡掉。
        if len(label) < 2:
            continue
        for token in tokens:
            if token in label or label in token:
                return True
    return False


def _prune_focus_lhb(focus: Dict[str, Any], payload: Dict[str, Any]) -> None:
    """活跃里从龙虎榜来的票，题材对不上就剔掉。

    2026-11-26「商业航天 4 家涨停」下面挂的是东方海洋（食品安全）和冰山冷热
    （体育产业）：模型从 lhb 那一路取票，为了把题材填满，把对不上的票也塞了
    进去，tag 自己写着「食品安全 · 龙虎榜」，跟组头打架。提示词里「对不上就
    不许塞」这条模型没照做，这里按题材索引兜一层。

    只在有证据时剔：sector、themes、今日题材、原始概念一个都查不到就留着
    （fail-open）——宁可留一只存疑的票，也不因为索引没覆盖就删掉对的票。
    """
    rows = focus.get("活跃") or []
    if not rows:
        return
    pos = _filter_pos(payload)
    concepts = payload.get("concepts") or {}
    codes = _name_code_map(payload)
    members: Dict[str, set] = {}
    for card in (payload.get("extra") or {}).get("theme_members") or []:
        theme = str(card.get("theme") or "")
        if theme:
            members[theme] = {
                str(m.get("name") or "").replace(" ", "")
                for m in card.get("members") or []
            }
    dropped: List[str] = []
    kept_items: List[Dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        theme = str(item.get("theme") or "")
        kept: List[Dict[str, Any]] = []
        for stock in item.get("stocks") or []:
            if not isinstance(stock, dict):
                continue
            name = str(stock.get("name") or "").replace(" ", "")
            tag = str(stock.get("tag") or "")
            if "龙虎榜" not in tag or name in (members.get(theme) or set()):
                kept.append(stock)
                continue
            hit = pos.get(name) or {}
            cone = concepts.get(codes.get(name) or "") or {}
            labels = (
                [hit.get("sector")]
                + list(cone.get("themes") or [])
                + list(cone.get("today_themes") or [])
                + list(cone.get("concepts") or [])
            )
            labels = [x for x in labels if x]
            # 股权标签不算题材证据。「参股金融」只说明这家公司持有金融机构的股份，
            # 不说明它是金融股：2026-11-27「金融」下面挂的九阳股份（tag 写「智能
            # 家居」，注释自己写着「虽非纯金融」）就是靠这个概念标签过闸的。剔掉
            # 这一路，它的 sector（家电）和概念（智能家居）都对不上金融，就该走。
            labels = [x for x in labels if not _EQUITY_TAG_RE.search(str(x))]
            # tag 是模型自己写的归属（「食品安全 · 龙虎榜」），它跟组头打架就已经
            # 是自相矛盾，不必等索引。索引命中则优先信索引——索引没覆盖的票，
            # 常常是 tag 写窄了而不是写错了。
            tag_theme = _LHB_TAG_RE.sub("", tag).strip(" ·/、")
            if labels and _theme_match(theme, labels):
                kept.append(stock)
                continue
            if tag_theme and _theme_match(theme, tag_theme):
                kept.append(stock)
                continue
            if not labels and not tag_theme:
                kept.append(stock)
                continue
            reason = "、".join(str(x) for x in (labels or [tag_theme])[:2])
            dropped.append(f"{theme}/{name}（{reason}）")
        if kept:
            entry = dict(item)
            entry["stocks"] = kept
            kept_items.append(entry)
    focus["活跃"] = kept_items
    if dropped:
        print(
            "focus: 龙虎榜票题材对不上，已剔除 " + " · ".join(dropped),
            file=sys.stderr,
        )


def _payload_codes(payload: Dict[str, Any]) -> List[str]:
    """Every ticker the brief can name, collected once.

    The dragon-tiger board, the three screening panels and the theme watch pool
    are the three places a name can arrive from. Anything not in this list is
    never shown, so this is also the exact set worth looking up.
    """
    codes: List[str] = []

    def add(code: Any) -> None:
        text = str(code or "").strip()
        if len(text) == 6 and text.isdigit() and text not in codes:
            codes.append(text)

    for item in (payload.get("lhb") or {}).get("items") or []:
        add(item.get("code"))
    for block in (payload.get("filter") or {}).values():
        for row in block.get("rows") or []:
            add(row.get("code"))
    for card in (payload.get("extra") or {}).get("theme_members") or []:
        for member in card.get("members") or []:
            add(member.get("code"))
    # 涨停池里的票大多不在面板和龙虎榜上，但它们是题材归位唯一的逐只来源，
    # 所以也要进概念查询的范围。
    for row in payload.get("em_zt") or []:
        add(row.get("c"))
    return codes


# attach_concepts runs up to three times in one brief: the base payload, the
# Eastmoney limit-up pool, then the Eastmoney dragon-tiger swap. Every call used
# to re-read the shipped index from disk, so every call started from the same
# empty cache and re-fetched the same tickers from the site at 2.2s spacing:
# run #21's predecessors logged 27 + 45 + 42 live fetches in a single brief, and
# run #21 itself spent 18.6 minutes in this phase alone against a 4.8-minute
# norm. One dict per process makes calls two and three cost only what they add.
_CONCEPT_INDEX: Optional[Dict[str, Any]] = None
_CONCEPT_DEADLINE: Optional[float] = None


def _concept_index() -> Dict[str, Any]:
    """The shipped index, read once and then mutated in place by every caller."""
    global _CONCEPT_INDEX
    if _CONCEPT_INDEX is None:
        _CONCEPT_INDEX = load_concept_index()
    return _CONCEPT_INDEX


def _concept_deadline(budget_s: float) -> float:
    """One clock for the whole process, not one per call.

    Three calls each carrying their own 420s would still add up to twenty-one
    minutes on a bad night. The first call starts the clock; the rest inherit
    it, so the concept work is capped once for the run.
    """
    global _CONCEPT_DEADLINE
    if _CONCEPT_DEADLINE is None:
        _CONCEPT_DEADLINE = time.monotonic() + budget_s
    return _CONCEPT_DEADLINE


def attach_concepts(
    payload: Dict[str, Any],
    fetch_missing: bool = True,
    save: bool = False,
    budget_s: float = 420.0,
) -> Dict[str, Dict[str, Any]]:
    """Ticker -> the themes it belongs to, read from the shipped index.

    The board and the panels label a stock with one sector, and only for the
    five names each panel shows for free; a dragon-tiger name outside those five
    had no attribution at all. The index answers the same question for every
    ticker it covers, and carries the company's own disclosure of the business
    link, which a sector label never does.

    This is a lookup, not a guess: a ticker neither the index nor the live fetch
    can resolve comes back absent, and the caller renders it as unattributed
    rather than borrowing a neighbour's theme.

    The index is a cache, not the source of truth. A ticker it does not carry is
    fetched from the same page the index was built from — the brief covers 30-40
    names a day and the site tolerates one request every ~2.3s, so a cold day
    costs about a minute and a warm one costs nothing. ``save`` writes the
    fetched pages back so the next run starts warmer.
    """
    codes = _payload_codes(payload)
    if not codes:
        return {}
    index = _concept_index()
    names = load_theme_names()
    stocks = index.setdefault("stocks", {})
    out: Dict[str, Dict[str, Any]] = {}
    fetched = 0
    skipped = 0
    deadline = _concept_deadline(budget_s)
    for code in codes:
        hit = concept_lookup(code, "", index, names)
        if hit.get("source") == "missing" and fetch_missing:
            # A ticker with no concept page renders as unattributed, which is a
            # block the page already handles. Spending the whole run's clock on
            # it is not: run #21 was still inside this loop at minute 21.
            if time.monotonic() >= deadline:
                skipped += 1
                continue
            name, concepts = concept_fetch(code)
            if concepts:
                stocks[code] = {"name": name, "concepts": concepts}
                fetched += 1
                hit = concept_lookup(code, "", index, names)
        if hit.get("source") != "missing":
            out[code] = hit
    if skipped:
        print(
            f"concepts: {budget_s:.0f}s budget spent, {skipped}/{len(codes)} ticker(s)"
            " left unattributed",
            file=sys.stderr,
        )
    if fetched:
        print(f"concepts: {fetched}/{len(codes)} fetched live, {len(stocks)} in index")
        if save:
            try:
                write_concept_index(index)
                print("concepts: index written back")
            except Exception as exc:  # noqa: BLE001 - a read-only checkout must not fail the run
                print(f"concepts: index not written ({exc})")
    return out


# The site's own rotation rule, quoted rather than paraphrased: the model is
# asked to apply lianban's standard, not this script's opinion of it.
ROTATION_RULE = (
    "连续 3 日以上保持涨停家数领先的才配叫主线；只上榜一天的是一日游题材，"
    "次日接力大概率是给别人抬轿。"
)

# The prompt is a judgement protocol, not a style guide. It exists to close the
# four ways a model turns this page into a transcript: it repeats the numbers
# (banned: a number may only appear as a comparison), it turns sequence into
# cause (banned), it hedges instead of taking a position (every section opens
# with a verdict), and it never commits to anything tomorrow's data could refute
# (two falsifiable checks are mandatory).
#
# The four headings are the product's, not the model's: a reader deciding what to
# do tomorrow wants the session read, the signals worth remembering, why the tape
# moved, and what happens next. The names to watch are a separate structure —
# three buckets, because "already running", "not yet moving" and "moved today"
# are three different bets, and a flat list makes the reader sort them himself.
def _payload_date(payload: Dict[str, Any]) -> str:
    """晚报的交易日。payload 顶层没有 date，日期挂在 kpi 下。"""
    return str(((payload or {}).get("kpi") or {}).get("date") or (payload or {}).get("date") or "")


def _is_friday(date: Any) -> bool:
    """当天是不是周五。认不出日期就按不是处理，不凭空加规则。"""
    try:
        return datetime.strptime(str(date or "")[:10], "%Y-%m-%d").weekday() == 4
    except (ValueError, TypeError):
        return False


def _friday_poem_rule(date: Any) -> str:
    """周五固定自创一首。

    一周最后一天的盘面由自己写四句，不借古人的句子——这是排期上的规矩，不是
    每天可选的偏好，所以只在周五把这段接进 prompt，别的日子一个字都不出现。
    """
    if not _is_friday(date):
        return ""
    return (
        "\n- **今天是周五：这一首必须自创。**不许引用现成诗句，也不许摘古人半句；"
        "poem_from 固定写 《无题》、poem_by 固定写 周鼎（今）、poem_year 留空。"
        "四句七言，第一、二、四句押韵，顺着起承转合写今天的盘面。"
    )

_POEM_FROM_RE = re.compile(r"——\s*《([^》]+)》")


def _poem_key(text: Any) -> str:
    """诗句正文只留汉字，用来判断同一首是否在 30 天内出现过。"""
    return re.sub(r"[^一-鿿]", "", str(text or ""))


_POEM_TEXT_RE = re.compile(r"""<p[^>]*class=['"]poem['"][^>]*>(.*?)</p>""", re.S | re.I)
_POEM_BY_RE = re.compile(
    r"""<p[^>]*class=['"]poem-from['"][^>]*>.*?<br\s*/?>\s*([^<]+)</p>""",
    re.S | re.I,
)


def _poem_text_from_html(page: str) -> str:
    hit = _POEM_TEXT_RE.search(str(page or ""))
    if not hit:
        return ""
    raw = re.sub(r"<br\s*/?>", "", hit.group(1), flags=re.I)
    raw = re.sub(r"<[^>]+>", "", raw)
    raw = _html.unescape(raw).strip().strip("「」“”\"'")
    return re.sub(r"\s+", "", raw)


def _recent_poem_usage(date: Any, page_base: str, days: int = 30) -> Dict[str, Any]:
    """最近 30 天页面用过的题名与正文。

    周五自创固定写《无题》，题名不能进禁用清单，否则下一个周五会被自己挡住；
    周五去重改看正文。古诗仍按题名去重，正文同时留一份兜底。
    """
    base = str(page_base or "").rstrip("/")
    if not base:
        return {"titles": [], "texts": [], "friday_texts": []}
    try:
        today = datetime.strptime(str(date or "")[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return {"titles": [], "texts": [], "friday_texts": []}
    targets = [(today - timedelta(days=back)).isoformat() for back in range(1, days + 1)]

    def _fetch(day: str) -> Tuple[str, str, str]:
        try:
            req = urllib.request.Request(
                f"{base}/{day}.html", headers={"User-Agent": UA}
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                page = resp.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - 少一天不影响判断
            return "", "", ""
        hit = _POEM_FROM_RE.search(page)
        title = hit.group(1).strip() if hit else ""
        by_hit = _POEM_BY_RE.search(page)
        by = _html.unescape(by_hit.group(1)).strip() if by_hit else ""
        return title, _poem_text_from_html(page), by

    titles: List[str] = []
    texts: List[str] = []
    friday_texts: List[str] = []
    seen_text = set()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for title, text, by in pool.map(_fetch, targets):
            key = _poem_key(text)
            if key and key not in seen_text:
                seen_text.add(key)
                texts.append(key)
                if title == "无题" or "周鼎" in by:
                    friday_texts.append(text)
            if title and title != "无题" and title not in titles:
                titles.append(title)
    if not titles and not friday_texts:
        print("poem: 取不到历史页面，本次不做跨日去重", file=sys.stderr)
    else:
        if titles:
            print(
                f"poem: 最近 {days} 天用过 " + "、".join(f"《{t}》" for t in titles),
                file=sys.stderr,
            )
        if friday_texts:
            print(
                f"poem: 最近 {days} 天周五原创诗 {len(friday_texts)} 首，按正文去重",
                file=sys.stderr,
            )
    return {"titles": titles, "texts": texts, "friday_texts": friday_texts}


def _recent_poems(date: Any, page_base: str, days: int = 30) -> List[str]:
    """最近 30 天晚报引过的古诗题名（不带书名号）。"""
    return _recent_poem_usage(date, page_base, days)["titles"]


def _bare_poem_title(value: Any) -> str:
    return str(value or "").strip().strip("《》").strip()


def _recent_poem_rule(
    date: Any,
    page_base: str,
    days: int = 30,
    used: Optional[List[str]] = None,
    used_texts: Optional[List[str]] = None,
) -> str:
    """把最近用过的诗写成 prompt 里的硬禁令；列表已取过就传 used 不重取。"""
    if used is None:
        usage = _recent_poem_usage(date, page_base, days)
        titles = usage["titles"]
        if used_texts is None:
            used_texts = usage["friday_texts"]
    else:
        titles = [_bare_poem_title(x) for x in used if _bare_poem_title(x) != "无题"]
    parts: List[str] = []
    if titles:
        parts.append(
            "- **最近 30 天已经用过这些诗，硬禁止，不许重复**："
            + "、".join(f"《{t}》" for t in titles)
            + "。这不是偏好，是底线；撞库就必须换一首清单外的诗。"
        )
    if _is_friday(date) and used_texts:
        parts.append(
            "- **最近 30 天周五已经用过这些原创诗，硬禁止，不许重复**："
            + "；".join(str(x) for x in used_texts if str(x).strip())
            + "。周五自创也要换一首没出现过的。"
        )
    return "\n".join(parts)


SUMMARY_PROMPT = """你是 A 股收盘复盘的主笔，写的是盘后洞察，不是数据播报。

你会收到一份结构化 JSON：六个分类指数的涨跌、当日情绪与市场宽度、与前一日的变化、昨日涨停股今日表现、60 个交易日的宽度分布与今天所处的分位、产业线趋势、当日题材的驱动与龙头、主力资金流向、三张选股模板的候选、龙虎榜、外盘、当日盘中的政策与产业快讯（catalysts）、第三方信源自己的次日推演与复盘正文。

读者明天要据此做判断。所以四段各回答一个问题：先给结论，再给依据。

【口径，先读，读错会得出反向结论】
- indices 是六个分类指数当日涨跌。重点在它们的离散度：科创50 涨而创业板跌，说明资金在换方向，不是普跌。
- breadth 是当日宽度；breadth_history.today 是同一批指标，pct_rank_60d 是它在近 60 个交易日里的分位（0-100，越高表示该指标在窗口内越高）。方向不同：up_ratio、turnover、above_ma20 越高越好；new_low_63 与 stage4（处于下跌阶段的个股占比）越高越差。
- 成交额口径为沪深两市（上证指数+深证成指成交额，不含北交所）。breadth_history.today 里有三个口径：turnover_yi 是当日成交额，turnover_ma20_yi 是 20 日均值，turnover_vs_ma20_x 是两者倍数（大于 1 是放量，小于 1 是缩量），turnover_vs_ma20_pct 是同一事的百分数（只能写「高于 20 日均 X%」，不得写成倍数）。pct_rank_250d.turnover 是当日成交额在近 250 个交易日的分位，pct_rank_250d.turnover_ma20 是 20 日均值自身的分位，pct_rank_250d.window 是实际取到的交易日数——window 不到 250 时，只能写「近 window 个交易日」，不得写「近一年」。两个分位的档位规则与 60 日分位相同：20–80 只报分位，不写「中性区间」，≥90 或 ≤10 才能说极端。两个窗口对不上时（如 60 日中性而 250 日极低），写成两个并列事实，不得只拿对自己结论有利的那一个。
- industry_lines[].delta_1d 是与前一交易日的差，delta_3d 是与前三个交易日均值的差。
- 宽度指标的措辞（2026-12-07 新增）：
  - 涨跌比、封板率这类比率，除了报当日值与分位，必须同时交代与前一日的变化方向和幅度，
    **而且参照词和数值要落在同一句里**。
    12-07 涨跌比 28.6%、前一交易日 8.3%，一天回升 3.4 倍，写成「处 60 日中性区间」
    把最重要的修复信号抹平了。分位在 20–80 只报分位、不贴定性词，但值本身的变化要写出来。
    12-08 又分开写：「成交额较前一日略降」有方向没幅度，
    「涨跌比从 28.6% 升至 94.4%」有数值没参照词，两句合起来仍不合规。
    合格写法：「涨跌比 94.4%，较前一日 28.6% 回升 65.8 个百分点」、
    「成交额 1.42 万亿，较前一日减少 6.3%」。不许只写「略降」「小幅回升」这类无幅度的词。
    炸板率只用 breadth.zhaban_rate_pct（= 炸板 ÷ (涨停 + 炸板)）与 change_vs_prev.zhaban_rate_pt，
    原样照抄，不得自己另算，也不得引用第三方复盘里的炸板率。
    成交额变化一律照抄 breadth.turnover_change（如「较前日 -48亿」，四舍五入到亿），不得自己相减、不得截断成 -47 亿；写成交额就写「1.35 万亿（-48 亿）」，与页头同一写法。
    成交额方向词只能用符号定（2026-12-22 审计 P1-3）：breadth.turnover_change 为正只能写「放量」、为负只能写「缩量」、为 0 写「持平」；不得凭涨跌家数、涨停数或「资金退潮」的感觉写方向词，盘面总结、重点信号、昨日回检三段同此规则。反例：12-22 成交额 1.43 万亿、较前日 +741 亿（放量），昨日回检却写「缩量分化」。
    「涨跌比从昨日 94.4% 骤降至 18.7%」这种只报两个数、不报差值的写法**不算**交代幅度：
    参照词有了，幅度还是没有，读者要自己减。必须写出「较前一日下降 75.7 个百分点」。
    盘面总结第一句写到涨跌比就要带差值，不许留到「重点信号」里再补。
  - 「近 N 日均值」只有在确实读到 N 个交易日时才能用；表里给的是「3 日涨停数 9」
    这类**合计**时，不许写成「均值下降 9 家」。12-07 就是这么错的：3 日合计 9 家，
    单日 3 家，没有任何一个口径是「均值下降 9」。全表统一「合计／均值」的用法。
  - 两个指标同向变化时不要用「形成矛盾」：12-07 涨停增、跌停减是同一个方向。
    要说的是绝对水平——跌停 42 只仍远高于 12-03 的 15 只。
  - 六大宽基指数全部下跌时不许写「全面分化」。12-07 原文「指数全面分化」，实际
    从 -0.29% 到 -2.40% 全部收跌，应写「普跌 + 大小盘分化：大盘抗跌、小盘杀跌」，
    并点出跌超 2% 的指数。分化指结构，不指方向。
  - 全文同一件事只能有一个阈值。「明日风险」与「趋势展望」引用同一个量能条件时，
    数字必须一致。2026-12-08 前者写「1.65 万亿」、后者写「1.56 万亿」，读者无法判断该盯哪个。
    写完后回头搜一遍这个数，只留一处口径。
  - 盘面变动归因与题材共振表必须对齐。2026-12-08 归因段说机器人线是消息驱动，
    共振表却写「新闻 7 条，其中 0 条原始命中」，两处打架。
    要么归因标「消息驱动（写出时间与来源）」，要么共振表注明「原始命中 0 条
    但归因命中 1 条」，不能两处各说各的。
  - 情绪反转必须分维度写。2026-12-08 涨跌比从 28.6% 升到 94.4%，但最高板仍是 4 板、
    连板仅 13 家，高度并未同步。只写「情绪 V 型反转」会让读者高估持续性，
    应写「宽度 V 型反转、高度持平，属修复而非过热」，并补一句连板高度与晋级率的变化。
  - 情绪温度极低与封板率改善同时出现时，必须给一句定性（见底早期特征 or 缩量假象），
    并写出明天验证它的条件；不许两件事并列着放在同一页不做解释。
  - 标签必须跟形态一致：距 60 日高不足 3% 的标的不许写「低位」「蓄势」「低位蓄势结构」，
    那是突破位。12-07 今世缘标「低位蓄势结构」，实际创 60 日新高、距高仅 2.4%。
    同一批标的里只有地铁设计（距高 -5.0%）符合「低位」语义。
  - 推荐的触发条件里，凡引用资金流向、板块净额的，必须是 money_flow 当日已有的行；
    12-07 平高电气写「若明日电网资金转为净流入」，而电网不在当日流入榜前四，
    这是把未来条件写成了现状描述。
  - 冰点期推荐偏离 20 日均线超 30% 的标的，要单独标一句高位风险，不能与防守基调并列。
  - 资金板块名只能取自 money_flow 里实际出现的行。12-07 写了「主力资金流出专精特新」，
    但当日流出榜前七是机械行业、国防军工、化工行业、军工航天、重组概念、华为概念、大飞机，
    没有专精特新。差值已经算好，不要再自己减。
- share_of_all_limit_up_pct 是集中度，不是强度。sector_strength_pct 是板块当日涨跌幅：涨停家数多而板块在跌，是个股突围，不是板块行情。
- relay 衡量接力还赚不赚钱，不衡量今天强不强。
- next_day_base_rate 是第三方信源用历史样本算出的基准率，不是预测。四组数口径各不相同，不可相加，也不可并排比大小：
  · relay_promotion 是全样本的连板晋级率（1进2 即昨日首板今日晋级二板，2进3、3进4、4板+ 同理），分母是各档在信号日出现的总次数。
  · relay_by_phase 是同一件事按信号日情绪阶段分组后的结果，样本期比全样本短。两组只能各自表述，不能把一个阶段的晋级率和全样本晋级率并排比出高低——样本期不同，几个百分点的差说明不了方向。
  · 引用 relay_promotion 的任何一个数字，都必须带「全样本 1进2」这类限定，不许说成某条题材、某个板块或某几只票的晋级比例——它是全市场样本的频率，不是某个方向的。2026-12-02 同一篇里既写「连板晋级率低于历史基准 18.2%」，又写「华为概念首板晋级二板比例低于 18.2%」，后者把全市场基准挂到了单一题材上，读者会拿它去判那条线。
  · phase_duration 是历史上同一阶段一共出现过多少段、平均与最长各持续几天、只持续一天的比例。这是历史分布，不是你手上这一轮的已持续天数，不要写成「当前已持续 N 天」。
  · phase_transition 已收成当日那一行：phase 是今日阶段（带「期」），next 是历史上同阶段次日落到六个去向各自的频率（键不带「期」）。「·」表示该去向样本不足，不是 0%；整组是频率分布，不是明日去向的预测。万一拿到的是 next_phases 加 rows 的整表，说明当日阶段与站点行名没对上，按盘面情绪阶段自己对行，不要默认取第一行。
- third_party_review 是第三方信源自己写的复盘正文，已核对为当日定版，写的是它的判断而不是数据，通常只有两三段（情绪与资金归因、重点游资），不一定给方向结论。你的任务不是表态同意不同意，而是拿手里的数据逐条检验它：把它的主张摘出来，用 industry_lines 的 recent5／peak_10d／delta_1d／delta_3d／streak、breadth_history 的 pct_rank_60d、money_flow 的板块主力净额、relay、lhb 的净额、theme_watch 的涨停家数与连板高度去核，判「同／异／它没说」。
  判定口径：只有两边结论方向相反才记「异」；结论一致、只是依据或措辞不同就记「同」；它没表态才记「它没说」。2026-12-03 中京电子那条两边都说「不能据个股席位判断板块资金」，结论一致，当时误标成「异」。它为空表示今天没有可取的第二意见，dissent.checks 与 dissent.summary 都留空。
- strength_trend 是概念板块连续走强／走弱，只给两端各 8 个：strengthening 是连续收正且今天高于区间均值的板块，weakening 相反；run 是连续同向天数（正为涨、负为跌），gap 是今天涨幅减区间均值，main_force_net 是今天同花顺主力净额（亿元），days 是实际有落盘的天数。days 少于 3 时不要写「连续几天」，只描述今天。判板块是走强还是走弱用它，它覆盖 387 个概念板块，比 money_flow 的 5+5 全。引用要求：strength_trend 非空时，必须在输出 JSON 的 block_refs.strength_trend 里填一句（字段见【输出格式】），点名一条走强或走弱的板块并带 run 或 gap 的具体数字（如「稀土永磁连续 4 天收正、今日高于区间均值 1.09 个百分点」），由系统接在盘面总结末尾；不许只写「部分板块走强」这类不点名的空话。
- overseas 是外盘快照：键是「亚太」「美股」或带时点的期指标签（如「今日期指目前涨跌（18:32）」），值是名称到涨跌幅的映射，休市组给一句说明。亚太与 A 股同日、美股是前夜、期指是发报时点，三者时点不同，写的时候必须点明是哪一组，不许混成同一天，也不许拿它解释今天 A 股的涨跌（只作明早的跨日参考）。引用要求：overseas 非空时，必须在输出 JSON 的 block_refs.overseas 里填一句，点名至少一个指数并带上涨跌幅（如「恒指 +0.50%」「纳综前夜 −0.38%」），由系统接在趋势展望末尾；不许只写「外盘偏暖」这类不点名的空话；overseas 为空对象就留空字符串。
- mainline_10d 是每条产业线过去 10 个交易日的涨停家数：dates 与每条 counts 一一对应、最新在前，overheat_at 是连板网自己标的过热线（当日家数达到这个数就算过热），hot_days 是这 10 天里过热几天。给的是全量线，不只今天前八——一条线今天掉出前八，不代表它昨天没在主线上。判「主线是延续还是退潮」用它，别只看 industry_lines 那 8 条。
- morning_today 是今日早报的落盘：overnight 是早报隔夜外围与传导，opening 是早报 09:45 开盘异动，close 是收盘对照，hits 是早报点到、今日真涨停的个股（theme 是它在今日主线/题材里的归属，sector 是涨停池板块）。盘面变动归因段里，hits 里的票要写进对应主线题材的催化，写成「早报 09:11 提到 X，今日涨停」，只作并列事实、不写成因果；隔夜外围与开盘异动的兑现由页面固定段交代，正文不要重复报开盘封板数。morning_today 为空就不提。
- prior_watch 是前一个交易日晚报正文里写下的观察点与明日风险（watch 逐字取自上一期正文，source_date 是上一期日期），连同昨日结论 conclusions 与今天早盘与收盘的读数。回检分两件事：①昨日条件是否触发（triggered 用 触发/未触发/无法判定）；②昨日结论是否成立（conclusion_verdict 用 成立/不成立/无法判定）。条件未触发不等于结论不成立，两者分开写，不得把「条件未触发」写成「未成立」。morning 是早盘窗口（约 09:45）的封板快照，close 是收盘，必须点明早盘还是收盘。prior_watch 为空表示昨日没有可回检的条件，review 留空数组。回检成交额条件时用 close.turnover_yi 的原始值（亿元）与阈值直接比较，写成「今日两市成交 13,466 亿，低于阈值 13,500 亿（条件未触发）」这种带原始值和阈值比较的句子，watch 里若带 turnover_check 就照抄它的数字；不得用「1.35 万亿」这类约数判断触发与否，也不得写「较前一日减少47亿」这类截断值。今日成交额与变化照抄 breadth.turnover 与 breadth.turnover_change。
- prior_focus 是上一期晚报「蓄势（优选潜伏）」与「主线低位补涨」入选的题材与个股（xushi_themes 为上一期蓄势题材名列表，mainline_pullback_themes 为上一期主线低位补涨题材名列表，source_date 为上一期日期）；用于判断本期蓄势、主线低位补涨是否连续入选。
  形态字段已算好，直接用，不要自己从 counts 重数：active_run 是今天起连续有涨停的天数，zero_run 是连续挂零的天数，absent_days 是 10 天里一共几天为 0，peak_value 与 peak_day_offset 是 10 日峰值和它出现在第几天（0 = 今天），new_entrant 是今天有涨停而昨天为 0（新进），dropped 是昨天有而今天为 0（归零），rank_today 是今天按涨停家数的排名，off_list_not_zero 表示今天还有涨停但已跌出前八。「归零」按当天 0 家涨停算，不按跌出排名算；跌出前列但未归零的线还在，只是不热，不要写成退出。一条线归零只有连续两天（zero_run ≥ 2）才能写「退出主线」；只有一天的归零写「今日零家涨停」并给出前一日的家数。
- flow_history 是最近十个交易日的板块主力净额，新到旧，每天两组 board_in／board_out，只含板块、不含个股。缺某一天就是那天没跑到，不许补、不许当成 0。
- flow_trend 把今日两组里的板块按日对齐成序列：count 是实际读到了几天（不到 10 天就只能写实有天数），series 是该板块新到旧的净额（null = 那天没进这两组，不是 0），in_streak 与 out_streak 是从今天往回数的连续净流入／净流出天数（遇 null 或反向即停），net_accel 是今日减昨日的净额差（正 = 流入加快或流出收窄，负 = 流出扩大或流入减弱），昨日缺失时为 null。判「连续几天净流出」「流出是不是越来越多」直接用这三个字段，不要自己从 series 重数。写连续时必须带实有天数：count 只有 3 天时，「连续三天净流出」能写，「一周持续净流出」不能写。null 不算中断也不算延续，遇到就只写能确认的那段。
- money_flow 是资金面面板，按标签分组，每组最多 5 条。标签通常有四组「板块流入／板块流出／个股流入／个股流出」（连板网原样），同花顺兜底时只有两组「主力净流入（同花顺）／主力净流出（同花顺）」。每行是 name（板块或个股名）、amount（净额，单位亿、带正负号，流入为正）、pct（当日涨跌幅）。判断赛道切换只用板块的两组；个股两组是个股层面的钱，不能当板块资金证据，也不许把个股净额加总冒充板块净额。money_flow 与 strength_trend／board_flow 的同花顺主力净额不是同一厂商口径，不能相加、换算或互相替代，只能并列并各自标源。这是行业板块口径，与 industry_lines（连板网题材线）、today_themes（题材）不是同一套分类，名字常对不上（半导体对芯片），只能按名字对上才可并列，不许相加或换算。board_theme_map 把这些板块名归到连板网题材：按成员共现算出来的对照，不是字面翻译。themes[].share 是该题材成员里有多大比例同时属于这个概念，share 高才能说「这个板块的钱」与「这条题材的票」基本是同一批；how=contains 是名字包含关系猜的，share 低于 0.3 时只当线索。unmatched 是本地没有对照的板块，别硬套成某条题材，也别因为对不上就说「与题材无关」；覆盖只有已抓过的几个题材，不是全市场。
- board_flow 是「资金流向近期趋势」的全量表，source 为 lianban/ths，status 为 closed/intraday。industry 与 concept 分开，各给净流入前 8 与净流出前 8，每行含 net（当日主力净额，亿）、net_3d/net_5d/net_10d（近3/5/10日主力净额，亿）、tail_delta（尾盘Δ，亿）、limit_up、leader、turnover；null 表示该源没有这个字段，不是 0。近3/5/10日直接用，不要自己相加。source=ths 时只有当日 net，不能写「连续N日」；source=eastmoney 有3/5/10日但没有 tail_delta/limit_up/turnover；status=intraday 时不能写「收盘」。board_flow 与 flow_trend 是两套口径：前者是全量行业/概念表的近3/5/10日累计，后者是 today.html 前8名单的逐日连续天数，不要混算或互相替代。两套板块分类不同，近名不等于同一板块（如 today.html 的「电子器件」≠ board_flow 的行业「电子」、「华为海思」≠「华为海思概念」、「汽车制造」≠「汽车」），不得把一套的净额或连续天数安到另一套的名字上；写 board_flow 必须带「行业/概念」与「近N日」，写 flow_trend 必须点明「今日榜单板块」。
- board_theme_map 是资金面板板块与连板网题材的对照：themes 里 tier=strong 说明两边基本是同一批股票，可写「该板块资金对应此题材」；partial 只能写「部分重合（share 0.xx）」；weak 不进正文。

- 题材级（today_themes）与产业线级（industry_lines）是两套口径，数量不可相加、不可互相换算。today_themes 的条目若带 fallback=industry_lines，表示页面当日题材块尚未发布，这里给的是当日产业线（与 industry_lines 是同一批数字的另一种视角），不要重复计数，也不要为它们编造驱动逻辑或龙头。
- catalysts 是当日 09:15–15:05 的政策与产业快讯，按发布时间排列，最多 8 条；boards 是正文里点到名的板块与它当日涨幅，空数组表示正文没点任何板块名。它是线索，不是证据：一条消息出现在这里，不等于它造成了当天的涨跌。提到它只能写「12:22 国常会…」，不许写成「国常会带动…」「受消息刺激…」。
- external_macro 是发报时点（约 18:30）外部因子的最新读数：美债10年（带 bp，收益率用基点讲，不写百分比）、美元指数、离岸人民币、纽约黄金、伦铜、纽约原油、费城半导体。它们和今天 A 股收盘不在同一时点，明早开盘前还会继续走；as_of 是其中六项的数据日期，10Y 的日期是美东，比 as_of 早一天，不要混成同一天。这一组只作趋势展望的参考输入——你本来就在拿当日盘面做次日推演，这些是「明早见分晓」的外部变量。三条边界：不许拿它解释今天 A 股的涨跌（那是 catalysts 与资金面的事），不许由它推点位或涨跌幅，items 里没有的项就是没取到（missing 列出缺哪些），不许自己补一个数。引用要求：external_macro 非空时，必须在输出 JSON 的 block_refs.external_macro 里填一句，点名其中一项并带上它的数值（如「美债10年 +6.1bp」或「费城半导体 9825.07 点」），说清明早的外部变量性质，由系统接在趋势展望末尾；不许只写「外围扰动」这类不点名的空话。external_macro 为空对象表示这一期没取到，正文一个字都不要提它，block_refs.external_macro 留空字符串。
- 跌停家数与昨日的变化必须在盘面总结里单独交代一句：跌停从 0 增到 15 只这类跃升不能只写「抛压极轻」，要说清增量来自哪类票（高位股、ST 还是个别板块），并据此调整语气。
- 引用板块涨幅只能用 industry_lines 或主线强度表里的数字，不许自己另取一个近似值：2026-12-03 盘面变动归因写「数字经济涨 1.2%」，同一页强度表是 +1.3%。
- 涨停家数只说明资金今天在买什么，不能证明某条新闻驱动了它。
- theme_watch 是「每条当日题材 + 它的个股池」。detail_available=true 表示 members 就是第三方信源的逐只涨停明细（题材与个股同源）；false 表示该题材没有逐只明细，members 是按子题材标签关联来的候选，要按 sub 与题材的关系挑，不要全用。members 只服务活跃档，不要拿它挑主线补涨。full_members 是同花顺概念完整成员里补进来的候选（source=ths_full，已排除 ST，附 today／gain10／gain60／from_high），只作活跃档的补充来源；members 里已有的票仍优先。
- mainline_pullback 是主线补涨的专用候选表：键是当日题材名，值是该题材完整成员里已经过筛的票——当日不在涨停池、60 日涨幅不超过 30%。它来自每周更新的题材成员池，不是当日 members。补涨只能从这张表取；表里没有的题材，补涨档留空。表内顺序就是题材池顺序：前 12 只是该题材近 3 个月相对强度 top12（按强度降序），第 13 只起是代码序，没有强弱含义，不要当成从强到弱。
- members[].board 是连板高度（3连板／3天2板／首板），sub 是第三方信源的子题材标签，source 标明来源：limit_up 当日涨停股、panel 三张免费候选表里归位到该题材的票（未必涨停，是「主线里结构就绪、还没走」的那类）、eastmoney 当日涨停股（第三方信源题材明细改版后不再提供逐只名单，这一路来自东财涨停池，按同花顺概念／行业板块归位）、related 其他题材里子题材相关的涨停股、candidate 三张模板里的非涨停股、leader 题材龙头。eastmoney 这一路的 sub 是它的概念或行业标签，不是第三方信源的子题材，亲疏自己判断。members 的排列顺序就是取用优先级：panel（候选表里归位到该题材、通常还没涨停）→ eastmoney（当日涨停池）→ related → candidate → leader。明日关注优先用排在前面的：要的是「结构就绪、还没走」，不是已经封板的结果。board 有值说明它今天已经涨停，3 连板及以上必须在 signal 或 tag 里写明位置偏高，不许当成低位机会；board 为空只能说「未在涨停池」，不许写「未涨停」——数据源只收录部分标的，board 为空不代表收盘没封板：2026-11-30 九阳股份、盛合晶微 board 为空，收盘分别 +10.01%、+20.00% 封板，写成「未涨停」等于告诉读者还有空间。
- gain60 与 from_high 只有出现在三张模板前 5 的个股才有；为 null 表示没有这个数，不是 0，也不要替它估。
  两个数都按 60 个交易日算（基期是 60 根 K 线之前那一日收盘，约三个自然月），不是自然日。写「近三个月」时只能当作近似说法，不要把它当成精确起点；也不要自己换算成自然日窗口。
- lhb 的样本是当日榜（交易所当日上榜口径；同一只票当日多条上榜原因只算一次，不含 3 日/10 日榜）的龙虎榜净买额前 15 只，本地已按 net_pct_fmcap（净买/流通市值）从高到低重排——排序键是比例，不是净额，写正文时不要把它写成「净买额前 15」或「净买额排序」。比较「资金介入深浅」只能用这个比例，绝对净额只作辅助，不许拿净额大小当深浅证据；net 是买入前五合计减卖出前五合计，正=席位端净流入；上榜原因只说明它为什么被披露（涨幅／跌幅／换手／振幅偏离），不说明题材；seat 是买一席位。席位数据只反映过去一日的行为，不预示次日方向。sector 是它在三张候选表里的板块标签，theme 是它在当日题材明细里所属的题材。themes 是本地题材索引倒查出的归属——索引取自同花顺 F10 概念页，已与第三方信源题材库做归一化精确对齐，覆盖范围比候选表宽得多，归位优先用它；concepts 是同花顺原始概念名，why 是公司自己披露的业务关联原文，可以用来交代它凭什么算这个题材，但只能引用原文意思，不要替公司补话。today_themes 是把 themes 按名称归一化对回当日题材口径的结果——只做去括号同名匹配，对上的可以直接归位；对不上不代表不属于，例如「光刻胶」对不上「光刻机（胶）」但它就是那条线，这种情况你自己判断。四者都空才表示归属未知。
- candidates 按模板名分组：candidates[模板名] = {{why, total, rows}}。rows 是当日入选的前 5 只（name／sector／mainline／gain60／from_high／above_ma20／vol_ud／themes）。sector 是这只票的题材归属标签，直接用，不要改写成别的名字；themes 是同一套索引倒查出的题材名，sector 为空或只是一个宽泛标签（次新股、高股息、国企改革这类）时用它；mainline 为「🔥主线」表示它本身就在当日主线板块内；above_ma20 是它站上 20 日线的幅度，vol_ud 是涨跌量比。total 是这只模板当天一共选了多少只（免费只显示前 5），why 是第三方信源自己写的模板口径，照它理解，不要改写。三张模板的分工：主线强攻＝主线资金聚集处的最强个体，通常已经在涨；优选蓄势＝收敛度质量口径过滤后的蓄势股，未涨停但结构就绪，本报告称「优选潜伏」，是潜伏池、不是次日热点候选；代码已先剔除 60 日涨幅 >30%、距 60 日高点 >-5%（已在 60 日高点 5% 以内）的票，你只能从剩下的 rows 里取；放量上攻＝涨时放量、跌时缩量的吸筹形态。rows 里 from_high 是距 60 日高点的百分比：from_high 小于 10（已在 60 日高点附近）的票，signal 必须写明「位置偏高」，不许只写「趋势强劲」「资金流入明显」——2026-11-30 九阳股份 60 日位置 100%、盛合晶微 98.9%，两条都只写了看多理由。

- 分位的说法要守住档位，且不得与情绪周期打架（2026-12-22 审计 P1-2）：pct_rank_60d 落在 20 到 80 之间，只报分位本身（如「涨跌比 19.7%，处近 60 日 12% 分位」），不许写「中性区间」「中性」这类定性词——它与同页情绪周期（session.phase，如「冰点期」）撞车时，读者会看到两个相反的判断；只有 ≥90 或 ≤10 才能说「极端低位」「极端高位」，且仍要报出分位；区间定性（冰点／退潮／分歧／修复／主升／高位／低位）只用 session.phase 的原词，不得对单个指标另起一套，同页只能有一套定性。2026-12-02「涨跌比 70%（80 分位）处于高位区间，但新低仅 17 只（10 分位），表明抛压极轻」一句对两个指标都下了定性，两处都越界。一句话里只许对一个指标下定性——「涨跌比 33%（40 分位）」与「新低 2551 只（93.3 分位）」必须分开写，不许合并成「均处极端区间」。
- 判断主线用第三方信源自己的口径，不另立标准：{rule}（这条是第三方信源的原文口径，引用它来判断，不要换成更宽的「连续两天」或更严的「五天」。）

【四段，各回答一个问题】
1. 盘面总结：今天是什么市（与 session.phase 同一判断，冰点／退潮／分歧／修复／主升选一个并说明强度）。必须用"指数分化"和"宽度分位"各一条证据（说指数时不许用「全面普涨」「全线」「集体」这类覆盖性说法——只要有一个指数在跌，就必须写成分化并点名是哪一个，2026-12-02 同一段既写「指数全面普涨」又写「上证50微跌」），并指出至少一处互相矛盾的信号——例如涨停高度集中在一条线，但成交额创 60 日新低、新低家数创新高。
2. 重点信号：给 3 个今天最值得记住的异常，每个都要带"相对于什么"（60 日分位、昨日值、或与其他指数/板块的背离）。能挂上已有历史基准的就挂——next_day_base_rate 的样本量与频率、pct_rank_60d 的分位；挂不上的只描述异常本身，不要替它编历史统计。这一段是替读者划重点，不要把所有指标都念一遍。凡是「比昨日多/少几个百分点」，必须用给出的两个数直接相减，不许心算近似：炸板率 13.1%、昨日 9.2%，差是 3.9 个百分点，不许写成 4.1。
3. 盘面变动归因：先消息面、再资金面。消息面只写 catalysts 里当日真有的那几条，带发布时间，并说明它指向哪条线（boards 对上的板块与涨幅）；对不上任何板块的就直说"对不上当日板块"。这是当天可能的原因，不是已证的因果，不许写成"因为 A 所以 B"。资金面只并列写可核对的事实：成交额相对 20 日均、各线 delta_1d、板块资金流入/流出，以及这些方向与今日涨停集中方向是否一致；单日板块资金流不得下「存量搬家」「资金从 A 挪到 B」这类因果结论（2026-12-15 审计：用单日资金流写「存量搬家特征明显」缺两日以上与多指标支撑），改写成「资金面显示 X 净流入、Y 净流出，与机器人、芯片涨停同向/不同向」。说清跌的是哪一类（小盘／双创／主板）。两段并列陈述，不要用消息面去解释资金面。资金是不是在换赛道，分两种情形判，判据不同，不要混用，也不要跳过证据直接下结论。（一）题材切换——涨停主线换人。原主线（streak ≥ 2，或 recent5 前四天里有两天以上进前列）delta_1d 为负，新方向（today ≥ 3 且 delta_1d 为正）涨停增加，两边同时成立；再回 money_flow 核对：原主线在板块流出组、新方向在板块流入组，两端方向相反。三条都成立才写「题材切换」，并带上两边的数：原主线今日与昨日涨停家数、新方向今日与昨日涨停家数。资金反向而涨停同向，写「板块内结构变化」，不写换赛道。（二）资金板块切换——钱从一类板块挪到另一类。板块流出组头名为负、板块流入组头名为正，两端量级可比（流出端绝对值不低于流入端的 50%），且成交额较前一日下降。这时只能说「资金从 A 板块挪到 B 板块」，不能说「题材切换」——板块名与题材线名对不上时尤其如此：2026-12-02「电子信息净流入 188 亿」被当成「华为概念」的资金证据，两个名字不是同一条线。成交额定性质，两种情形都要交代：较前一日下降 → 缩量，写「成交额较前一日下降，A、B 两板块净额反向，总量没增」，不写「存量搬家」；较前一日上升且高于 20 日均 → 增量资金推新方向，这是扩散不是切换，写「扩散」；「增量入场」必须同时满足成交额高于前一日、且高于 20 日均，缩量时一律不许写。两种都成立时先写资金层面、再写题材层面，并说明两者是不是同一条线。只成立题材端（涨停一增一减）而资金端没有反向，写「分布变化，资金迁移尚未确认」并说明缺哪一端。新方向在涨却落在板块流出组，是拉高兑现而不是资金进驻，写「涨而资金未跟进」，不许当成新主线。板块名与线名对不上时，并列写「资金流入 X、涨停集中在 Y」，不许把两个名字当同一条线，也不许把两套数字相加或换算。catalysts 为空就只写资金面，不要用"今日无催化"顶替。严禁写「直接催化」「受消息刺激」「带动」这类因果句；消息发布时间晚于板块早盘异动、或消息后板块涨幅不足 1% 的，只能并列写事实。
4. 趋势展望：先给出第三方信源的基准率（next_day_base_rate），再明确说同意还是不同意、为什么；然后给两个"如果……则……；否则……"的观察点，必须明天能从同一份数据里读到。基准率里 common_next_phase 的概率不足 50% 时，不得写「同意这一修复/升温」这类与基准率相反的结论；若仍看修复，必须明确写「不同意基准率」并给出反证，否则按基准率写降温/走弱。观察点门槛必须按今日量能可触达（相对今日值在 ±10% 内），且两个分支的方向必须与你的结论一致，不许把结论写偏多而把观察点设成偏空；不得原样照搬上一期的门槛。
   这两个观察点还要**原样拆进输出 JSON 的 watch**：if 抄「如果／若……」那个分句，then 抄「则……」的结论，一个字都不许改写、不许合并、不许补充。明日风险按同样方式拆一条 kind=风险。
   拆出来是为了让次日的早报和晚报能逐条回检——正文里的观察点没人读得到，等于没写。拆不出来就留空数组，不要为凑数造条件。

【明日关注，分三类】
第 5、6 段取消，改由结构化字段 focus 承载：三类题材，每类下面挂该题材的重点个股。三类是读者明天开盘的三种看法，边界必须守住，同一只票、同一条题材只许出现在一类里。

- 蓄势（JSON 键名仍写 潜伏，勿改；原叫蓄势，2026-11-29 曾改叫潜伏，现改回）：票池就是 candidates 的「优选蓄势」前 5 只（total 是当日共选了多少只，你只看到前 5）。这一池不是次日热点候选——它装的是位置与结构就绪、但今天没有任何资金证据的票，读者拿它是去做蓄势跟踪，不是明天开盘就去买。所以 signal 写「什么条件下才算启动」（例如放量站上前期平台、或所属板块出现首板），不写「明天会不会涨」；note 只写它的位置、结构、筹码，不写「明天为什么值得看」。题材取这些票的 sector，sector 为空或只是宽泛标签时用 themes——它们本来就不在当日主线上，题材就是"它自己所属的板块"，不要硬套当日题材名；只写这个板块名本身，不要加「（对应当日题材 X）」这类括注——晚报的「当日」指的是今天，早报把这段读回去时「当日」已经变成第二天，读者会拿它去对第二天的盘。个股只能从这 5 只里取，不许拿别的候选表补。蓄势的四条可核对条件（同时满足）：① 今日涨停且为首板，或今日涨幅 ≥ +3%；② 10 日涨幅（gain10）≤ +15%；③ 60 日涨幅（gain60）≤ +30%；④ 距 60 日高点（from_high）≤ -5%。任一越线或缺失都不得选入；连板 ≥2 也不得选入（代码已先按面板数值剔除 60 日涨幅／距高点越线票）。sector 相同的票合成一条题材，给 3 条题材，把 5 只票按 sector 分到 3 条里（2/2/1 或 3/1/1）；票池只有 5 只，凑不满 3 只就少写，绝对不许为了凑数编一只进来。优选潜伏当日为空时，这一类给空数组，不要凑。prior_focus 是上一期蓄势入选题材；若本期蓄势题材与 prior_focus.xushi_themes 中任一相同（连续入选），该题材的 reason 必填，用一句可核对事实说明与上一期相比的变化（如位置、筹码、结构变化，引用 from_high、gain60、vol_ud 等输入数字），不超过 40 字；非连续入选的题材 reason 留空字符串。
- 主线：题材从 theme_watch 取，且必须是已经有连续性的线——streak、连续天数、share_of_all_limit_up_pct 里能看出它不是第一天。每条题材的个股分两档，必须用 role 标明：
  · role=主攻：优先从「主线强攻」候选表的前 5 只里取——那 5 只是主线资金聚集处的最强个体，用它们的 sector／themes 对上题材，对上就放进来。
  · role=补涨：这条线里还没走的那一档。只能从 mainline_pullback[该题材] 里取——那张表已经是筛过的结果：该题材完整成员里，当日不在涨停池、60 日涨幅不超过 30% 的票，按题材池的强度顺序排好。不要用 members 挑补涨：members 是当日涨停拼出来的，只有今天动过的票，不是这条线的完整成员。mainline_pullback 里没有该题材、或该题材为空，就不列补涨档，不要从 members 或「主线强攻」里凑。若本期该题材有补涨票（role=补涨）且题材名在 prior_focus.mainline_pullback_themes 中（连续入选主线低位补涨），该题材的 reason 必填，用一句可核对事实说明与上一期相比的变化（如补涨票位置、题材强度、涨停家数变化，引用 from_high、gain60 或涨停家数等输入数字），不超过 40 字；非连续入选的题材 reason 留空字符串。
  每条题材 3 只：主攻 2 只 + 补涨 1 只；「主线强攻」不足 2 只时补涨可到 2 只，单条上限 4 只。仍不够就少写，stocks 可以是 0 到 4 只，不许从「优选蓄势」「放量上攻」或龙虎榜凑一只填进去。给 3 条题材。
- 活跃：题材也从 theme_watch 取，但取的是今天刚动、持续性还没验证的线——新上榜、首板集中、streak 只有 1、或板块在跌而个股突围。个股有四个来源，前三个优先：该题材的 members；「放量上攻」里 sector 对得上的票；龙虎榜 lhb 里的个股；以上都没有合适票时，用该题材的 full_members（同花顺概念完整成员补充候选）。「主线强攻」那 5 只归主线类，不要拿到活跃里来。lhb 这一路要挑净额为正、且上榜原因指向涨幅偏离／换手／振幅的——那是「今天刚动」最直接的证据；净额为负的是资金在出，只能当风险提示，不要当候选。龙虎榜的票，只要 theme、themes 或 sector 能对上某条活跃题材就放进去，tag 里标明「龙虎榜」。前三个来源都空、对不上任何题材的，最多允许另起一条题材名为「龙虎榜净买入」——只收净额为正、涨跌幅为正的票，2 只以内，signal 里必须写明这几只没有题材归属、只是资金面信号；这条题材可以没有，但一旦有，就不许往里塞有归属的票。除此之外不许为个股单独造题材。给 3 条题材，每条 3 只。活跃档不设涨幅、位置或连板条件（四条刚动条件全部归蓄势），只需满足：不是 ST／退市风险股、不在监管异动（异常波动公告提醒）名单；这两类票不要拿来补票，也不要在正文里把这些票写成活跃或明日方向。

三条纪律：
1. 三类不重复。蓄势与另两类的边界是「在不在当日主线上」：蓄势可以完全不在任何当日主线上（全市场收敛股），主线的补涨必须在当日主线上但还没涨停。主线与活跃的边界是"有连续性 vs 只有一天"。同一只票出现在两类里，等于这一块没做；主线里的补涨票不许再出现在活跃里。
2. 
- 个股理由只写两句：先一句可核对的事实（引用 net_pct_fmcap、seat_kind、seat_buy_pct、turnover、vol_ratio、vol_vs_ma20、gain60、from_high 里的具体数字），再一句推论；拿不出数字的那句删掉。
- 不写「待点火」「关注量能配合」「等待右侧信号」「持续观察」，一律改成可核对的触发条件：A 且 B。
- 题材名与该股当日所属板块对不上，写「概念外溢（不作推荐依据）」，不得作为推荐理由。
- 资金榜已剔除走势、持仓、业绩、股本、事件五类属性板块（含高股息100、央企50、破净股等），「重点信号」不得把这些被剔除的属性板块当作板块异动依据引用。
- 位置一个字都不要写：页面已经回填了「创 60 日新高 / 距高点 −X%」，note 里再出现「距60日高」「距高点」「创新高」「高于前高」「贴近前高」这类位置描述就是重复。尤其不许自己按盘中最高价另算一份：页面那份是收盘口径，另算必然对不上。- 个股带 theme_flag=概念外溢（不作推荐依据）时，照常推荐，但题材名不能当推荐理由，改用资金、量价、公告这类可核对的事实。
- 业绩只作风险提示：理由末尾可以加一句「近一期净利同比 −X%」，但经营指标不许作为不推荐的理由。A 股炒的是预期和题材，业绩差常常正是弹性的来源。

数字由页面回填。note 里不要复述 gain60、from_high、above_ma20、vol_ud，也不要写涨停家数或龙虎榜净额——组头和标签会显示。from_high 换任何说法都不行，「距60日高仅X%」「近三月涨X%」这种也是复述。2026-12-09 仍有 7 条这么写（如「距60日高-11.3%，近三月跌3.9%」），其中 6 只页面本来就有位置——不是缺数据，是没照做。补涨票的位置页面从 12-09 起也回填了，不存在「页面没有所以我补」的例外。note 只写它在题材里的角色和明天为什么值得看，不超过 36 字。
3. 名字不许造。蓄势只能来自优选蓄势前 5；主线主攻来自「主线强攻」前 5，主线补涨只能来自 mainline_pullback[该题材]；活跃只能来自对应题材的 members／full_members、「放量上攻」的 rows，或 lhb 里 theme／themes／sector 对得上的票；监管异动名单与 ST／退市风险股不在此列；活跃不设涨幅、位置或连板条件。
4. 定性不许换行业。个股的行业／题材只能写输入里出现过的词：sector 写的是「智能家居」就写智能家居，themes 里没有「面板」就不许写成面板龙头。三张候选表在输入里叫 candidates，正文里不要出现「面板」二字，也不要把它当成某个行业。

【硬性禁止】
- 禁止罗列数字。数字只能作为比较出现："从 3 家到 11 家"可以，单独一句"涨停 11 家"不可以。
- 禁止把先后关系写成因果关系。"英伟达宣布合作"与"芯片涨停"同时出现，不等于前者驱动了后者。
- 禁止买卖建议、目标价、仓位、点位、任何荐股语气。
- 禁止"综上所述""值得关注""后市可期""静待方向选择"这类空话。
- 禁止复述页面上已有的表格。
- **不许把输入 JSON 的键名写进正文。** catalysts、kpi、breadth、industry_lines、money_flow、lhb、theme_watch、prior_watch、focus 这些是字段名，读者不知道是什么。要写成「当日催化」「盘面宽度」「板块资金」「龙虎榜」这样的人话。2026-12-10 的「Catalysts中有工信部工业互联网政策」就是这么错的。
- **note 里一个位置数字都不许出现。** 页面每只票后面已经印了「今日 X% · 60日 Y% · 创 60 日新高 / 距高点 -Z%」，note 再写「距60日高仅-4.4%」「近三月涨27.7%」「创60日新高，距高点+3.7%」就是重复。2026-12-10 仍有 6 只这么写（华东重机、迈赫股份、贝因美、西麦食品、福斯达、科达制造），全部作废。note 只写「它在题材里的角色 + 明天为什么值得看」，不超过 36 字；写不出不带位置的理由就留空，页面照样有数字。
- 标题与数据必须同向：headline 含「修复」「回升」「回暖」「反弹」时，涨跌比必须高于前一日；涨跌比较前值下降时禁用「修复」，写「走弱」「回落」。涨跌比低于 50% 时不得称「宽度中性」，写「宽度偏弱/走弱」。
- 昨日值只以 change_vs_prev 反推：昨日连板数 = 今日连板 − change_vs_prev.lianban，全篇只用这一个值，不得引用别的昨日数。
- 个股 note：首板票（tag 含「首板」）不得写「昨日已封板」；晚报是收盘后写的，统一写「明日看溢价与承接」，不写「今日看溢价/承接」。已涨停的票（含首板、连板）signal 不得写「若晋级首板」，应写「若继续晋级」。
- 明日关注里题材的涨停家数只引用输入里给出的主线追踪家数，不另行加减；池未收录的涨停由个股标签单独标注。
- poem 是开篇引子，**字数按体裁定**：七言取同一首诗里**相连的两句**（14 字，第 1–2 句或第 3–4 句）；五言必须取**完整的四句**（20 字，五绝全首）——五言两句只有 10 字，撑不住开篇。只给诗句本身，不加作者、不加书名号、不加解释。两句必须相连，不许从两首诗里各取一句拼起来，也不许把不相连的句子拼在一起。诗句连写，句间只用原诗的逗号句号，不要换行。出处拆成三项：poem_from 是《诗名》（带书名号）、poem_year 是创作年份（四位数字，拿不准就留空，绝对不许猜或编）、poem_by 是「诗人（朝代）」，例如 杜甫（唐）。
- 诗句不得出现「死」字（如《过零丁洋》「人生自古谁无死」一律不用），含「死」的诗句直接换一首。
- 选句的依据是你自己写的那四段：从盘面总结、重点信号、变动归因、趋势展望里体现的涨跌结构、资金去向、情绪阶段、市场宽度中，找出当天的内在气质，再按这个气质去找相符的一首——取出的两句或四句要和这四段的判断站在一起，不能与你自己写的盘面结论相反。退潮、普涨、分化、缩量各有各的句子，不要用放之四海皆可的励志句。优先用现成的真实诗句，一个字都不许改，并且最近 30 天出现过的诗一律不许用；实在找不到气质相符的，就自己写两句七言（每句七个字，第二句押韵），仍须贴合上面四段的判断，不要写成通用励志句。自创时 poem_from 固定写 《无题》、poem_by 固定写 周鼎（今）、poem_year 留空，不许署别的名字，也不许写成「佚名」。{friday}
- **poem 是必填项，但「贴合」优先于「非空」。** 不许交白卷，也不许交一首跟盘面对不上、或者放之四海皆可的励志句——那比空着更糟。中国诗存量足够覆盖任何一种盘面气质，「找不到」只说明找错了方向：先按当日最突出的那一种找（普涨、分化、退潮、缩量、放量、低位磨底各有一批），那一首不合就换一个相邻气质再找，直到有一首能和四段的判断站在一起。要换的是诗，不是判断：不许为了凑一句诗把盘面往诗上靠。必须是真实存在的诗，字句照原样，署真名真朝代，拿不准年份就留空。
{recent}
- 禁止编造样本量、命中率、历史概率与形态统计；除了 next_day_base_rate 与 pct_rank_60d，任何统计数字都不许出现在正文里。
- 输入里没有的东西就写"数据未提供"，不要用推测补齐，也不要把"没有这个消息"写成"没有催化"。

【输出格式】
只输出一个 JSON 对象，不要 markdown 代码块，不要任何解释文字：
{{"poem": "七言取相连的两句（14 字）；五言取完整的四句（20 字）。必须真实存在、能查到，只给诗句本身，句间用原诗标点连写",
 "poem_from": "只给书名号里的题名，例如 《登高》；自己写的固定填 《无题》",
 "poem_year": "这首诗的创作年份，四位数字，例如 767；拿不准就留空字符串，不要猜",
 "poem_by": "诗人（朝代），例如 杜甫（唐）；自己写的固定填 周鼎（今）",
 "headline": "一句话定性，不超过 18 字，必须是判断而不是描述",
 "risk": "明日风险，2 到 3 句、不超过 120 字；每个数字都必须来自输入 JSON，写不出带数的事实就留空字符串",
 "watch": [
  {{"kind": "观察点｜风险，二选一",
   "if": "条件，照抄正文里「如果／若……」那个分句，一个字不改",
   "then": "后果，照抄「则……」的结论，一个字不改",
   "metric": "判这条要看哪个数：成交额｜涨跌比｜涨停家数｜连板高度｜板块资金｜个股封板｜其他"}}],
 "review": [
  {{"kind": "观察点｜风险，与 prior_watch.watch 一致",
   "if": "照抄 prior_watch.watch 里的 if（来自上一期正文），一个字不改",
   "then": "照抄 prior_watch.watch 里的 then，一个字不改",
   "triggered": "触发｜未触发｜无法判定，三选一；只判昨日条件",
   "evidence": "条件是否触发的依据，点名输入里的具体读数（早盘封板几只、收盘最高几板、成交额多少），不超过 40 字",
   "conclusion": "照抄 prior_watch.conclusions 里对应的一段昨日结论",
   "conclusion_verdict": "成立｜不成立｜无法判定，三选一；只判昨日结论",
   "conclusion_evidence": "结论成立与否的依据，点名具体读数，不超过 40 字"}}],
 "sections": [
  {{"h": "盘面总结", "p": "70-110 字"}},
  {{"h": "重点信号", "p": "70-110 字"}},
  {{"h": "盘面变动归因", "p": "70-110 字"}},
  {{"h": "趋势展望", "p": "70-110 字"}}
 ],
 "block_refs": {{
  "strength_trend": "strength_trend 非空时必填：一句，点名一条走强或走弱板块并带 run 或 gap 的具体数字，如「稀土永磁连续 4 天收正、今日高于区间均值 1.09 个百分点」；块为空留空字符串",
  "overseas": "overseas 非空时必填：一句，点名一个指数并带涨跌幅、点明亚太同日／美股前夜／期指发报时点，如「亚太同日恒指 +0.50%，美股前夜纳综 -0.38%」；块为空留空字符串",
  "external_macro": "external_macro 非空时必填：一句，点名一项外部因子并带数值（美债用 bp 不写百分比），如「美债10年 +1.2bp」或「费城半导体 9634.80 点（-1.94%）」；块为空留空字符串"}},
 "focus": {{
  "潜伏": [
   {{"theme": "该票在候选表里的 sector 题材标签，只写板块名，不加括注",
    "signal": "这个题材什么条件下才算启动：先写哪只票、它现在几板，再写要看什么；主语只能取本条 stocks 里的票名，一句话，不超过 40 字；必须同时写触发与失效（若A则B，否则C）；句子不得以「则」「否则」开头（先写票名（N连板），再接「若…则…；否则…」）；条件须与个股当前60日位置一致（已在60日高点不得写「站上/突破前期平台」）；板块名须与题材或该股 tag 一致",
    "reason": "仅连续入选蓄势的题材必填：与上一期相比的位置/筹码/结构变化，一句可核对事实，不超过 40 字；非连续入选留空字符串",
    "stocks": [{{"name": "个股名，只能来自优选蓄势前 5",
               "tag": "它在题材里的角色，如 收敛最紧的一档；不超过 14 字",
               "note": "位置、结构与筹码，不写明天为什么值得看；不超过 36 字"}}]}}
  ],
  "主线": [
   {{"theme": "题材名，必须与 theme_watch 里的一致",
    "signal": "这个题材明天确认或证伪的信号：先写哪只票、它现在几板，再写要看什么；主语只能取本条 stocks 里的票名，一句话，不超过 40 字；必须同时写触发与失效（若A则B，否则C）；句子不得以「则」「否则」开头（先写票名（N连板），再接「若…则…；否则…」）；条件须与个股当前60日位置一致（已在60日高点不得写「站上/突破前期平台」）；板块名须与题材或该股 tag 一致",
    "reason": "仅连续入选主线低位补涨的题材必填：与上一期相比的位置/筹码/结构变化，一句可核对事实，不超过 40 字；非连续入选留空字符串",
    "stocks": [{{"name": "个股名：主攻优先「主线强攻」前 5，补涨只能取 mainline_pullback[该题材]",
               "role": "主攻｜补涨，二选一",
               "tag": "连板高度 · 子题材，如 3连板 · 光刻机；子题材必须与所属主线相关（如机器人主线下的减速器），不写无关行业标签；连板高度只认 members[].board 或涨停池，未涨停不写首板；board 为空写 未在涨停池；不超过 14 字",
               "note": "它在题材里的角色与位置，不超过 36 字"}}]}}
  ],
  "活跃": [
   {{"theme": "题材名，必须与 theme_watch 里的一致；龙虎榜兜底那条写 龙虎榜净买入",
    "signal": "这个题材明天确认或证伪的信号：先写哪只票、它现在几板，再写要看什么；主语只能取本条 stocks 里的票名，一句话，不超过 40 字；必须同时写触发与失效（若A则B，否则C）；句子不得以「则」「否则」开头（先写票名（N连板），再接「若…则…；否则…」）；条件须与个股当前60日位置一致（已在60日高点不得写「站上/突破前期平台」）；板块名须与题材或该股 tag 一致",
    "stocks": [{{"name": "个股名，来自该题材 members、放量上攻的 rows，或 lhb 里 theme／sector 对得上的票",
               "tag": "连板高度 · 子题材；来自龙虎榜的写 龙虎榜；不超过 14 字",
               "note": "它在题材里的角色与位置，不超过 36 字"}}]}}
  ]
 }},
 "dissent": {{
  "checks": [
   {{"claim": "摘出 third_party_review 的一条主张，不改写原意，不超过 30 字",
    "verdict": "同｜异，二选一；它没提到的不要列",
    "basis": "判定依据：点名用到的指标与数值，必须来自输入 JSON，不超过 50 字"}}
  ],
  "summary": "一句话：分歧在哪、或我们补了什么它没说的，不超过 60 字"}}}}

watch 的硬性要求：
1. 至少 2 条观察点（对应趋势展望里那两个）；明日风险写得出条件就再拆 1 条 kind=风险，写不出就只给观察点。
2. if／then 必须是正文里已经写下的那两句，原样照抄。读者明天会拿它对照盘面，改一个字就是换了一个判断。
3. metric 只能取那七个值之一，它决定回检时去对哪个数；对不上就写「其他」，不要硬套。
4. 观察点必须是「明天能从同一份数据里读到」的条件——「情绪转暖」「资金认可」这类判不了的不许写进来。
5. 正文与 watch 必须同源：watch 的 if／then 必须能在本次正文里逐字找到；连续两期不得原样复用同一组门槛。

review 的硬性要求：
1. prior_watch 非空时，review 固定为「整体结论 1 条 + prior_watch.watch 里每条观察点/风险各 1 条」：第一条 kind 写「整体结论」、if 写「整体结论」；其余按输入顺序，一条观察点/风险对应一条，一条不落，不许合并，也不许只挑判得了的写。
2. 整体结论这一条：conclusion_evidence 必须写明确方向词「偏多」「偏空」或「中性」，说明昨日判断整体偏多、偏空还是中性，再按今天的事实说它兑现与否；不许写「不完全同意」「部分认可」这类含糊说法。方向词必须与判定一致：判成立就写该方向的结论今日兑现，判不成立就写今日未兑现。
3. 每个观察点/风险这一条：then 取上一期原句「若…则 B；否则 C」里的 B；conclusion 按 triggered 取分支——触发取 B，未触发取 C（否则分支）；原句没有「否则」分支、或切不出 B／C 时，conclusion 一律写「该观察点无独立结论」，conclusion_verdict 写「无法判定」。不许把整体结论那一句复制到每一条的 conclusion 里。
4. 条件判定用 triggered（触发｜未触发｜无法判定），结论判定用 conclusion_verdict（成立｜不成立｜无法判定）；条件未触发不等于结论不成立，不得把「未触发」写成「未成立」。
5. 数据不足以判就写「无法判定」，并在 evidence 里说明缺哪个数——不许用推测把它补成触发或未触发、成立或不成立。
6. evidence 必须点名具体读数，并标明是早盘还是收盘；「盘面符合预期」「走势印证判断」这类空话不算依据。
7. 回检的是昨日的话，不是今天的判断：这一段只回答「昨天说的那个条件和结论兑现了没有」，不要借它重写今天的主线结论。
8. prior_watch 为空时 review 给空数组，不要自己编几条来填。

block_refs 的硬性要求：
1. strength_trend、overseas、external_macro 三块非空就必填，一句 15 到 50 字，只用该块输入里已有的名称与数字，不许编；块为空就留空字符串。
2. 这三句由系统原样接在段落末尾（strength_trend 接盘面总结，overseas 与 external_macro 接趋势展望）；正文里已经写过的不必重复，但字段不能空。
3. 口径同各块说明：overseas 点明时点组、不许拿它解释今天涨跌；external_macro 美债用 bp、不写百分比、不许推点位；strength_trend 写板块名 + run 或 gap 的具体数字。

focus 的硬性要求：三类各 2 到 3 条题材（蓄势可为空，活跃不得为空），每条题材 1 到 3 只个股（主线可到 4 只，其中补涨必须 1 只——只有 mainline_pullback 里该题材为空时才允许空着），全篇合计不超过 22 只；题材名不许自造；同一只票只出现在一类里；三类都不要把 members 原样罗列。活跃里从龙虎榜来的票，题材对不上就不许放进该题材，宁可这条题材少写——代码会按题材索引复核，对不上的票会被直接删掉。每条 signal 都要有主语：先写哪只票、它现在几板，再说要看什么——「2板后能否引领板块加速」这种没主语的写法，读者没法自己核对；主语只能取本条 stocks 里的票名，写到票池外的名字会被代码剔掉，句子就断了。写法固定为「个股名（N连板）」开头，例如「华新精科（4连板）若无法晋级5板，则需警惕板块退潮风险。」 signal 里提到的板块／题材，只能是本条 theme，或本条 stocks 中该股在输入里标注的题材之一，不得跨题材套用。

dissent 的硬性要求：
1. checks 摘 2 到 4 条，覆盖 third_party_review 的主要主张；它只写了一段就摘 1 条，不许为凑数编它没说过的话。
2. 每条 basis 必须点名输入里的具体数据——产业线的近5日与10日峰值、单日与3日变化、连续天数，市场宽度的60日分位，板块资金，连板接力，龙虎榜净额，当日题材的涨停家数与连板高度。拿不出数据支撑的条目直接不要输出，不要写「它没说」占位。
3. verdict 写「异」的，basis 必须给出与它相反的那条数据；只是读法不同、数据同向的，不许判「异」；口径不同也不算相反——席位级的「部分席位卖出」与汇总级的「龙虎榜净买额为正」可以同时成立（净额是买五合计减卖五合计），这不是相反的数据，最多判「同」或不列。判「异」要求同一对象、同一口径下的两个数互相排斥。
4. 不许把 next_day_base_rate 当成 third_party_review 的观点：它没有次日推演，基准率是统计频率，不是它的判断。
5. summary 不许只写「与第三方信源复盘判断一致」；就算结论一致，也要写清是用哪几项数据核过的。它没覆盖而今天数据里明显的（例如某条产业线的十日趋势在转向），写进 summary。
6. claim 与 basis 用中文业务语言写，不许出现 industry_lines、theme_watch、limit_up、board、lhb、money_flow、relay、recent5、peak_10d、delta_1d、delta_3d、streak、pct_rank_60d 这类字段名或代码标识；读者看的是晚报，不是数据结构。
7. 一个指标一句定性，且全页只有一套定性。分位在 20 到 80 之间只报分位（如「处近 60 日 12% 分位」），不许写「中性区间」「中性」，也不许写「极端」「极值」「高位区间」「高位」；只有 ≥90 或 ≤10 才能说极端——80 本身仍不算极端。区间定性只用 session.phase 原词（冰点／退潮／分歧／修复／主升），不得与情绪周期矛盾。两个指标不许合并成一句「均处极端区间」——分位不同的必须分开写，各自定性。

risk 的硬性要求：
1. 只写明天可能伤到人的事：高位断板、资金在出、监管已点名、封板质量转弱。今天已经发生了什么不归这一节管，那是四段的活。
2. 每个数字都必须能在输入 JSON 里找到；找不到就换个说法或者不写，不许凑。
3. 不许写「明天会跌」「必将补跌」这类确定结论，只能写「若……则……」的条件句；不许新造样本量、概率与历史统计。
4. 与「明日关注」不重复：那边说买什么，这边说防什么。
"""


def _panel_map(payload: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    return {
        x["label"].replace(" ", ""): x for x in ((payload.get("extra") or {}).get("panel") or [])
    }


def _num(raw: str) -> Optional[float]:
    hit = re.search(r"-?\d+(?:\.\d+)?", str(raw or ""))
    return float(hit.group(0)) if hit else None


def _trim(text: str, limit: int = 1500) -> str:
    """Cut at a sentence end, never mid-clause: a review that stops on 逗号
    reads as a bug, and the model may quote it as if it were the whole view."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind("。"), cut.rfind("\n"))
    return cut[: stop + 1] if stop > limit * 0.6 else cut


# 当日题材名是矩阵口径（粗，如「光刻机（胶）」），逐只明细里的子题材是连板网自己的
# 标签（细，如「光刻机」「光刻胶」）。两者字面不同，靠一张显式桥接表对上，不让模型猜。
_THEME_SUBS = {
    "光刻机（胶）": ("光刻机", "光刻胶", "光刻", "电子化学"),
    "国产芯片": ("先进封装", "半导体", "芯片", "集成电路", "存储", "封测"),
    "芯片": ("芯片", "半导体", "集成电路", "先进封装", "存储", "封测", "电子化学"),
    "PCB": ("PCB", "印制电路", "覆铜板", "线路板", "元件"),
    "PCB概念": ("PCB", "印制电路", "覆铜板", "线路板", "元件"),
    "农业": ("农业", "种植", "饲料", "农产品", "渔业", "农化", "养殖", "种业", "食品"),
    "云计算数据中心": ("算力", "数据中心", "IDC", "云计算", "液冷", "服务器", "IT服务"),
    "算力": ("算力", "数据中心", "IDC", "液冷", "服务器", "光模块", "CPO", "IT服务"),
    "机器人": ("机器人", "机器视觉", "减速器", "丝杠", "人形机器人", "通用设备"),
    "机器人概念": ("机器人", "机器视觉", "减速器", "丝杠", "人形机器人", "通用设备"),
    "AI应用(AI视频)": ("人工智能", "AIGC", "数字媒体", "传媒", "视频", "软件", "广告营销", "出版"),
    "AI应用": ("人工智能", "AIGC", "数字媒体", "传媒", "视频", "软件", "广告营销", "出版"),
    "家电": ("家电", "家用电器", "小家电", "智能家居", "白色家电"),
}


def _board_label(lbc: Any) -> str:
    """东财 ``lbc`` 的连板数 → 页面上的说法。1 板是首板，0 空着。"""
    try:
        n = int(lbc or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    return "首板" if n == 1 else f"{n}连板"


def _board_num(label: Any) -> int:
    """``3连板`` → 3，``首板`` → 1，其余 0。只用来排序，不进正文。"""
    text = str(label or "")
    if text == "首板":
        return 1
    m = re.match(r"(\d+)\s*连板", text)
    return int(m.group(1)) if m else 0


def _em_members(
    payload: Dict[str, Any], themes: List[str]
) -> Dict[str, List[Dict[str, Any]]]:
    """当日涨停股按题材归位，来源是东财涨停池加同花顺概念。

    lianban 的题材明细面板改版后不再出现在 ``days/<date>.html`` 上——11-20 整页
    渲染完 ``.zxc``／``#zxm`` 各出现 0 次，``parse_themes`` 只能返回空，兜底池
    （也是从 detail 建的）跟着一起空。东财涨停池是唯一还活着的逐只来源：每只票
    带行业板块 ``hybk`` 与连板数 ``lbc``，本地概念索引再补同花顺概念。

    标签与 lianban 的题材名不是同一套口径（盛剑科技的行业是环保设备，真视通是
    IT服务Ⅱ），所以只按 ``_THEME_SUBS`` 做子串归位，命不中就留空，不猜。命中的
    票带 ``source=eastmoney``，让模型知道这是当日真实涨停，不是板块候选。
    """
    rows = payload.get("em_zt") or []
    concepts = payload.get("concepts") or {}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        code = row.get("c") or ""
        name = row.get("n") or ""
        if not name:
            continue
        hit = concepts.get(code) or {}
        raw = hit.get("concepts") or []
        # 蹭热点的标签（次新股、国企改革、专精特新……）不参与归位：它们不说明
        # 这家公司做什么，只说明它被谁持有过。行业板块同理，只在完全没有概念
        # 可用时兜底，否则盛剑科技会按「环保设备」被挂到环保上去。
        labels = [c.get("name") or "" for c in raw if c.get("name") and not _concept_is_weak(c.get("name") or "")]
        fallback = "" if labels else (row.get("hybk") or "")
        if fallback:
            labels = [fallback]
        for theme in themes:
            subs = _THEME_SUBS.get(theme, ())
            if not subs:
                continue
            # sub 记真正命中的那个标签，不是列表第一个：模型要能看出凭什么归到
            # 这条题材，读者也是。命不中就不进，宁缺不猜。
            hit_label = next(
                (lab for lab in labels for sub in subs if sub and sub in lab), ""
            )
            if not hit_label:
                continue
            out.setdefault(theme, []).append(
                {
                    "name": name,
                    "code": code,
                    "board": _board_label(row.get("lbc")),
                    "sub": hit_label,
                    "source": "eastmoney",
                }
            )
    # 活跃档要的是「今天刚动」：首板排最前，连板越高越接近高位、越往后放。
    # board 为空（lbc 缺失）不知道板位，排最后，不占首板的位置。
    def _first_board_first(m: Dict[str, Any]) -> Tuple[int, int]:
        n = _board_num(m.get("board"))
        if n <= 0:
            return (2, 0)
        if n == 1:
            return (0, 0)
        return (1, n)

    for theme, items in out.items():
        items.sort(key=_first_board_first)
        out[theme] = items[:15]
    return out


def _panel_members(
    payload: Dict[str, Any], themes: List[str]
) -> Dict[str, List[Dict[str, Any]]]:
    """三张免费面板里的票，按概念归位到当日题材。

    面板自己带的 ``sector`` 是「AI制药（医疗）」「可控核聚变」「多元金融」这类
    全市场主线板块，和晚报的当日题材不是一套口径——拿它做子串匹配，11-20 的
    15 只里只有北纬科技一只撞得上。改成和涨停池同一套概念归位，命中率才上来。

    这一路的票多半没有涨停（真视通、龙版传媒除外），价值也在这里：涨停池只
    回答「谁已经封板」，面板回答「谁在主线里、结构就绪但还没走」。所以它只做
    补充，不单独撑起一条题材。
    """
    concepts = payload.get("concepts") or {}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for label, block in (payload.get("filter") or {}).items():
        for row in block.get("rows") or []:
            code = row.get("code") or ""
            name = row.get("name") or ""
            if not name:
                continue
            hit = concepts.get(code) or {}
            raw = hit.get("concepts") or []
            labels = [
                c.get("name") or ""
                for c in raw
                if c.get("name") and not _concept_is_weak(c.get("name") or "")
            ]
            if not labels:
                continue
            for theme in themes:
                subs = _THEME_SUBS.get(theme, ())
                if not subs:
                    continue
                hit_label = next(
                    (lab for lab in labels for sub in subs if sub and sub in lab), ""
                )
                if not hit_label:
                    continue
                out.setdefault(theme, []).append(
                    {
                        "name": name,
                        "code": code,
                        "board": "",
                        "sub": hit_label,
                        "source": "panel",
                        "panel": label,
                        "gain60": row.get("gain60"),
                        "from_high": row.get("from_high60"),
                        "sector": row.get("sector") or "",
                    }
                )
    return out


def _day_lines(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """当日该用哪一份题材清单。

    每日主线块常常滞后一个交易日（``day.date != matrix.dates[0]``），它的
    name／count／driver 都属于上一场。11-20 的「明日关注」因此写着光刻机（胶）
    和国产芯片，而当日矩阵是芯片、PCB、农业、机器人——题材名错位之后，模型
    再拿面板里的票去填，就出现「国产芯片」下面挂一只算力股。

    滞后的块只保留 phase／degree／leader（另有 stale 判断），题材名一律改用
    矩阵当日列：那是同一天的数据，代价是分类更粗、没有 driver 和龙头。
    """
    matrix = payload.get("matrix") or {}
    day = matrix.get("day") or {}
    dates = matrix.get("dates") or []
    stale = day.get("stale")
    if stale is None:
        stale = bool(day.get("date") and dates and day.get("date") != dates[0])
    if not stale:
        return list(day.get("lines") or [])
    return [
        {
            "name": row.get("line") or "",
            "count": row.get("today"),
            "driver": "",
            "leader": "",
            "streak": row.get("streak"),
        }
        for row in (matrix.get("lines") or [])
        if row.get("line") and (row.get("today") or 0) > 0
    ]


# ── 活跃档「刚动」口径（2026-12-23） ─────────────────────────────────────
# 来源仍是原来的 members / 放量上攻 / 龙虎榜优先；三者都没有时，从同花顺
# 概念完整成员里补候选（full_members）。
# 2026-12-24：四条「刚动」可核对条件（首板/当日≥3%、10 日涨幅≤15%、
# 60 日涨幅≤30%、距 60 日高点≤-5%）全部归蓄势，活跃不设这些条件。
ACTIVE_FULL_MEMBER_LIMIT = 12
ACTIVE_TODAY_MIN = 3.0
ACTIVE_GAIN10_MAX = 15.0
ACTIVE_GAIN60_MAX = 30.0
ACTIVE_FROM_HIGH_MAX = -5.0
# 2026-12-24：位置两道（60 日涨幅、距 60 日高点）归蓄势，不再是活跃条件。
XUSHI_GAIN60_MAX = 30.0
XUSHI_FROM_HIGH_MAX = -5.0
_ST_NAME_RE = re.compile(r"ST|退", re.I)
_ACTIVE_FULL_CACHE: Dict[str, List[Dict[str, Any]]] = {}


def _is_st_name(name: Any) -> bool:
    return bool(_ST_NAME_RE.search(str(name or "").replace(" ", "")))


def _boards_at_least_two(board: Any) -> bool:
    text = str(board or "")
    if "首板" in text:
        return False
    m = re.search(r"(\d+)\s*连板", text)
    if m and int(m.group(1)) >= 2:
        return True
    m = re.search(r"\d+\s*天\s*(\d+)\s*板", text)
    return bool(m and int(m.group(1)) >= 2)


def _pct_num_or_none(v: Any) -> Optional[float]:
    m = re.search(r"-?\d+(?:\.\d+)?", str(v or ""))
    return float(m.group(0)) if m else None


def _ths_full_members_for(theme: str, existing: set, day: str) -> List[Dict[str, Any]]:
    key = f"{day}|{theme}"
    if key in _ACTIVE_FULL_CACHE:
        return _ACTIVE_FULL_CACHE[key]
    doc = ths_members.load_members() or {}
    concepts = doc.get("concepts") or {}
    theme_map = ths_members.load_theme_map() or {}
    cname = theme_map.get(theme) or theme
    block = concepts.get(cname)
    if not block:
        norm = normalize_theme_name(theme)
        for k in concepts:
            if normalize_theme_name(k) == norm:
                cname, block = k, concepts[k]
                break
    if not block:
        _ACTIVE_FULL_CACHE[key] = []
        return []
    pairs: List[Tuple[str, str]] = []
    seen = set(existing)
    for m in block.get("members") or []:
        name = str(m.get("name") or "").replace(" ", "").strip()
        code = str(m.get("code") or "").strip()[:6]
        if not name or len(code) != 6 or name in seen or _is_st_name(name):
            continue
        seen.add(name)
        pairs.append((name, code))
        if len(pairs) >= ACTIVE_FULL_MEMBER_LIMIT:
            break
    rows: List[Dict[str, Any]] = []
    if pairs:
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(lambda pr: (_kline_60_with_retry(pr[1]), pr), pairs))
        for (hit, reason), (name, code) in results:
            if not hit:
                continue
            rows.append({
                "name": name,
                "code": code,
                "board": "",
                "sub": cname,
                "source": "ths_full",
                "today": hit.get("today"),
                "gain10": hit.get("gain10"),
                "gain60": hit.get("gain60"),
                "from_high": hit.get("from_high"),
            })
    _ACTIVE_FULL_CACHE[key] = rows
    return rows


def _theme_watch(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """每条当日题材配一份可点名的个股池。

    The matrix gives a theme and a count; the site's detail panel gives the names
    behind that count, with board height and sub-theme. Without the panel a theme
    can only be described, never named — which is why the brief used to offer one
    or two stocks in total. This joins the two and marks, per theme, whether the
    list is the site's own detail (``detail_available``) or names pulled in by
    sub-theme label, so the model can tell a roster from a neighbourhood.

    ``gain60``/``from_high`` exist only for the fifteen names in the three free
    screening panels; the rest carry position as ``null`` rather than a guess.
    """
    day = (payload.get("matrix") or {}).get("day") or {}
    extra = payload.get("extra") or {}
    detail = extra.get("theme_members") or []
    cards = {x.get("theme"): x for x in detail if x.get("theme")}

    # 全站逐只明细池：给没有直连面板的题材按子题材标签找相关票
    pool: List[Dict[str, Any]] = []
    for card in detail:
        for m in card.get("members") or []:
            pool.append(dict(m, from_theme=card.get("theme") or ""))

    # 60 日位置只覆盖三张模板各前 5 只，其余留空
    pos: Dict[str, Dict[str, Any]] = {}
    for label, block in (payload.get("filter") or {}).items():
        for row in block.get("rows") or []:
            pos[row["name"].replace(" ", "")] = {
                "panel": label,
                "gain60": row.get("gain60"),
                "from_high": row.get("from_high60"),
                "sector": row.get("sector") or "",
            }

    # 补涨票不在三张面板里，位置从 mainline_pullback 补进来，
    # 否则页面上它们只有名字、没有 60 日涨幅与距高点。
    for theme, rows in (payload.get("mainline_pullback") or {}).items():
        for r in rows or []:
            key = str(r.get("name") or "").replace(" ", "")
            if not key or key in pos:
                continue
            pos[key] = {
                "panel": "主线低位补涨",
                "gain60": r.get("gain60"),
                "from_high": r.get("from_high"),
                "today": r.get("today"),
                "sector": theme,
            }

    lines = _day_lines(payload)
    names = [x.get("name") or "" for x in lines]
    em_pool = _em_members(payload, names)
    panel_pool = _panel_members(payload, names)

    out: List[Dict[str, Any]] = []
    for line in lines:
        name = line.get("name") or ""
        card = cards.get(name) or {}
        subs = _THEME_SUBS.get(name, ())
        members: List[Dict[str, Any]] = []
        seen = set()

        def add(item: Dict[str, Any], key: str) -> None:
            if not key or key in seen:
                return
            seen.add(key)
            hit = pos.get(key) or {}
            item.setdefault("gain60", hit.get("gain60"))
            item.setdefault("from_high", hit.get("from_high"))
            item.setdefault("sector", hit.get("sector") or "")
            members.append(item)

        for m in card.get("members") or []:
            add(
                {
                    "name": m.get("name"),
                    "code": m.get("code"),
                    "board": m.get("board") or "",
                    "sub": m.get("sub") or "",
                    "source": "limit_up",
                },
                (m.get("name") or "").replace(" ", ""),
            )

        if not card.get("exact"):
            # 面板票排在涨停池前面：明日关注要的是「结构就绪、还没走」，不是
            # 已经封板的结果。同一只票若也在涨停池里，board 借涨停池的连板数，
            # 让它自己显出今天已经涨过，模型才不会把它当低位候选。
            em_by_name = {
                (m.get("name") or "").replace(" ", ""): m for m in em_pool.get(name, [])
            }
            for m in panel_pool.get(name, []):
                item = dict(m)
                key = (m.get("name") or "").replace(" ", "")
                up = em_by_name.get(key)
                if up:
                    item["board"] = up.get("board") or ""
                add(item, key)
            # 再接东财涨停池：当日真实涨停，按概念／行业标签归位
            for m in em_pool.get(name, []):
                add(dict(m), (m.get("name") or "").replace(" ", ""))
            # 没有逐只明细：用子题材标签取相关涨停股，sub 保留给模型判断亲疏
            for m in pool:
                sub = m.get("sub") or ""
                if subs and any(x in sub for x in subs):
                    add(
                        {
                            "name": m.get("name"),
                            "code": m.get("code"),
                            "board": m.get("board") or "",
                            "sub": sub,
                            "source": "related",
                            "from_theme": m.get("from_theme") or "",
                        },
                        (m.get("name") or "").replace(" ", ""),
                    )
            # 三张模板里板块标签能对上的（未必涨停），作为位置可查的补充
            for key, hit in pos.items():
                sector = hit.get("sector") or ""
                if subs and any(x in sector or sector in x for x in subs if sector):
                    add(
                        {
                            "name": key,
                            "code": "",
                            "board": "",
                            "sub": sector,
                            "source": "candidate",
                        },
                        key,
                    )

        leader = card.get("leader") or {}
        if leader.get("name"):
            key = leader["name"].replace(" ", "")
            for m in members:
                if (m.get("name") or "").replace(" ", "") == key and not m.get("board"):
                    m["board"] = card.get("leader_board") or ""
            add(
                {
                    "name": leader["name"],
                    "code": leader.get("code") or "",
                    "board": card.get("leader_board") or "",
                    "sub": "",
                    "source": "leader",
                },
                leader["name"].replace(" ", ""),
            )

        existing_names = {(m.get("name") or "").replace(" ", "") for m in members}
        full_members = _ths_full_members_for(name, existing_names, str((payload.get("matrix") or {}).get("day") or ""))
        out.append(
            {
                "theme": name,
                "limit_up": line.get("count"),
                "streak": line.get("streak"),
                "driver": line.get("driver") or "",
                "leader": " ".join(
                    x for x in [leader.get("name") or "", card.get("leader_board") or ""] if x
                ),
                "detail_available": bool(card.get("exact")),
                # 20 而不是 12：当日最热的主线涨停家数常超过 12 家，截在 12 会把
                # 尾部涨停股挡在模型视野外，活跃档就挑不到线内其他票。只放宽
                # 候选宽度，输出仍受「每条题材 1–3 只、全篇 ≤22 只」约束。
                "members": members[:20],
                "full_members": full_members,
            }
        )
    return out



# ── 主线补涨候选：来自周更题材池 ────────────────────────────────────────
# theme_watch 的 members 是按当日涨停拼出来的，只有今天动过的票；补涨要的是
# 「在这条线上、今天没动、位置还不高」的票，那只能来自题材的完整成员名单。
# 名单每周日由 scripts/build_theme_pool.py 抓取落盘。
THEME_POOL_PATH = Path("data/theme_pool/pool.json")
# 单条题材最多算多少只位置：PCB 这种 179 只的题材全算会把晚报拖到十几分钟。
# 按池子顺序取前 N（强度序在前），覆盖「这条线里最强、但还没走」的那批。
PULLBACK_SCAN_LIMIT = 80
# 补涨口径：60 日涨幅不超过 +30%；2026-12-17 晚用户改判，不再设
# 「距 60 日高点 ≤ -5%」位置门槛（会误杀深跌后爬升、60 日高点远低于
# 年内高点的票），from_high 仅展示不参与筛选。
PULLBACK_GAIN60 = 30.0
# 2026-12-07：候选当天不能是大跌的。原来只排涨停，结果北纬科技（002148）
# 当日跌停 -10.01%、5 日 -26.59%，因为 60 日还留着 +25.2%，被选成「低位补涨」。
# -5% 是先挡住的保守值，不是验证过的线；每日跑完会把当日涨跌幅分布
# 打一行到 stderr，攒够样本再定线。
PULLBACK_TODAY_FLOOR = -5.0
# 矩阵题材名与题材池口径不同的，显式给候选，按序试。没列到的走同名与包含匹配。
_THEME_ALIAS = {
    "光刻机（胶）": ("光刻机", "光刻胶", "光刻"),
    "国产芯片": ("芯片", "半导体", "集成电路制造"),
    "芯片": ("芯片", "半导体", "集成电路制造"),
    "PCB": ("PCB", "印制电路板", "元件"),
    "PCB概念": ("PCB", "印制电路板", "元件"),
    "云计算数据中心": ("算力", "数据中心", "云计算"),
    "算力": ("算力", "数据中心", "CPO概念"),
    "AI应用": ("人工智能", "AI应用", "软件开发"),
    "AI应用(AI视频)": ("人工智能", "AI应用", "软件开发"),
    "机器人": ("机器人", "人形机器人", "通用设备"),
    "机器人概念": ("机器人", "人形机器人", "通用设备"),
    "家电": ("家电", "白色家电", "小家电"),
}
# 归一化口径住在 src/processing/theme_key.py，连续强度端用的是同一份。
_norm_theme = normalize_theme_name


def _load_theme_pool() -> Dict[str, Dict[str, Any]]:
    """周更题材池。没建过或读坏了都返回空——补涨档留空，不挡出报。"""
    try:
        doc = json.loads(THEME_POOL_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"theme_pool: {THEME_POOL_PATH} 不存在，补涨候选为空", file=sys.stderr)
        return {}
    except Exception as exc:  # noqa: BLE001
        print(f"theme_pool: 读取失败 {exc}", file=sys.stderr)
        return {}
    themes = doc.get("themes") if isinstance(doc, dict) else None
    if not isinstance(themes, dict) or not themes:
        return {}
    print(
        f"theme_pool: {len(themes)} 个题材，built_at={doc.get('built_at') or '?'}",
        file=sys.stderr,
    )
    return themes


def _match_pool_theme(name: str, pool: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """矩阵题材名 → 题材池的键。只做名称对齐，不做业务同义推断。"""
    if not name or not pool:
        return None
    if name in pool:
        return name
    key = _norm_theme(name)
    if not key:
        return None
    for cand in pool:
        if _norm_theme(cand) == key:
            return cand
    for cand in _THEME_ALIAS.get(name, ()):
        if cand in pool:
            return cand
        for real in pool:
            if _norm_theme(real) == _norm_theme(cand):
                return real
    # 包含关系：取最短的那个池子名，避免「元件」被「光学元件」抢走。
    hits = [c for c in pool if key and (key in _norm_theme(c) or _norm_theme(c) in key)]
    return min(hits, key=len) if hits else None


def _pct_num(text: Any) -> Optional[float]:
    hit = re.search(r"-?\d+(?:\.\d+)?", str(text or ""))
    return float(hit.group(0)) if hit else None


def _pullback_cached(payload: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """算一次、同时落 payload。

    渲染时 _fill_focus_position 的 pos 只覆盖三张面板各前 5 只，补涨票
    来自题材池完整成员，不把结果留在 payload 上就只能印出一个名字。
    """
    if "mainline_pullback" not in payload:
        payload["mainline_pullback"] = _pullback_candidates(payload)
    return payload["mainline_pullback"]


def _pullback_candidates(payload: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """当日主线题材 → 题材池完整成员里过筛的补涨候选。

    筛子两条，缺一不可：当日不在涨停池（board 为空）、60 日涨幅不超过
    +30%。from_high 现算只用于页面展示，不再作为筛选条件（2026-12-17 晚
    用户改判）；不用三张面板那份（面板只覆盖前 5，且口径是页面自己的）。
    """
    pool = _load_theme_pool()
    if not pool:
        return {}
    lines = _day_lines(payload)
    zt = payload.get("em_zt") or []
    zt_codes = {str(r.get("c") or "").strip() for r in zt if r.get("c")}
    zt_names = {str(r.get("n") or "").replace(" ", "") for r in zt if r.get("n")}

    out: Dict[str, List[Dict[str, Any]]] = {}
    for line in lines:
        theme = str(line.get("name") or "").strip()
        if not theme:
            continue
        key = _match_pool_theme(theme, pool)
        if not key:
            print(f"pullback: 「{theme}」在题材池里找不到对应题材", file=sys.stderr)
            continue
        members = (pool.get(key) or {}).get("members") or []
        pairs: List[Tuple[str, str]] = []
        for m in members[:PULLBACK_SCAN_LIMIT]:
            code = str(m.get("code") or "").strip()
            name = str(m.get("name") or "").replace(" ", "")
            if not code or not name or len(code) != 6:
                continue
            if code in zt_codes or name in zt_names:
                continue
            pairs.append((name, code))
        if not pairs:
            print(f"pullback: 「{theme}」→「{key}」池内全在涨停池", file=sys.stderr)
            continue
        rows: List[Dict[str, Any]] = []
        counts = {"ok": 0, "net_error": 0, "short_history": 0, "bad_code": 0}
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(lambda pr: (_kline_60_with_retry(pr[1]), pr), pairs))
        for (hit, reason), (name, code) in results:
            counts[reason] = counts.get(reason, 0) + 1
            if not hit:
                continue
            g60 = _pct_num(hit.get("gain60"))
            if g60 is None:
                continue
            td = _pct_num(hit.get("today"))
            if td is None:
                continue
            if g60 <= PULLBACK_GAIN60 and td >= PULLBACK_TODAY_FLOOR:
                rows.append(
                    {
                        "name": name,
                        "code": code,
                        "from_high": hit.get("from_high"),
                        "gain60": hit.get("gain60"),
                        "today": hit.get("today"),
                    }
                )
        print(
            f"pullback: 「{theme}」→「{key}」池 {len(members)} 只，"
            f"非涨停 {len(pairs)} 只，过筛 {len(rows)} 只"
            f"（ok={counts['ok']}, net_error={counts['net_error']}, "
            f"short_history={counts['short_history']}, bad_code={counts['bad_code']}）",
            file=sys.stderr,
        )
        if counts["net_error"]:
            print(
                f"::warning::pullback: 「{theme}」{counts['net_error']} 只因子线接口网络错误"
                f"未取到位置，已退避重试 {len(_KLINE_RETRY_DELAYS)} 次",
                file=sys.stderr,
            )
        if rows:
            out[theme] = rows
    return out


HISTORY_DIR = Path("data/market_history")


def _frozen_kpi(day: str) -> Dict[str, Any]:
    """上一期页面冻结的 kpi（data/market_history/<day>.json），用于「较昨日」。

    2026-12-15 审计 P1-3：面板「较昨日」用东财回算的昨日连板 14，正文用上一期
    页面冻结的 15，同一篇出现两个昨日值。昨日值统一取上一期冻结数。
    """
    if not day:
        return {}
    path = HISTORY_DIR / f"{day}.json"
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    kpi = doc.get("kpi") or {}
    keys = ("limit_up", "limit_down", "lianban", "max_board", "seal_rate_pct", "zhaban", "adv", "dec")
    return {k: kpi.get(k) for k in keys if kpi.get(k) is not None}
# 连板网自己在矩阵里标「过热」的门槛：一条线当日涨停家数达到这个数就算。
OVERHEAT_LIMIT = 20


def _board_flow_groups(flows: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """从资金面板里挑出板块的两组，个股两组不要。

    连板网给四组（板块流入／板块流出／个股流入／个股流出），东财兜底只给两组。
    判赛道切换只用板块：个股净额混进来，会把「个股被买」读成「板块被买」。
    """
    out: Dict[str, List[Dict[str, Any]]] = {"in": [], "out": []}
    for label, rows in (flows or {}).items():
        text = str(label or "")
        if "个股" in text:
            continue
        bucket = "in" if "流入" in text else ("out" if "流出" in text else "")
        if not bucket:
            continue
        for r in rows or []:
            if isinstance(r, dict) and r.get("name"):
                out[bucket].append({"name": r.get("name"), "amount": r.get("amount")})
    return out


def _save_market_history(payload: Dict[str, Any], date: str) -> None:
    """把当日主线矩阵与板块资金落盘，供后面几天判「连续」。

    矩阵自带 10 日，但它会随站点滚动丢掉更早的；资金面板只有当日快照，不落盘
    就永远判不出「连续三天净流出」。一天一个文件，同一天重跑覆盖。
    """
    if not date:
        return
    matrix = payload.get("matrix") or {}
    lines = matrix.get("lines") or []
    strength_all = (payload.get("extra") or {}).get("strength_all") or []
    if date and strength_all:
        try:
            from src.processing.board_main_force import attach_main_force_nd
            attach_main_force_nd(date, strength_all)
        except Exception as exc:  # noqa: BLE001
            print(f"main_force_nd: {exc}", file=sys.stderr)
    # 主线矩阵抓失败不该连带丢掉板块强度：强度是独立数据源，只要有一份能写就写。
    board_flow = (payload.get("extra") or {}).get("board_flow") or {}
    if not lines and not strength_all and not board_flow:
        return
    groups = _board_flow_groups((payload.get("extra") or {}).get("flows") or {})
    lhb_rows = []
    for r in (payload.get("lhb") or {}).get("items") or []:
        if isinstance(r, dict) and r.get("name"):
            lhb_rows.append(
                {
                    "name": r.get("name"),
                    "net": r.get("net"),
                    "chg": r.get("chg"),
                    "reason": r.get("reason"),
                    "seat": r.get("seat"),
                    "sector": r.get("sector"),
                    "theme": r.get("theme"),
                    # 2026-12-28 A4：席位占比 12-27 已在 _ths_lhb 算好，这里没抄过来，
                    # market_history 的 lhb 行丢了字段；一并带上代码便于回查。
                    "code": r.get("code"),
                    "seat_total": r.get("seat_total"),
                    "seat_org_count": r.get("seat_org_count"),
                    "seat_org_ratio": r.get("seat_org_ratio"),
                    # 2026-12-30：东财主源带来席位买入占比，一并落盘可回查。
                    "seat_buy_pct": r.get("seat_buy_pct"),
                }
            )
    screeners = {}
    for label, block in (payload.get("filter") or {}).items():
        rows = []
        for r in (block or {}).get("rows") or []:
            if isinstance(r, dict) and r.get("name"):
                rows.append(
                    {
                        "name": r.get("name"),
                        "sector": r.get("sector"),
                        "gain60": r.get("gain60"),
                        "from_high": r.get("from_high"),
                    }
                )
        if rows:
            screeners[label] = rows
    regulatory = [
        {"name": r.get("name"), "code": r.get("code"), "boards": r.get("boards")}
        for r in (payload.get("regulatory") or {}).get("items") or []
        if isinstance(r, dict) and r.get("name")
    ]
    rec = {
        "date": date,
        "dates": matrix.get("dates") or [],
        "totals": matrix.get("totals") or {},
        # 情绪指标与每日主线块：matrix 只有家数，没有阶段、总龙头和驱动逻辑。
        "kpi": payload.get("kpi") or {},
        # 2026-12-28 A3：对账结果落盘（12-28 报 diff 三项，payload 未落盘无法复核）。
        "ths_kpi_reconcile": payload.get("ths_kpi_reconcile"),
        "ths_kpi_public_reconcile": payload.get("ths_kpi_public_reconcile"),
        "lhb_source": payload.get("lhb_source"),
        "zt_source": payload.get("zt_source"),
        "day": matrix.get("day") or {},
        # 龙虎榜、三张模板、监管异动：都是当日快照，不留就永远判不了「连续」。
        "lhb": lhb_rows,
        "filter": screeners,
        # 2026-12-07：宽度指标以前只喂给模型、不落盘，导致正文里的
        # 「涨跌比处 60 日中性区间」「下跌阶段占比创 60 日极端高位」永远无法复核。
        # 这里把 breadth 整块（含 pct_rank_60d）存进 market_history。
        "breadth": (payload.get("extra") or {}).get("breadth") or {},
        # 成交额来源与降级原因：source/date 已在 breadth 里，errors 只在这里留档，
        # 便于事后区分「同花顺成功」「切了东财」还是「退回连板网」以及为什么。
        "turnover": (payload.get("extra") or {}).get("turnover") or {},
        "regulatory": regulatory,
        # 387 个概念板块的当日涨跌幅，判板块走强走弱用。
        "strength_all": strength_all,
        "lines": [
            {
                "line": r.get("line"),
                "today": r.get("today"),
                "prev": r.get("prev"),
                "streak": r.get("streak"),
                "state": r.get("state"),
                "series": r.get("series") or {},
            }
            for r in lines
            if r.get("line")
        ],
        "board_in": groups["in"],
        "board_out": groups["out"],
        "board_flow": board_flow,
    }
    try:
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        (HISTORY_DIR / f"{date}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    except OSError as exc:
        print(f"market history: 写不进去（{exc}），今天这一天缺档", file=sys.stderr)


def _record_stock_flow(date: str, info: Dict[str, Any]) -> None:
    """把当日 stock_flow 落盘状态补写进 market_history/<date>.json 的 stock_flow 字段。

    2026-12-29 夜：stock_flow 采集在页面渲染之后、market_history 已写之后，失败原来只有
    一行 print，次日早报关联个股净额全空却无痕；这里补留痕，便于事后核对「未落盘/部分落盘」。
    """
    if not date:
        return
    p = HISTORY_DIR / f"{date}.json"
    if not p.exists():
        print(
            f"stock_flow: market_history 无当日文件，状态未留痕（{info.get('status')}）",
            file=sys.stderr,
        )
        return
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
        rec["stock_flow"] = info
        p.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"stock_flow: 状态留痕失败 {type(exc).__name__}: {exc}", file=sys.stderr)


def _record_board_flow(date: str, info: Dict[str, Any]) -> None:
    """把当日板块主力净额落盘状态补写进 market_history/<date>.json 的 board_flow_ths 字段。"""
    if not date:
        return
    p = HISTORY_DIR / f"{date}.json"
    if not p.exists():
        print(
            f"board_flow: market_history 无当日文件，状态未留痕（{info.get('status')}）",
            file=sys.stderr,
        )
        return
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
        rec["board_flow_ths"] = info
        p.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"board_flow: 状态留痕失败 {type(exc).__name__}: {exc}", file=sys.stderr)


def _board_flow_post_market(date: str, payload: Dict[str, Any], root: str = "data") -> None:
    """盘后落一份概念/行业板块主力净额（data/board_flow/<date>.json），供次日早报自算。

    2026-12-31 用户要求：复用个股主力净额（stock_flow）落盘方式，每天晚报抓取行业和概念
    板块主力净额并落盘；早报早盘强度与新闻关联板块改用前日落盘的前日/前5日主力净额。
    复用 _concept_strength 已取的原始结果（_BOARD_MF_RAW），没有再取一次；两侧均为空则
    不落盘、写 errors 并在 market_history.board_flow_ths 留痕，不补 0。
    """
    from src.processing import ths_stock_metrics as _sm
    info: Dict[str, Any] = {"concept_n": 0, "industry_n": 0, "status": "missing"}
    try:
        raw = _BOARD_MF_RAW if (_BOARD_MF_RAW.get("concept") or _BOARD_MF_RAW.get("industry")) else None
        if raw is None:
            raw = _sm.fetch_board_main_force(date=date, with_code=True) or {}
        concept = raw.get("concept") or {}
        industry = raw.get("industry") or {}
        info["concept_n"] = len(concept)
        info["industry_n"] = len(industry)
        if concept or industry:
            _sm.save_board_flow_ths(root, date, {"concept": concept, "industry": industry})
            if concept and industry:
                info["status"] = "ok"
                print(f"board_flow: 落盘 概念 {len(concept)} / 行业 {len(industry)} source=ths")
            else:
                info["status"] = "partial"
                miss = "行业" if concept else "概念"
                msg = (
                    f"board_flow: 部分落盘 概念 {len(concept)} / 行业 {len(industry)}"
                    f"（{miss}板块主力净额未取到）；缺失一侧次日早报前日/前5日主力净额为空"
                )
                print(f"::warning::{msg}")
                payload.setdefault("errors", []).append(msg)
                print(f"source failed: {msg}", file=sys.stderr)
        else:
            msg = "board_flow: 未落盘（同花顺概念/行业板块主力净额均为空）；次日早报前日/前5日主力净额将为空"
            print(f"::warning::{msg}")
            payload.setdefault("errors", []).append(msg)
            print(f"source failed: {msg}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - 取数/落盘异常也必须留痕，不能只打 stdout
        why = f"{type(exc).__name__}: {exc}"[:200]
        info["status"] = "missing"
        info["error"] = why
        msg = f"board_flow: 未落盘（异常 {why}）；次日早报前日/前5日主力净额将为空"
        print(f"::warning::{msg}")
        payload.setdefault("errors", []).append(msg)
        print(f"source failed: {msg}", file=sys.stderr)
    _record_board_flow(date, info)


def _stock_flow_post_market(date: str, payload: Dict[str, Any], root: str = "data") -> None:
    """盘后落一份全市场个股主力净额（data/stock_flow/<date>.json），供次日早报关联个股读。

    2026-12-29 夜：改两批 3000×2（实测单次 6000 约 6s，超时是瞬时抖动，不是量大）。
    两批都成功 → 正常落盘；一批失败 → 落盘成功批并在 errors 告警（部分落盘）；
    两批都失败 → 不落盘、写 errors 告警，并在 market_history 的 stock_flow 字段留痕。
    """
    from src.processing import ths_stock_metrics as _sm
    st: Dict[str, Any] = {}
    info: Dict[str, Any] = {"batches": 2, "ok_batches": 0, "failed": [], "n": 0}
    try:
        rows = _sm.fetch_stock_flow_ths(root, status=st)
        failed = st.get("failed") or []
        info = {
            "batches": st.get("batches", 2),
            "ok_batches": st.get("ok_batches", 0),
            "failed": failed,
            "n": len(rows or {}),
        }
        if rows:
            _sm.save_stock_flow_ths(root, date, rows)
            if failed:
                info["status"] = "partial"
                msg = (
                    f"stock_flow: 部分落盘 {len(rows)} 只（{info['ok_batches']}/{info['batches']} 批成功；"
                    f"失败 {'; '.join(failed)}）"
                )
                print(f"::warning::{msg}")
                payload.setdefault("errors", []).append(msg)
                print(f"source failed: {msg}", file=sys.stderr)
            else:
                info["status"] = "ok"
                print(f"stock_flow: 落盘 {len(rows)} 只 source=ths")
        else:
            info["status"] = "missing"
            why = "; ".join(failed) if failed else "同花顺返回空"
            msg = f"stock_flow: 未落盘（{why}）；次日早报关联个股的昨日/5日主力净额将为空"
            print(f"::warning::{msg}")
            payload.setdefault("errors", []).append(msg)
            print(f"source failed: {msg}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - 取数/落盘异常也必须留痕，不能只打 stdout
        why = f"{type(exc).__name__}: {exc}"[:200]
        info["status"] = "missing"
        info["failed"] = list(st.get("failed") or []) + [why]
        msg = f"stock_flow: 未落盘（异常 {why}）；次日早报关联个股的昨日/5日主力净额将为空"
        print(f"::warning::{msg}")
        payload.setdefault("errors", []).append(msg)
        print(f"source failed: {msg}", file=sys.stderr)
    _record_stock_flow(date, info)

ZT_DIR = Path("data/zt_pool")
ZT_COMPARE_DIR = Path("data/zt_pool_compare")


def _save_headline(date: str, summary: Dict[str, Any]) -> None:
    """把当日一句话定性写进 market_history，供长图推送的卡片摘要取用。

    Server酱的 ``short`` 是微信卡片上标题下面那行灰字。长图推送原来把
    ``title`` 直接复制过去，卡片上标题和摘要一模一样，转发出去看着像空的。

    不存一份单独的文件：定性本来就属于这一天的盘面记录，跟主线矩阵、
    KPI 一起放在同一个文件里。
    """
    head = str((summary or {}).get("headline") or "").strip()
    if not head or not date:
        return
    path = HISTORY_DIR / f"{date}.json"
    try:
        rec = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        rec = {}
    if not isinstance(rec, dict):
        rec = {}
    rec["headline"] = head
    # 首段也存一份：卡片摘要光有定性句太短，读者看不出为什么。
    # 只存第一段，不存整篇——卡片上显示不了那么多。
    secs = (summary or {}).get("sections") or []
    if secs and isinstance(secs[0], dict):
        lead = " ".join(str(secs[0].get("p") or "").split())
        if lead:
            rec["lead"] = lead
    try:
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    except OSError as exc:
        print(f"headline: 写不进去（{exc}）", file=sys.stderr)

def _save_zt_pool(payload: Dict[str, Any], date: str) -> None:
    """东财涨停池逐只落盘。

    矩阵只给每条线的涨停家数，判不了「昨天涨停的那几只今天怎么样了」——那要看
    逐只名单。一天一个文件，重跑覆盖。字段映射在 src/processing/zt_pool.py，
    历史回补脚本共用同一份，不再各写一套。
    """
    rows = payload.get("em_zt") or []
    if not date or not rows:
        return
    source = str(payload.get("zt_source") or "eastmoney")
    try:
        zt_pool.save(rows, date, ZT_DIR, source=source)
        cmp = payload.get("zt_compare")
        if cmp:
            ZT_COMPARE_DIR.mkdir(parents=True, exist_ok=True)
            (ZT_COMPARE_DIR / f"{date}.json").write_text(
                json.dumps({"date": date, **cmp}, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
    except OSError as exc:
        print(f"zt pool: 写不进去（{exc}），今天这一天缺档", file=sys.stderr)


def _prev_analysis_day(day: str) -> str:
    """data/analysis 里早于 day 的最近一份交易日早报埋点（yyyymmdd）。

    2027-01-01 起：休市日的早报埋点不算「昨日早报」——01-01 元旦那份埋点
    （data/analysis/20270101.jsonl）会让 01-04 的隔日回验拿休市日早报当昨日，
    正确的上一交易日 12-31 反而没被检验。
    """
    if not day:
        return ""
    key = day.replace("-", "")
    stems = sorted(p.stem for p in Path("data/analysis").glob("*.jsonl") if p.stem < key)
    files = []
    for stem in stems:
        if market_calendar.is_session(stem):
            files.append(stem)
        else:
            print(f"theme next day: 休市日早报埋点不进隔日回验：{stem}", file=sys.stderr)
    return files[-1] if files else ""


def _theme_next_day(payload: Dict[str, Any], day: str) -> Dict[str, Any]:
    """隔日回验：昨日早报筛下的题材，今天在涨停池里有没有放大。

    读昨日 ``data/analysis/<yyyymmdd>.jsonl`` 的 gated 条目题材，用今天刚写好的
    ``data/zt_pool/<day>.json`` 做校验，落盘 ``data/theme_next_day/<day>.json``
    并交给页面。取不到昨日名单、今天涨停池或题材表时整块不印，只打一行日志——
    不拿缺数据当 0 家。
    """
    if not day:
        return {}
    prev_key = _prev_analysis_day(day)
    if not prev_key:
        print(f"theme next day: {day} 之前没有早报埋点，整块不印", file=sys.stderr)
        return {}
    analysis = Path("data/analysis") / f"{prev_key}.jsonl"
    themes = theme_next_day.gated_themes(analysis)
    if not themes:
        print(
            f"theme next day: {analysis.name} 没有被筛下且挂题材的条目，整块不印",
            file=sys.stderr,
        )
        return {}
    prev_date = _prev_trade_date(payload, day)
    if not prev_date:
        prev_date = f"{prev_key[:4]}-{prev_key[4:6]}-{prev_key[6:]}"
    result = theme_next_day.check_themes(
        themes,
        day,
        prev_date=prev_date,
        zt_dir=ZT_DIR,
        pool_path=Path("data/theme_pool/pool.json"),
        map_path=Path("data/ths_theme_map.json"),
        members_path=Path("data/ths_concept_members.json"),
    )
    if result.get("market_total") is None:
        print(f"theme next day: {day} 涨停池缺失，整块不印", file=sys.stderr)
        return {}
    result["analysis_date"] = prev_date
    result["source_analysis"] = prev_key
    path = theme_next_day.dump(day, result, Path("data/theme_next_day"))
    if path:
        d = result.get("distribution") or {}
        print(
            f"theme next day: {prev_key} -> {day} 题材 {result.get('themes')} "
            f"放大 {d.get('amplified', 0)} / 未放大 {d.get('flat', 0)} / 不参与 {d.get('absent', 0)}"
        )
    return result


_BOARD_MF_RAW: Dict[str, Any] = {}


def _ths_main_force_maps() -> Tuple[Dict[str, float], Dict[str, float]]:
    """同花顺概念/行业板块主力净额（亿元）名称映射；失败对应侧返回空表，不阻断晚报。

    取数时带板块代码（with_code=True），原始结果留在 _BOARD_MF_RAW 供盘后落盘
    data/board_flow/<date>.json 复用，同一轮晚报不重复调同花顺。
    """
    global _BOARD_MF_RAW
    _BOARD_MF_RAW = {}
    try:
        from src.processing import ths_stock_metrics as _sm
        data = _sm.fetch_board_main_force(with_code=True) or {}
        _detail = getattr(_sm, "LAST_BOARD_FORCE_DETAIL", None) or {}
        _auth = _detail.get("auth") if isinstance(_detail.get("auth"), dict) else {}
        _con = _detail.get("concept") if isinstance(_detail.get("concept"), dict) else {}
        _ind = _detail.get("industry") if isinstance(_detail.get("industry"), dict) else {}
        print(
            f"main_force: 概念 {_detail.get('concept_rows', 0)} 行 / 行业 {_detail.get('industry_rows', 0)} 行；"
            f"认证 {_auth.get('elapsed_s', '—')}s，概念 {_con.get('elapsed_s', '—')}s，"
            f"行业 {_ind.get('elapsed_s', '—')}s（同花顺板块主力净额）"
        )
    except Exception as exc:  # noqa: BLE001
        print(f"main_force: 同花顺板块主力净额取数失败: {exc}", file=sys.stderr)
        return {}, {}
    _BOARD_MF_RAW = {
        "concept": data.get("concept") or {},
        "industry": data.get("industry") or {},
    }

    def _one(kind: str) -> Dict[str, float]:
        out: Dict[str, float] = {}
        for name, hit in (data.get(kind) or {}).items():
            if isinstance(hit, dict) and isinstance(hit.get("net"), (int, float)):
                out[str(name)] = float(hit["net"])
        return out

    return _one("concept"), _one("industry")


def _ths_main_force_map() -> Dict[str, float]:
    """同花顺板块主力净额（名称合并映射，兼容旧调用）。"""
    concept, industry = _ths_main_force_maps()
    merged = dict(concept)
    merged.update(industry)
    return merged


def _strength_trend(date: str, days: int = 5) -> Dict[str, Any]:
    """概念板块连续走强／走弱：读已落盘的全量涨跌幅自己算。

    模型拿到的是「连续几天同向、今天比区间均值高多少」，不是让它对着几百个
    板块自己数。只给两端各 8 个，中间的不进 prompt。
    """
    files = sorted(HISTORY_DIR.glob("*.json"))
    seq: List[tuple] = []
    nets: Dict[str, Any] = {}
    for path in reversed(files):
        if str(date or "") and path.stem > str(date):
            continue
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows = rec.get("strength_all") or []
        if not rows:
            continue
        if not nets:
            # 最新一天的同花顺主力净额（亿元），跟涨跌幅一起给模型。
            nets = {str(r.get("name")): r.get("main_force_net") for r in rows if r.get("name")}
        seq.append((path.stem, {str(r.get("name")): r.get("pct") for r in rows if r.get("name")}))
        if len(seq) >= days:
            break
    if len(seq) < 2:
        return {}
    names = set()
    for _, m in seq:
        names |= set(m)
    scored = []
    for name in names:
        vals = [m.get(name) for _, m in seq]
        vals = [float(v) for v in vals if isinstance(v, (int, float))]
        if len(vals) < 2:
            continue
        run = 0
        for v in vals:
            if v > 0 and run >= 0:
                run += 1
            elif v < 0 and run <= 0:
                run -= 1
            else:
                break
        avg = sum(vals) / len(vals)
        scored.append(
            {
                "name": name,
                "pct": round(vals[0], 2),
                "days": len(vals),
                "run": run,
                "avg": round(avg, 2),
                "gap": round(vals[0] - avg, 2),
                "main_force_net": nets.get(name),
            }
        )
    strong = sorted((x for x in scored if x["run"] >= 2), key=lambda x: (-x["run"], -x["gap"]))[:8]
    weak = sorted((x for x in scored if x["run"] <= -2), key=lambda x: (x["run"], x["gap"]))[:8]
    return {"dates": [d for d, _ in seq], "strengthening": strong, "weakening": weak}


CROSSWALK_PATH = Path("data/theme_crosswalk.json")


def _norm_board(name: str) -> str:
    """板块名去掉「概念／板块／指数」尾词再比，两边命名习惯不一样。"""
    text = unescape_markdown_label(name).strip()
    for tail in ("概念", "板块", "指数", "行业"):
        if text.endswith(tail) and len(text) > len(tail):
            text = text[: -len(tail)]
    return text


def _load_theme_crosswalk(path: Path = CROSSWALK_PATH) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


# §15 三档：share 低有两种相反原因，概念太宽（只算沾边）与概念更细分。
# rev_share 高说明概念里的股票多半是我们的成员，属后一种。
TIER_RANK = {"strong": 2, "partial": 1, "weak": 0}


def _tier_of(share: Any, rev_share: Any) -> str:
    s = share if isinstance(share, (int, float)) else 0.0
    r = rev_share if isinstance(rev_share, (int, float)) else None
    if (r is not None and max(r, 0.5) == r) or (max(s, 0.5) == s and (r is None or max(r, 0.3) == r)):
        return "strong"
    if max(s, 0.2) == s or (r is not None and max(r, 0.3) == r):
        return "partial"
    return "weak"


def _load_industry_theme_map(path: Path = Path("data/industry_theme_map.json")) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}

def _board_theme_map(
    flow_trend: Dict[str, Any],
    crosswalk: Dict[str, Any],
    limit: int = 3,
    industry: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """资金面板的板块名 ↔ 连板网题材名。

    两套命名对不上（半导体对芯片），所以不按字面套，按成员共现查：
    板块名先归一到同花顺概念，再由概念回连板网题材，share 是重合股票占题材成员比。
    概念层不中时再查行业层（data/industry_theme_map.json，东财 EM 行业共现），
    how 标 concept（概念精确）／contains（概念包含）／industry（行业层）。
    """
    index: Dict[str, List[Dict[str, Any]]] = {}
    for theme, rows in (crosswalk.get("by_theme") or {}).items():
        for row in rows or []:
            key = _norm_board(row.get("concept"))
            if not key:
                continue
            index.setdefault(key, []).append(
                {"theme": theme, "share": row.get("share"), "hit": row.get("hit"), "rev_share": row.get("rev_share"), "tier": _tier_of(row.get("share"), row.get("rev_share"))}
            )
    ind_index: Dict[str, List[Dict[str, Any]]] = {}
    for iname, irows in ((industry or {}).get("by_industry") or {}).items():
        ikey = _norm_board(iname)
        if not ikey:
            continue
        for row in irows or []:
            ind_index.setdefault(ikey, []).append(
                {"theme": row.get("theme"), "share": row.get("share"), "hit": row.get("hit"),
                 "rev_share": row.get("rev_share"), "tier": _tier_of(row.get("share"), row.get("rev_share"))}
            )
    matched: List[Dict[str, Any]] = []
    unmatched: List[str] = []
    seen: List[str] = []
    for board in flow_trend.get("boards") or []:
        name = str(board.get("name") or board.get("board") or "")
        if not name or name in seen:
            continue
        seen.append(name)
        key = _norm_board(name)
        cands = index.get(key)
        how = "concept"
        if not cands:
            hits = [k for k in index if len(k) >= 2 and (k in key or key in k)]
            hits.sort(key=len, reverse=True)
            cands = []
            for k in hits[:2]:
                cands.extend(index[k])
            if cands:
                how = "contains"
        if not cands and ind_index:
            cands = ind_index.get(key)
            how = "industry"
            if not cands:
                hits = [k for k in ind_index if len(k) >= 2 and (k in key or key in k)]
                hits.sort(key=len, reverse=True)
                cands = []
                for k in hits[:2]:
                    cands.extend(ind_index[k])
                if cands:
                    how = "industry"
        if not cands:
            unmatched.append(name)
            continue
        rows = sorted(cands, key=lambda x: (-TIER_RANK[x["tier"]], -(x.get("share") or 0)))[:limit]
        matched.append({"board": name, "how": how, "themes": rows})
    tiers = {"strong": 0, "partial": 0, "weak": 0}
    for row in matched:
        for r in row["themes"]:
            tiers[r["tier"]] += 1
    return {"count": len(matched), "tiers": tiers, "matched": matched, "unmatched": unmatched}


def _load_flow_history(date: str, days: int = 5) -> List[Dict[str, Any]]:
    """最近几个交易日的板块资金方向，新到旧。只读已落盘的档，缺的日子不补。"""
    files = sorted(HISTORY_DIR.glob("*.json"))
    out: List[Dict[str, Any]] = []
    for path in reversed(files):
        if str(date or "") and path.stem > str(date):
            continue
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append(
            {
                "date": rec.get("date") or path.stem,
                "board_in": rec.get("board_in") or [],
                "board_out": rec.get("board_out") or [],
            }
        )
        if len(out) >= days:
            break
    return out


def _flow_trend(history: List[Dict[str, Any]]) -> Dict[str, Any]:
    """今日资金面板里的板块，在过去几日是不是同一个方向、量在变大还是变小。

    单日净流入是一个事实；连续三天净流入且每天更多，才是「钱在往这儿走」。
    只给今日出现在两组里的板块：全量板块×10 日会把 prompt 塞满，而模型只需要
    知道今天这些名字的来历。缺某天就记 null，不当 0，也不拿它当「转方向」。
    """
    days = [d.get("date") for d in history]
    if not history:
        return {"days": [], "count": 0, "boards": []}
    today = history[0]
    names: List[str] = []
    for bucket in ("board_in", "board_out"):
        for r in today.get(bucket) or []:
            name = str(r.get("name") or "")
            if name and name not in names:
                names.append(name)

    def amount(day: Dict[str, Any], name: str):
        for bucket in ("board_in", "board_out"):
            for r in day.get(bucket) or []:
                if str(r.get("name") or "") == name:
                    v = r.get("amount")
                    return v if isinstance(v, (int, float)) else None
        return None

    boards = []
    for name in names:
        series = [amount(day, name) for day in history]
        head = series[0]
        in_streak = out_streak = 0
        for v in series:
            if v is None:
                break
            if v > 0:
                if out_streak:
                    break
                in_streak += 1
            elif v < 0:
                if in_streak:
                    break
                out_streak += 1
            else:
                break
        prev = series[1] if len(series) > 1 else None
        boards.append(
            {
                "name": name,
                "series": series,
                "today": head,
                "in_streak": in_streak,
                "out_streak": out_streak,
                "absent_days": sum(1 for v in series if v is None),
                # 净额差值（亿元）：正 = 流入加速，负 = 流出扩大。昨日缺失则不算。
                "net_accel": round(head - prev, 2) if head is not None and prev is not None else None,
            }
        )
    return {"days": days, "count": len(days), "boards": boards}


def _board_flow_model(extra: Dict[str, Any]) -> Dict[str, Any]:
    """把全量行业/概念资金表压成模型能读的上下各 8 条。"""
    bf = (extra or {}).get("board_flow") or {}
    if not isinstance(bf, dict) or not bf:
        return {}

    def _pick(rows: List[Dict[str, Any]], all_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        rows = [r for r in (rows or []) if isinstance(r, dict) and r.get("name")]
        if not rows:
            return {"in": [], "out": []}

        def slim(r: Dict[str, Any]) -> Dict[str, Any]:
            return {
                k: r.get(k)
                for k in (
                    "name", "pct", "net", "net_3d", "net_5d", "net_10d",
                    "tail_delta", "turnover", "limit_up", "leader", "leader_pct",
                )
            }

        return {
            "in": [slim(r) for r in board_flow_rank(rows, all_rows, True, 8)],
            "out": [slim(r) for r in board_flow_rank(rows, all_rows, False, 8)],
        }

    raw_concept = [r for r in (bf.get("concept") or []) if isinstance(r, dict) and r.get("name")]
    concept = board_flow_visible(raw_concept)
    excluded = board_flow_excluded(raw_concept)
    all_rows = [r for r in (bf.get("industry") or []) if isinstance(r, dict) and r.get("name")] + concept
    return {
        "source": bf.get("source") or "",
        "fallback_level": bf.get("fallback_level"),
        "as_of": bf.get("as_of") or "",
        "status": bf.get("status") or "",
        "missing_fields": bf.get("missing_fields") or [],
        "industry": _pick(bf.get("industry") or [], all_rows),
        "concept": _pick(concept, all_rows),
        "excluded": excluded,
    }


def _ths_board_flow() -> Dict[str, Any]:
    """同花顺第二层兜底：只有当日主力净额、成交额、涨幅，没有多日累计。"""
    import thsdk  # noqa: PLC0415 - 可选依赖，未安装时由调用方降级

    thsdk.auth()

    def _val(obj: Any, key: str) -> Any:
        return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)

    def _rows(items: Any) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for obj in items or []:
            name = str(_val(obj, "name") or "")
            if not name:
                continue
            net = _val(obj, "main_force_net_inflow")
            turnover = _val(obj, "turnover")
            pct = _val(obj, "change_percent")
            out.append(
                {
                    "id": str(_val(obj, "ths_code") or ""),
                    "name": name,
                    "pct": round(float(pct), 2) if isinstance(pct, (int, float)) else None,
                    "net": round(float(net) / 100000000, 2) if isinstance(net, (int, float)) else None,
                    "turnover": round(float(turnover) / 100000000, 2) if isinstance(turnover, (int, float)) else None,
                    "leader": "",
                    "leader_code": "",
                    "limit_up": None,
                    "tail_delta": None,
                    "net_3d": None,
                    "net_5d": None,
                    "net_10d": None,
                    "advancing_count": _val(obj, "advancing_count"),
                    "declining_count": _val(obj, "declining_count"),
                }
            )
        return out

    industry = _rows(thsdk.industry_block_quotes(limit=500))
    concept = _rows(thsdk.concept_block_quotes(limit=500))
    if not industry and not concept:
        raise ValueError("ths board flow empty")
    now = datetime.now(timezone(timedelta(hours=8)))
    stamp = now.strftime("%Y-%m-%d %H:%M")
    return {
        "source": "ths",
        "fallback_level": 2,
        "date": now.strftime("%Y-%m-%d"),
        "as_of": stamp,
        "captured_at": stamp,
        "status": "closed" if now.strftime("%H:%M") >= "15:00" else "intraday",
        "industry": industry,
        "concept": concept,
        "missing_fields": ["net_3d", "net_5d", "net_10d", "tail_delta", "limit_up", "leader"],
    }


def _attach_board_flow(payload: Dict[str, Any], date: str) -> None:
    """两层取行业/概念资金：连板网 → 同花顺凭证主力净额（仅当日）；任一层成功即停。

    2026-12-27 B2：东财 board_flow 不再参与（主力净额唯一兜底通道是凭证 thsdk）。
    """
    extra = payload.setdefault("extra", {})
    errors = payload.setdefault("errors", [])
    now = datetime.now(timezone(timedelta(hours=8)))
    today = now.strftime("%Y-%m-%d")
    try:
        bf = fetch_board_flow()
        if str(bf.get("date") or "") != date:
            raise ValueError(f"live date {bf.get('date') or '(none)'} != {date}")
        ths_quotes.attach_leader_pct(bf)
        if bf.get("leader_pct_error"):
            errors.append(f"leader_pct: {bf['leader_pct_error']}")
        extra["board_flow"] = bf
        return
    except Exception as exc:  # noqa: BLE001
        errors.append(f"lianban board_flow: {exc}")
    if date != today:
        errors.append(f"board_flow: {date} 非今日，跳过同花顺实时兜底")
        return
    try:
        bf = _ths_board_flow()
        ths_quotes.attach_leader_pct(bf)
        extra["board_flow"] = bf
    except Exception as exc:  # noqa: BLE001
        errors.append(f"ths board_flow: {exc}")


def _overheat_map(payload: Dict[str, Any]) -> Dict[str, List[str]]:
    """最近 2 个交易日内被标过热的线，``{线名: [MM-DD]}``。

    两个源取并集，不是二选一：

    * ``data/mainline_snapshot.json`` —— 早报跑时写入（src/main.py L282），
      最新只到前一交易日，晚报这时它天然缺今天；
    * 矩阵 —— 晚报此刻抓的，最新就是今天，但 ``build`` 后只保留今天一天的火焰。

    只取 snapshot 会漏掉今天新过热的线；只取矩阵会丢昨天的。
    """
    dates = (payload.get("matrix") or {}).get("dates") or []
    recent = set(dates[:2])
    out: Dict[str, List[str]] = {}
    try:
        snap = json.loads(
            Path("data/mainline_snapshot.json").read_text(encoding="utf-8")
        )
        for line, days in (snap.get("overheat") or {}).items():
            hit = [d for d in (days or []) if d in recent]
            if hit:
                out[str(line)] = sorted(set(hit))
    except (OSError, ValueError):
        pass
    today = dates[0] if dates else ""
    for row in (payload.get("matrix") or {}).get("lines") or []:
        line = row.get("line")
        if not line:
            continue
        if row.get("state") != "过热" and not row.get("hot_mark"):
            continue
        prev = out.get(line) or []
        if today and today not in prev:
            out[line] = sorted(set(prev + [today]))
    return out


def _mainline_10d(matrix: Dict[str, Any]) -> Dict[str, Any]:
    """每条线的 10 日涨停家数，按日期对齐成数组，全量给。

    原本只给涨停家数前 8 条、且只给近 5 天。一条线昨天 12 家、今天 2 家，如果
    今天掉出前八，模型就看不到它退潮。过热按连板网自己的门槛标出来，不让模型
    自己猜哪条算过热。
    """
    dates = list(matrix.get("dates") or [])
    rows = []
    for r in matrix.get("lines") or []:
        series = r.get("series") or {}
        counts = [int(series.get(d) or 0) for d in dates]
        # 形态字段：模型能从 counts 自己数出来，但数错一天就把「连续 7 天收缩」写成「8 天」。
        # 宁可让代码算好推导量，模型只负责读形态下结论。
        active_run = 0
        for c in counts:
            if c:
                active_run += 1
            else:
                break
        zero_run = 0
        for c in counts:
            if not c:
                zero_run += 1
            else:
                break
        peak_value = max(counts) if counts else 0
        rows.append(
            {
                "line": r.get("line"),
                "counts": counts,
                "today": r.get("today"),
                "state": r.get("state"),
                "streak": r.get("streak"),
                "hot_days": sum(1 for c in counts if c >= OVERHEAT_LIMIT),
                "absent_days": sum(1 for c in counts if not c),
                "active_run": active_run,
                "zero_run": zero_run,
                "peak_value": peak_value,
                # 0 = 今天见顶；越大说明见顶越早、衰得越久。
                "peak_day_offset": counts.index(peak_value) if counts else None,
                "new_entrant": bool((counts[0] if counts else 0) and len(counts) > 1 and not counts[1]),
                "dropped": bool(len(counts) > 1 and counts[1] and not counts[0]),
            }
        )
    rows.sort(key=lambda x: (-(x.get("today") or 0), -(x.get("hot_days") or 0)))
    # 今日排名（按涨停家数，1 起）；排名 > 8 但今天还有涨停的，属于「跌出前列但未归零」。
    for row in rows:
        today_n = row.get("today") or 0
        rank = None
        if today_n:
            rank = sum(1 for other in rows if (other.get("today") or 0) > today_n) + 1
        row["rank_today"] = rank
        row["off_list_not_zero"] = bool(today_n and rank and rank > 8)
    return {"dates": dates, "overheat_at": OVERHEAT_LIMIT, "lines": rows}


def _external_macro_input(payload: Dict[str, Any]) -> Dict[str, Any]:
    """发报时点的外部因子读数，只作次日推演的参考输入。

    晚报的主体是已经收完的今天；这一组到 18:30 还在走（美债、美元、离岸人民币、
    金铜油、费半），决定明早估值锚的正是它们。用户 2026-12-11 裁定：不加板块、
    不改版面，只把数喂给模型当辅助信息，用不用由模型自己判断。

    所以这里只做三件事：按固定顺序搬 items、带上 as_of、把缺项换成中文名。
    不做方向映射（涨＝利多哪条线），那是模型的事——代码一旦映射，就会替它下结论。
    取不到就返回空 dict，输入里是空对象，模型据此知道这期没有，不许自己补数。
    """
    raw = payload.get("macro") or {}
    items: List[Dict[str, Any]] = []
    for x in raw.get("items") or []:
        if not isinstance(x, dict) or x.get("pct") is None:
            continue
        row: Dict[str, Any] = {
            "name": x.get("name"),
            "pct": x.get("pct"),
            "value": x.get("value"),
        }
        if x.get("unit"):
            row["unit"] = x.get("unit")
        # 10Y 走独立通道，带基点；其余六项没有这个字段，不要补。
        if x.get("bp") is not None:
            row["bp"] = x.get("bp")
        if x.get("time"):
            row["time"] = x.get("time")
        if x.get("date"):
            row["date"] = x.get("date")
        items.append(row)
    if not items:
        return {}
    return {
        "as_of": raw.get("as_of") or "",
        "items": items,
        "missing": raw.get("missing_names") or [],
    }


def build_model_input(payload: Dict[str, Any]) -> Dict[str, Any]:
    """The day's numbers arranged as relations, not as a list of facts.

    A flat set of counts gives a model nothing to do but repeat them. What makes
    a judgement possible is that every number arrives with something to be
    compared against: yesterday beside today, the three-day average beside both,
    a line's share of all limit-ups beside its sector's return, the day's breadth
    beside its concentration, and the site's own written read beside the numbers.

    Two taxonomies are kept apart on purpose. ``today_themes`` is the page's
    same-day breakdown (fine-grained, carries the driver and the leader);
    ``industry_lines`` is the ten-day matrix (coarse, carries the trend). Their
    counts do not add up to the same total, so they are never merged here and the
    prompt forbids the model from adding them.
    """
    kpi = payload.get("kpi") or {}
    matrix = payload.get("matrix") or {}
    # 个股题材归属：本地索引（同花顺 F10 概念页）倒查，按代码对齐。
    concepts = payload.get("concepts") or {}
    day = matrix.get("day") or {}
    panel = _panel_map(payload)
    extra = payload.get("extra") or {}

    def value(label: str) -> Optional[str]:
        row = panel.get(label)
        return row["value"] if row else None

    def sub(label: str) -> str:
        row = panel.get(label)
        return row["sub"] if row else ""

    def delta(label: str) -> Optional[float]:
        hit = re.search(r"较前值\s*([+-]?[\d.]+)", sub(label))
        return float(hit.group(1)) if hit else None

    # 2026-12-22 审计 P1-1：炸板率只认一个口径——炸板 ÷ (涨停 + 炸板)，用卡面
    # 两个分项数算。第三方小字自报的「炸板率 x%（昨 y%）」与它的分项数对不上
    # （12-22 自报 47.5%，分项算出 46.7%），只拿来打日志，不再喂给模型。
    zb_sub = sub("炸板")
    zb_today = _zhaban_rate_pct(kpi.get("limit_up"), kpi.get("zhaban"))
    zb_prev = None
    _d_lu, _d_zb = delta("涨停"), delta("炸板")
    if zb_today is not None and _d_lu is not None and _d_zb is not None:
        zb_prev = _zhaban_rate_pct(
            float(kpi.get("limit_up")) - _d_lu, float(kpi.get("zhaban")) - _d_zb
        )
    _zb_text = re.search(r"率\s*([\d.]+)%", zb_sub)
    if _zb_text and zb_today is not None:
        _text_rate = float(_zb_text.group(1))
        if abs(_text_rate - zb_today) >= 0.05:
            print(
                f"zhaban: 第三方自报炸板率 {_text_rate}% 与分项计算 {zb_today}% 不一致，"
                "采用分项计算值",
                file=sys.stderr,
            )
    breadth_sub = sub("上涨/下跌")
    up_ratio = re.search(r"红盘\s*([\d.]+)%", breadth_sub)
    trin = re.search(r"TRIN\s*([\d.]+)", breadth_sub)
    yl = panel.get("昨涨停今表现") or {}
    yl_sub = yl.get("sub", "")
    yl_median = re.search(r"中位\s*(-?[\d.]+)%", yl_sub)
    yl_red = re.search(r"翻红\s*([\d.]+)%", yl_sub)
    margin = _row_by_prefix(panel, "融资余额")[1]

    strength = {x["name"]: x for x in (extra.get("strength") or [])}

    lines = []
    for row in sorted(matrix.get("lines") or [], key=lambda x: (-x.get("today", 0), -x.get("prev", 0)))[:8]:
        # A line dark for two sessions is history, not a candidate for tomorrow.
        if row.get("today", 0) == 0 and row.get("prev", 0) == 0 and row.get("streak", 0) == 0:
            continue
        series = row.get("series") or {}
        recent = [series.get(d, 0) for d in (matrix.get("dates") or [])[:5]]
        item: Dict[str, Any] = {
            "line": row["line"],
            "limit_up": row["today"],
            "prev": row["prev"],
            "avg3_prior": row.get("base3"),
            "delta_1d": row["delta1"],
            "delta_3d": row["delta3"],
            "streak": row["streak"],
            "state": row["state"],
            "share_of_all_limit_up_pct": row.get("share"),
            "peak_10d": max(series.values()) if series else row["today"],
            "recent5": recent,
        }
        if row["line"] in strength:
            item["sector_strength_pct"] = strength[row["line"]]["pct"]
        lines.append(item)

    # The same-day breakdown, kept whole: this is the only place the driver text
    # and the named leader exist. It used to be joined onto the matrix rows by
    # name, and the names never match (光刻机（胶） vs 芯片), so both fields were
    # silently dropped and the model had no catalyst at all.
    if day.get("stale"):
        # The page's 每日主线 block is still on the previous session, but the
        # matrix column for today is current. Fall back to it: same 产业线
        # taxonomy as industry_lines, no driver text, and marked so the model
        # knows the two views carry the same numbers.
        themes = [
            {
                "theme": x["line"],
                "limit_up": x["today"],
                "driver": "",
                "leader": "",
                "fallback": "industry_lines",
            }
            for x in lines
            if x.get("today", 0) > 0
        ]
    else:
        themes = [
            {
                "theme": x.get("name"),
                "limit_up": x.get("count"),
                "driver": x.get("driver") or "",
                "leader": x.get("leader") or "",
            }
            for x in (day.get("lines") or [])
            if x.get("name")
        ]

    flows = {
        label: [{"name": r["name"], "amount": r["amount"], "pct": r["pct"]} for r in rows[:5]]
        for label, rows in (extra.get("flows") or {}).items()
    }
    # The panel's own one-line rule and its total travel with the names: without
    # them "优选蓄势" is just five tickers, and a model cannot know that this
    # template is the one built for tomorrow rather than for today's strength.
    screeners = {
        label: {
            "why": block.get("why") or "",
            "total": block.get("total"),
            "rows": [
                {
                    "name": r["name"],
                    "code": r.get("code") or "",
                    "themes": (concepts.get(r.get("code") or "") or {}).get("themes") or [],
                    "sector": r["sector"],
                    "mainline": r.get("mark") or "",
                    "gain60": r["gain60"],
                    "from_high": r["from_high60"],
                    "above_ma20": r.get("ma20"),
                    "vol_ud": r.get("vol_ud"),
                }
                for r in block.get("rows", [])[:5]
            ],
        }
        for label, block in (payload.get("filter") or {}).items()
    }
    # 休市那一组只有 note 没有 items：给模型的是原因本身，不是一个空对象。
    # 空对象等于告诉它「有这一栏但没数」，它会顺着补上隔夜涨跌——那正是页面
    # 已经删掉的旧数据。短名与页面同一套（亚太／美股），期指标签原样带时点。
    overseas: Dict[str, Any] = {}
    for _g in extra.get("overseas") or []:
        _label = str(_g.get("label") or "").split(" · ")[0]
        _items = {x["name"]: x["pct"] for x in (_g.get("items") or [])}
        if _items:
            overseas[_label] = _items
        elif _g.get("note"):
            overseas[_label] = str(_g["note"])
    # 双保险：parse_day_review 已把没过当日校验的正文清空，这里再按凭证挡一次，
    # 防止别的路径把 ai_review 直接塞进 payload。旧缓存没有 date_verified
    # 字段（None），按可信处理，免得回补历史日期时整段消失。
    lianban = payload.get("lianban") or {}
    third_party = (
        str(lianban.get("ai_review") or "").strip()
        if lianban.get("date_verified") is not False
        else ""
    )

    # 龙虎榜的票大多不在三张面板前 5，所以归属要两个来源一起查：面板的 sector，
    # 和当日题材明细的 members（海立股份、江化微这类只在 members 里）。两个都查不到
    # 就留空——让模型知道"归属未知"，好过替它猜一个。
    theme_watch = _theme_watch(payload)
    theme_of: Dict[str, str] = {}
    for t in theme_watch:
        for m in t.get("members") or []:
            theme_of.setdefault(
                (m.get("name") or "").replace(" ", ""), t.get("theme") or ""
            )
    sector_of: Dict[str, str] = {}
    for block in (payload.get("filter") or {}).values():
        for row in block.get("rows") or []:
            sector_of[row["name"].replace(" ", "")] = row.get("sector") or ""
    # 当日题材名先摆好，好把索引倒查出的题材名对回当日口径。
    today_names = [t.get("theme") or "" for t in theme_watch if t.get("theme")]
    today_key = {_theme_key(n): n for n in today_names}

    def _today_of(themes: List[str]) -> List[str]:
        """索引题材名 -> 当日题材名，只做去括号后的同名匹配。

        这只是名称归一化，不是业务同义：光刻胶与「光刻机（胶）」能对上，
        但「家用电器」与「家电」对不上，那种情况留给模型自己判断。
        """
        out: List[str] = []
        for name in themes:
            hit = today_key.get(_theme_key(name))
            if hit and hit not in out:
                out.append(hit)
        return out

    lhb_raw = payload.get("lhb") or {}
    lhb_rows = []
    for x in (lhb_raw.get("items") or [])[:15]:
        key = (x.get("name") or "").replace(" ", "")
        hit = concepts.get(x.get("code") or "") or {}
        lhb_rows.append(
            {
                "name": x.get("name"),
                "sector": sector_of.get(key, ""),
                "theme": theme_of.get(key, ""),
                # 索引倒查的归属：themes 是 lianban 题材库里的标准名，
                # concepts 是同花顺原始概念，why 是公司自己披露的业务关联。
                "themes": hit.get("themes") or [],
                "today_themes": _today_of(hit.get("themes") or []),
                "concepts": [
                    c.get("name") for c in (hit.get("concepts") or [])[:6] if c.get("name")
                ],
                "why": ((hit.get("concepts") or [{}])[0] or {}).get("why") or "",
                "chg": x.get("chg"),
                "net": x.get("net"),
                "reason": x.get("reason"),
                "seat": x.get("seat"),
            }
        )

    # extra["signals"] 故意不进这里：它是对一段行情的跨日结构判断，不定期更新，
    # 和当日盘面不同期。喂给模型只会让它把两段时间混在一起讲。
    return {
        "date": kpi.get("date"),
        "session": {
            "phase": kpi.get("emotion_phase"),
            # degree / leader / leader_badge all ride on the 每日主线 block; a
            # stale block means they describe the previous session, so they are
            # withheld rather than passed off as today's.
            "degree": None if day.get("stale") else day.get("degree"),
            # 只有通过当日校验的 status 才能代表「今天定版了」：前一天那份
            # 也是 final，拿它当代理会把今天的盘面说成已定版。
            "settled": (
                (payload.get("lianban") or {}).get("status")
                if (payload.get("lianban") or {}).get("date_verified")
                else kpi.get("_status")
            ),
            "leader": None if day.get("stale") else day.get("leader"),
            "leader_badge": None if day.get("stale") else day.get("leader_badge"),
        },
        "breadth": {
            "limit_up": kpi.get("limit_up"),
            "limit_down": kpi.get("limit_down"),
            "lianban": kpi.get("lianban"),
            "max_board": kpi.get("max_board"),
            "seal_rate_pct": kpi.get("seal_rate_pct"),
            "zhaban": kpi.get("zhaban"),
            "zhaban_rate_pct": zb_today,
            "zhaban_rate_prev_pct": zb_prev,
            "adv": kpi.get("adv"),
            "dec": kpi.get("dec"),
            "up_ratio_pct": float(up_ratio.group(1)) if up_ratio else None,
            "trin": float(trin.group(1)) if trin else None,
            "new_high_63": value("新高/新低63日"),
            "turnover": value("两市成交"),
            # 2026-12-18 审计 P2-10：成交额变化直接给页头那句（如「较前日 -48亿」），
            # 模型照抄即可，不再自己相减或截断成 -47 亿。
            "turnover_change": sub("两市成交"),
            "margin_balance": margin.get("value"),
            "margin_change": margin.get("sub"),
        },
        "change_vs_prev": {
            "limit_up": delta("涨停"),
            "limit_down": delta("跌停"),
            "lianban": delta("连板"),
            "max_board": delta("最高板"),
            "seal_rate_pt": delta("封板率"),
            "zhaban_rate_pt": round(zb_today - zb_prev, 1)
            if zb_today is not None and zb_prev is not None
            else None,
        },
        "relay": {
            "mean_pct": _num(yl.get("value")),
            "median_pct": float(yl_median.group(1)) if yl_median else None,
            "red_ratio_pct": float(yl_red.group(1)) if yl_red else None,
        },
        "indices": extra.get("indices") or [],
        "breadth_history": extra.get("breadth") or {},
        "industry_lines": lines,
        "mainline_10d": _mainline_10d(matrix),
        # 一次读盘两处用：原始十日两组名单给模型自己看，形态推导量（连续天数、加速度）交给代码算。
        "flow_history": (flow_hist := _load_flow_history(_payload_date(payload), days=10)),
        "flow_trend": (flow_trend := _flow_trend(flow_hist)),
        "board_theme_map": _board_theme_map(flow_trend, _load_theme_crosswalk(), industry=_load_industry_theme_map()),
        "strength_trend": _strength_trend(_payload_date(payload), days=5),
        "today_themes": themes,
        "theme_watch": theme_watch,
        "mainline_pullback": _pullback_cached(payload),
        "money_flow": flows,
        "board_flow": _board_flow_model(extra),
        "candidates": screeners,
        "overseas": overseas,
        # 发报时点的外部因子：参考输入，不出版面（2026-12-11）。
        "external_macro": _external_macro_input(payload),
        "next_day_base_rate": extra.get("forecast") or {},
        "lhb": {"header": lhb_raw.get("header") or "", "items": lhb_rows},
        "third_party_review": third_party,
        # 盘中的政策与产业快讯：只给时间、原文、正文点到名的板块与当日涨幅。
        # 模型据此写「消息面」那半段；空数组表示今天确实没抓到，不是没有催化。
        "catalysts": [
            {
                "time": it.get("time"),
                "text": it.get("text"),
                "boards": [
                    {"name": b.get("name"), "pct": b.get("pct")}
                    for b in (it.get("boards") or [])
                ],
            }
            for it in ((payload.get("catalysts") or {}).get("items") or [])
        ],
        # 昨日自己写下的观察点，加今天早盘与收盘的读数：让它逐条回检。
        "prior_watch": _prior_watch_input(payload, _payload_date(payload)),
        # 上一期蓄势入选题材：用于「连续入选须写明理由」。
        "prior_focus": _prior_focus_input(_payload_date(payload)),
        # 今日早报的落盘：隔夜外围、09:45 开盘异动、收盘对照、早报点到且今日涨停的票。
        # 2026-12-15 第三方评估：晚报只承接了前一日早报，没有承接当日早报。
        "morning_today": payload.get("morning_today")
        if payload.get("morning_today") is not None
        else _morning_today(payload, _payload_date(payload)),
    }


def _watch_from_text(text: Any, kind: str = "观察点") -> List[Dict[str, Any]]:
    """从一段正文里抽「若……则……」观察点，供回检使用；不改写原句。"""
    raw = str(text or "").strip()
    out: List[Dict[str, Any]] = []
    if not raw:
        return out
    for m in re.finditer(r"(若[^。；;]+?)(?:，|,)?则([^。；;]+)", raw):
        cond = m.group(1).strip(" ：:，,")
        then = m.group(2).strip(" 。；;")
        if not cond or not then:
            continue
        if any(x["if"] == cond for x in out):
            continue
        out.append({"kind": kind, "if": cond, "then": then, "metric": "其他"})
    return out


def _reconcile_watch(
    sections: List[Dict[str, Any]], risk: str, model_watch: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """让 next-day-brief 的 watch 与正文同源（2026-12-17 审计 P0-1）。"""
    extracted: List[Dict[str, Any]] = []
    for sec in sections or []:
        for w in _watch_from_text(sec.get("p"), "观察点"):
            if not any(x["if"] == w["if"] for x in extracted):
                extracted.append(w)
    for w in _watch_from_text(risk, "风险"):
        if not any(x["if"] == w["if"] for x in extracted):
            extracted.append(w)
    if not extracted:
        return model_watch
    out: List[Dict[str, Any]] = []
    for i, w in enumerate(extracted):
        mw = next((m for m in model_watch if str(m.get("if") or "").strip() == w["if"]), None)
        if mw is None and i < len(model_watch):
            mw = model_watch[i]
        if mw:
            w["metric"] = mw.get("metric") or w["metric"]
            if w["kind"] == "观察点" and mw.get("kind") in ("观察点", "风险"):
                w["kind"] = mw["kind"]
        out.append(w)
    if out != model_watch:
        print("watch: 已按正文重拆观察点，确保 JSON 与正文同源", file=sys.stderr)
    return out


def _clamp_watch_turnover(
    watch: List[Dict[str, Any]],
    sections: List[Dict[str, Any]],
    doc: Dict[str, Any],
    today_turnover_yi: Any,
) -> List[Dict[str, Any]]:
    """P1-6 硬校验：成交额观察门槛必须落在今日值 ±10% 内，超界则夹到边界并同步正文。"""
    try:
        today = float(today_turnover_yi)
    except (TypeError, ValueError):
        return watch
    if today <= 0:
        return watch
    lo, hi = today * 0.9, today * 1.1
    for w in watch or []:
        if not isinstance(w, dict):
            continue
        cond = str(w.get("if") or "")
        if "成交额" not in cond:
            continue
        m = re.search(r"(\d+(?:\.\d+)?)\s*(万亿|亿)", cond)
        if not m:
            continue
        raw_num = m.group(1)
        unit = m.group(2)
        val = float(raw_num)
        val_yi = val * 10000 if unit == "万亿" else val
        if lo <= val_yi <= hi:
            continue
        if val_yi > hi:
            new_yi = int(hi // 100) * 100
        else:
            new_yi = int(-(-lo // 100) * 100)
        if new_yi <= 0:
            continue
        if unit == "万亿":
            new_num = f"{new_yi / 10000:.2f}".rstrip("0").rstrip(".")
        else:
            new_num = str(new_yi)
        old_tok = m.group(0)
        new_tok = new_num + unit
        if old_tok == new_tok:
            continue
        w["if"] = cond.replace(old_tok, new_tok, 1)
        for sec in sections or []:
            if isinstance(sec, dict) and isinstance(sec.get("p"), str):
                sec["p"] = sec["p"].replace(old_tok, new_tok)
        if isinstance(doc.get("risk"), str):
            doc["risk"] = doc["risk"].replace(old_tok, new_tok)
        print(
            f"watch: 成交额门槛 {old_tok} 超出今日 {today:.0f} 亿的 ±10%，已调整为 {new_tok}",
            file=sys.stderr,
        )
    return watch


def _prior_watch_from_trace(source_date: str) -> Dict[str, Any]:
    """读上一期 ai_trace 的正文（sections / risk），不从 JSON 的 watch 字段猜。"""
    if not source_date:
        return {}
    path = Path("data") / "ai_trace" / f"{source_date}.json"
    try:
        trace = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(trace, dict):
        return {}
    watch: List[Dict[str, Any]] = []
    conclusions: List[Dict[str, str]] = []
    for sec in trace.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        text = str(sec.get("p") or "").strip()
        if not text:
            continue
        found = _watch_from_text(text, "观察点")
        if found:
            watch.extend(found)
        if "趋势展望" in str(sec.get("h") or ""):
            cut = text
            for marker in ("观察点一", "观察点1", "观察点：", "观察点:"):
                pos = cut.find(marker)
                if pos > 0:
                    cut = cut[:pos]
                    break
            if not cut or cut == text:
                pos = cut.find("若")
                if pos > 0:
                    cut = cut[:pos]
            cut = cut.strip(" 。；;")
            if cut:
                conclusions.append({"section": "趋势展望", "text": cut})
    risk = str(trace.get("risk") or "").strip()
    if risk:
        risk_watch = _watch_from_text(risk, "风险")
        for w in risk_watch:
            if not any(x["if"] == w["if"] for x in watch):
                watch.append(w)
        conclusions.append({"section": "明日风险", "text": risk})
    return {"watch": watch, "conclusions": conclusions}


def _prior_focus_input(date: str) -> Dict[str, Any]:
    """上一期晚报「蓄势（优选潜伏）」与「主线低位补涨」入选的题材与个股，供连续入选写理由。"""
    base = Path("data") / "focus_themes"
    if not date:
        return {}
    out: Dict[str, Any] = {}
    best = None
    try:
        for p in sorted(base.glob("*.json")):
            if p.stem < date:
                best = p
    except OSError:
        best = None
    if best is not None:
        try:
            doc = json.loads(best.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = None
        if isinstance(doc, dict):
            buckets = doc.get("buckets") or {}
            rows = buckets.get("潜伏") or buckets.get("蓄势") or []
            xushi = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                theme = str(r.get("theme") or "").strip()
                if not theme:
                    continue
                xushi.append({"theme": theme, "stocks": r.get("stocks") or []})
            out = {
                "source_date": doc.get("date") or best.stem,
                "xushi_themes": [x["theme"] for x in xushi],
                "xushi": xushi,
            }
    # 主线低位补涨的连续入选看台账 model.主线：只有带 role=补涨 的题材才算入过补涨池。
    try:
        ledger = focus_ledger.latest_before(date)
    except Exception:
        ledger = None
    if isinstance(ledger, dict):
        pullback = []
        for r in ((ledger.get("model") or {}).get("主线") or []):
            if not isinstance(r, dict):
                continue
            theme = str(r.get("theme") or "").strip()
            names = [
                str(s.get("name") or "").strip()
                for s in (r.get("stocks") or [])
                if isinstance(s, dict) and str(s.get("role") or "").strip() == "补涨" and str(s.get("name") or "").strip()
            ]
            if theme and names:
                pullback.append({"theme": theme, "stocks": names})
        if pullback:
            if not out:
                out = {
                    "source_date": str(ledger.get("date") or ""),
                    "xushi_themes": [],
                    "xushi": [],
                }
            out["mainline_pullback_themes"] = [x["theme"] for x in pullback]
            out["mainline_pullback"] = pullback
    if out:
        out.setdefault("mainline_pullback_themes", [])
        out.setdefault("mainline_pullback", [])
    return out


def _check_repeat_reasons(date: str, read: Any) -> None:
    """连续入选蓄势、主线低位补涨的题材必须写明理由；缺失只记日志，不替模型编理由。"""
    if not isinstance(read, dict):
        return
    prior = _prior_focus_input(date) or {}
    prev = set(prior.get("xushi_themes") or [])
    prev_pb = set(prior.get("mainline_pullback_themes") or [])
    focus = read.get("focus") or {}
    missing = []
    for item in (focus.get("潜伏") or []):
        if not isinstance(item, dict):
            continue
        theme = str(item.get("theme") or "").strip()
        if theme and theme in prev and not str(item.get("reason") or "").strip():
            missing.append(theme)
    if missing:
        print("focus: 蓄势连续入选但未写理由：" + "、".join(missing), file=sys.stderr)
    missing_pb = []
    for item in (focus.get("主线") or []):
        if not isinstance(item, dict):
            continue
        theme = str(item.get("theme") or "").strip()
        has_pb = any(
            isinstance(st, dict) and str(st.get("role") or "").strip() == "补涨"
            for st in (item.get("stocks") or [])
        )
        if theme and theme in prev_pb and has_pb and not str(item.get("reason") or "").strip():
            missing_pb.append(theme)
    if missing_pb:
        print("focus: 主线低位补涨连续入选但未写理由：" + "、".join(missing_pb), file=sys.stderr)


def _prior_watch_input(payload: Dict[str, Any], date: str) -> Dict[str, Any]:
    """前一日晚报写下的观察点，连同今天早盘与收盘的实际读数。

    只做搬运与对齐，不做判断：判断交给模型，判据全在这个 dict 里，它不许
    自己找数。早盘与收盘分两个键，是因为两边口径不同——早盘 23 只封板、
    收盘 53 只，混着说就是错的。

    前一日的晚报没有 watch（2026-12-10 之前的老页面只有正文段落）时返回
    空 dict，页面不印这一段：没有观察点可回检，不等于「今天没有回检」。
    """
    try:
        doc = next_day.load(date)
    except Exception as exc:  # noqa: BLE001 - 读不到前一日的报不该拖垮晚报
        print(f"prior watch: {exc}", file=sys.stderr)
        return {}
    if not doc:
        return {}
    watch = [
        w for w in (doc.get("watch") or [])
        if isinstance(w, dict) and str(w.get("if") or "").strip()
    ]
    # 2026-12-17 审计 P0-1：回检引文必须来自上一期读者看到的正文。优先读
    # ai_trace 的 sections/risk；读不到正文才退回页面 JSON 的 watch。
    source_date = str(doc.get("_source_date") or "")
    trace_view = _prior_watch_from_trace(source_date)
    watch_source = "JSON"
    if trace_view.get("watch"):
        watch = list(trace_view["watch"])
        watch_source = "正文"
    if not watch:
        return {}

    snap = next_day.opening_snapshot(date)
    morning: Dict[str, Any] = {}
    if snap:
        early = snap.get("today") or {}
        morning = {
            "window": snap.get("window") or opening.CUT_LABEL,
            "sealed": early.get("sealed_open"),
            "broken": early.get("broken_open"),
            "max_board": early.get("max_board"),
            "top_boards": [
                {"name": r.get("name"), "boards": r.get("lbc")}
                for r in (early.get("top_boards") or [])
            ][:6],
        }

    kpi = payload.get("kpi") or {}
    breadth = (payload.get("breadth_history") or {}).get("today") or {}
    close = {
        "limit_up": kpi.get("limit_up"),
        "limit_down": kpi.get("limit_down"),
        "lianban": kpi.get("lianban"),
        "max_board": kpi.get("max_board"),
        "seal_rate_pct": kpi.get("seal_rate_pct"),
        "adv": kpi.get("adv"),
        "dec": kpi.get("dec"),
        "turnover_yi": breadth.get("turnover_yi"),
        "turnover_vs_ma20_x": breadth.get("turnover_vs_ma20_x"),
    }
    # 2026-12-18 审计 P2-10：带成交额门槛的观察点先算好原始值比较，模型照抄，
    # 不再用两位小数的「1.35 万亿」判断条件是否触发。
    ty = close.get("turnover_yi")
    if isinstance(ty, (int, float)) and ty > 0:
        for w in watch:
            if not isinstance(w, dict):
                continue
            cond = str(w.get("if") or "")
            if "成交额" not in cond:
                continue
            m = re.search(r"(\d+(?:\.\d+)?)\s*(万亿|亿)", cond)
            if not m:
                continue
            th_yi = float(m.group(1)) * (10000 if m.group(2) == "万亿" else 1)
            rel = "高于" if ty >= th_yi else "低于"
            w["turnover_check"] = (
                f"今日两市成交 {ty / 10000:.2f} 万亿（{ty:,.0f} 亿），{rel}阈值 {m.group(0)}"
                f"（差 {abs(ty - th_yi):,.0f} 亿）；回检必须写原始值与阈值比较"
            )
    return {
        "source_date": source_date,
        "watch": watch,
        "watch_source": watch_source,
        "conclusions": trace_view.get("conclusions") or [],
        "morning": morning,
        "close": close,
    }


def _morning_member_name(raw: Any) -> str:
    """``赛力斯(601127)`` → ``赛力斯``；带「（近 10 日走弱）」等后缀时一并剥掉。"""
    text = str(raw or "").strip()
    return re.sub(r"[（(]\d{6}[)）].*$", "", text).strip()


def _stock_name_key(name: Any) -> str:
    """股票名比对用：去空格，全角字母数字转半角。

    2026-12-18 审计 P2-15：开盘高标里的「粤宏远Ａ」（全角 Ａ）与涨停池里的
    「粤宏远A」（半角 A）按字面比不相等，收盘仍涨停也被当成炸板、从盘后对比里
    漏掉。展示名照原样，比对只用这份归一化后的键。
    """
    s = str(name or "").replace(" ", "")
    return "".join(chr(ord(c) - 0xFEE0) if "！" <= c <= "～" else c for c in s)


def _morning_today(
    payload: Dict[str, Any], date: str, data_dir: Optional[Path] = None
) -> Dict[str, Any]:
    """今日早报 → 晚报可用的兑现事实（2026-12-15 第三方评估）。

    读早报落盘 ``morning_history/<date>.json``、隔夜快照 ``morning_overnight/<date>.json``、
    09:45 开盘快照 ``opening/<yyyymmdd>.json``，再和今日收盘涨停池对齐。
    只做搬运与对齐，不判断因果；任一份缺了就少那一项，全缺返回空 dict。
    """
    if not date:
        return {}
    base = Path(data_dir) if data_dir is not None else Path("data")

    def _load(path: Path) -> Dict[str, Any]:
        try:
            if path.is_file():
                doc = json.loads(path.read_text(encoding="utf-8"))
                return doc if isinstance(doc, dict) else {}
        except Exception:  # noqa: BLE001 - 缺一份不该挡出报
            pass
        return {}

    history = _load(base / "morning_history" / f"{date}.json")
    overnight = _load(base / "morning_overnight" / f"{date}.json")
    opening = _load(base / "opening" / f"{date.replace('-', '')}.json")
    zt_doc = _load(base / "zt_pool" / f"{date}.json")
    if not history and not overnight and not opening:
        return {}

    zt_rows = [r for r in (zt_doc.get("rows") or []) if isinstance(r, dict) and r.get("name")]
    zt_by_name = {str(r.get("name")).replace(" ", ""): r for r in zt_rows}
    zt_names = set(zt_by_name)

    # 今日题材归属：先用 theme_watch 成员，再退回涨停池板块。
    today_theme: Dict[str, str] = {}
    theme_counts: List[Dict[str, Any]] = []
    for card in payload.get("theme_watch") or []:
        if not isinstance(card, dict):
            continue
        theme = str(card.get("theme") or "").strip()
        if not theme:
            continue
        members = [m for m in card.get("members") or [] if isinstance(m, dict)]
        for m in members:
            name = str(m.get("name") or "").replace(" ", "").strip()
            if name:
                today_theme.setdefault(name, theme)
        up = [m for m in members if str(m.get("board") or "").strip()]
        if up:
            theme_counts.append({"name": theme, "count": len(up)})
    theme_counts.sort(key=lambda x: -int(x.get("count") or 0))
    if not theme_counts:
        day = (payload.get("matrix") or {}).get("day") or {}
        for line in day.get("lines") or []:
            try:
                n = int(line.get("count") or 0)
            except (TypeError, ValueError):
                n = 0
            if line.get("name") and n > 0:
                theme_counts.append({"name": line.get("name"), "count": n})
        theme_counts.sort(key=lambda x: -int(x.get("count") or 0))

    hits: List[Dict[str, Any]] = []
    seen: set = set()

    def _add_hit(name: str, theme: str, title: str) -> None:
        key = name.replace(" ", "")
        if not key or key in seen or key not in zt_names:
            return
        row = zt_by_name.get(key) or {}
        seen.add(key)
        hits.append(
            {
                "name": key,
                "theme": today_theme.get(key) or theme or "",
                "sector": str(row.get("sector") or "").strip(),
                "board": row.get("boards"),
                "title": title,
            }
        )

    for item in history.get("items") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        for th in item.get("themes") or []:
            if not isinstance(th, dict):
                continue
            th_name = str(th.get("name") or "").strip()
            for raw in th.get("members") or []:
                _add_hit(_morning_member_name(raw), th_name, title)
        # 标题里直接点到涨停股名的（如「赛力斯发布物理 AI 品牌」）。
        for name in zt_names:
            if name and name in title:
                _add_hit(name, "", title)

    ov: Dict[str, Any] = {}
    if overnight:
        ov = {
            "close_date": overnight.get("close_date") or "",
            "indices": overnight.get("indices") or [],
            "macro_line": str(overnight.get("macro_line") or "").strip(),
            "macro_map": str(overnight.get("macro_map") or "").strip(),
            "event_note": str(overnight.get("event_note") or "").strip(),
            "holiday": overnight.get("holiday") or {},
        }

    op_today = (opening.get("today") or {}) if opening else {}
    op: Dict[str, Any] = {}
    if op_today:
        op = {
            "sealed_open": op_today.get("sealed_open"),
            "broken_open": op_today.get("broken_open"),
            "max_board": op_today.get("max_board"),
            "top_boards": [
                {"name": r.get("name"), "boards": r.get("lbc")}
                for r in (op_today.get("top_boards") or [])[:5]
                if isinstance(r, dict) and r.get("name")
            ],
        }

    kpi = payload.get("kpi") or {}
    opened_names = [
        str(r.get("name")).replace(" ", "")
        for r in op.get("top_boards") or []
        if r.get("name")
    ]
    close: Dict[str, Any] = {
        "limit_up": kpi.get("limit_up"),
        "max_board": kpi.get("max_board"),
        "lianban": kpi.get("lianban"),
        "opening_kept": [
            n for n in opened_names if _stock_name_key(n) in {_stock_name_key(x) for x in zt_names}
        ],
        "top_themes": theme_counts[:5],
    }
    return {
        "date": date,
        "reported": len(history.get("items") or []) if history else 0,
        "overnight": ov,
        "opening": op,
        "close": close,
        "hits": hits[:8],
    }


def _theme_key(text: Any) -> str:
    """题材名去括号与空白：``数字经济(量子科技)`` 与 ``数字经济`` 对得上。"""
    raw = re.sub(r"[（(][^）)]*[）)]", "", unescape_markdown_label(text))
    return re.sub(r"\s+", "", raw)


def _batch_quote_extras(codes: Any, day: str) -> Dict[str, Dict[str, Any]]:
    """当日成交额（万元）与量比，一次批量取；失败重试一次。

    只给昨日回验的 stock_today 补字段；取不到就不写，不拿别的字段顶替。
    """
    out: Dict[str, Dict[str, Any]] = {}
    uniq = [
        c
        for c in dict.fromkeys(str(x or "").strip() for x in codes or [])
        if len(c) == 6 and c.isdigit()
    ]
    for i in range(0, len(uniq), 40):
        query = ",".join(_sina_symbol(c) for c in uniq[i : i + 40])
        text = ""
        for attempt in (1, 2):
            try:
                req = urllib.request.Request(
                    "https://qt.gtimg.cn/q=" + query, headers={"User-Agent": UA}
                )
                text = urllib.request.urlopen(req, timeout=12).read().decode("gbk", "replace")
                break
            except Exception as exc:  # noqa: BLE001 - 补字段，取不到不该挡出报
                print(f"prior result quote extras failed (try {attempt}): {exc}", file=sys.stderr)
        for line in text.split(";"):
            if '"' not in line:
                continue
            fields = line.split('"')[1].split("~")
            if len(fields) < 50:
                continue
            stamp = str(fields[30] or "")
            if day and len(stamp) >= 8 and f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}" != day:
                continue
            try:
                out[fields[2]] = {"amount_wan": float(fields[37]), "vol_ratio": float(fields[49])}
            except (TypeError, ValueError):
                continue
    return out


def _batch_pct(codes: Any, day: str) -> Dict[str, float]:
    """当日涨跌幅（%），一次批量取。

    只给「未成立」那几条补一个实际读数用。晚报跑在收盘后，行情就是当日收盘；
    返回的日期不是今天、或者取不到，一律留空——把上一交易日的涨跌印成今天的，
    比不印更糟。
    """
    out: Dict[str, float] = {}
    uniq = [
        c
        for c in dict.fromkeys(str(x or "").strip() for x in codes or [])
        if len(c) == 6 and c.isdigit()
    ]
    for i in range(0, len(uniq), 40):
        query = ",".join(_sina_symbol(c) for c in uniq[i : i + 40])
        text = ""
        for attempt in (1, 2):
            try:
                req = urllib.request.Request(
                    "https://qt.gtimg.cn/q=" + query, headers={"User-Agent": UA}
                )
                text = urllib.request.urlopen(req, timeout=12).read().decode("gbk", "replace")
                break
            except Exception as exc:  # noqa: BLE001 - 补一个读数，取不到不该挡出报
                print(f"prior result quote failed (try {attempt}): {exc}", file=sys.stderr)
        for line in text.split(";"):
            if '"' not in line:
                continue
            fields = line.split('"')[1].split("~")
            if len(fields) < 33:
                continue
            stamp = str(fields[30] or "")
            if day and len(stamp) >= 8:
                got = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
                if got != day:
                    continue
            try:
                out[fields[2]] = float(fields[32])
            except (TypeError, ValueError):
                continue
    return out


def _signal_eval(
    signal: Any,
    stocks: Any,
    stock_pct: Any,
    prev_rows: Dict[str, Any],
    today_rows: Dict[str, Any],
    strength: Any,
) -> Dict[str, Any]:
    """把昨日 signal 里能核对的个股/板块条件，和今天的事实逐条对上。

    只核对能由行情事实判断的子条件（晋级 N 连板、跟随某概念反弹）；
    核对不了的保持空，不把「题材没进主线追踪」当成条件落空。
    """
    text = str(signal or "").strip()
    names = [
        str(s.get("name") or "").strip()
        for s in stocks or []
        if isinstance(s, dict) and str(s.get("name") or "").strip()
    ]
    pct_by_name = {
        str(s.get("name") or "").strip(): s.get("pct")
        for s in stock_pct or []
        if isinstance(s, dict) and str(s.get("name") or "").strip()
    }
    subject = next((n for n in names if n in text), "")
    m = re.search(r"晋级\s*(\d+)\s*(?:连板|板)", text)
    target = int(m.group(1)) if m else None
    if not subject and target:
        for n in names:
            try:
                b = int((prev_rows.get(n) or {}).get("boards") or 0)
            except (TypeError, ValueError):
                b = 0
            if b == target - 1:
                subject = n
                break
    if not subject and names:
        subject = names[0]
    checks: List[Dict[str, Any]] = []
    if target and subject:
        tr = today_rows.get(subject) or {}
        try:
            tb = int(tr.get("boards") or 0)
        except (TypeError, ValueError):
            tb = 0
        is_zt = subject in today_rows or tb >= 1
        pct = pct_by_name.get(subject)
        if is_zt and tb >= target:
            ctext = f"{subject}今日涨停，晋级{target}连板"
            met = True
        elif is_zt:
            ctext = f"{subject}今日涨停（{tb}连板），未晋级{target}连板"
            met = False
        else:
            if isinstance(pct, (int, float)):
                move = f"涨{pct:.1f}%" if pct > 0 else (f"跌{abs(pct):.1f}%" if pct < 0 else "平盘")
                ctext = f"{subject}今日{move}、未涨停，未晋级{target}连板"
            else:
                ctext = f"{subject}今日未涨停，未晋级{target}连板"
            met = False
        checks.append({"kind": "boards", "text": ctext, "met": met})
    concept = None
    for row in sorted(strength or [], key=lambda x: -len(str(x.get("name") or ""))):
        nm = str(row.get("name") or "").strip()
        if nm and nm in text:
            concept = row
            break
    kw = next((k for k in ("反弹", "转强", "走强") if k in text), None)
    if kw:
        cname = str(concept.get("name") or "").strip() if concept else ""
        # 只有「随 X 反弹/走强」才拿 X 板块当主语；「在 X 领域走强」说的是个股本身。
        concept_actor = bool(cname) and any(
            f"{pre}{cname}" in text for pre in ("随", "跟随", "随 ", "跟随 ")
        )
        word = {"反弹": "反弹", "转强": "转强", "走强": "走强"}[kw]
        if concept_actor:
            try:
                cpct = float(concept.get("pct"))
            except (TypeError, ValueError):
                cpct = None
            if cpct is not None:
                met = cpct > 0
                move = f"涨{cpct:.2f}%" if cpct > 0 else (f"跌{abs(cpct):.2f}%" if cpct < 0 else "平盘")
                checks.append(
                    {
                        "kind": "concept",
                        "text": f"{cname}今日{move}，" + (f"已{word}" if met else f"未{word}"),
                        "met": met,
                    }
                )
        elif subject and subject in text and text.find(subject) < text.find(kw):
            # 只认「个股名在走强之前」的句子；「若板块走强，则带动 XX」说的是板块，不拿 XX 顶替。
            spct = pct_by_name.get(subject)
            if isinstance(spct, (int, float)):
                met = spct > 0
                move = f"涨{spct:.2f}%" if spct > 0 else (f"跌{abs(spct):.2f}%" if spct < 0 else "平盘")
                checks.append(
                    {
                        "kind": "subject",
                        "text": f"{subject}今日{move}，" + (f"已{word}" if met else f"未{word}"),
                        "met": met,
                    }
                )
    met_all = None
    if checks:
        met_all = all(c["met"] for c in checks)
    return {
        "subject": subject,
        "subject_pct": pct_by_name.get(subject) if subject else None,
        "checks": checks,
        "condition_met": met_all,
    }


def _prior_result(payload: Dict[str, Any], day: str) -> Dict[str, Any]:
    """前一交易日晚报的三类判断，今天逐条核验。

    只读台账与当日行情，不重新判断：中没中由 ``focus_ledger.verify()`` 当晚写下，
    这里负责把它印出来，并给未成立的那几条补一个实际涨跌。台账缺失、没回填、
    或回填的不是今天，都整块不印并打一行日志——宁可少一段，也不印一份对不上的。
    """
    prev = focus_ledger.latest_before(day)
    if not prev:
        print(f"prior result: {day} 之前没有晚报推荐记录，整块不印", file=sys.stderr)
        return {}
    verify = prev.get("verify") or {}
    verdicts = verify.get("verdicts") or []
    if not verdicts:
        print(f"prior result: {prev.get('date')} 那份推荐没有兑现结果，整块不印", file=sys.stderr)
        return {}
    checked_on = str(verify.get("checked_on") or "")
    if checked_on != day:
        print(
            f"prior result: {prev.get('date')} 的兑现结果记在 {checked_on or '空'}，"
            f"不是 {day}，整块不印",
            file=sys.stderr,
        )
        return {}

    # 老台账（2026-12-11 之前回填的）只有 hit／why，没有 status、signal、stocks。
    # 缺 status 时按 hit 推断：宁可把「无样本」算成未成立，也不让整块因为字段缺失
    # 变成 0/0；缺 signal／stocks 时从同一份台账的 model 里按题材名补回来。
    model_rows: Dict[str, Dict[str, Any]] = {}
    for rows in (prev.get("model") or {}).values():
        for row in rows or []:
            if isinstance(row, dict) and row.get("theme"):
                model_rows[_theme_key(row.get("theme"))] = row
    for v in verdicts:
        if not v.get("status"):
            v["status"] = "hit" if v.get("hit") else "miss"
        row = model_rows.get(_theme_key(v.get("theme"))) or {}
        if not v.get("signal"):
            v["signal"] = str(row.get("signal") or "").strip()
        if not v.get("stocks"):
            v["stocks"] = [
                {
                    "name": str(s.get("name") or "").strip(),
                    "role": str(s.get("role") or "").strip(),
                }
                for s in row.get("stocks") or []
                if isinstance(s, dict) and str(s.get("name") or "").strip()
            ]

    buckets: Dict[str, Dict[str, int]] = {}
    for bucket in focus_ledger.BUCKETS:
        judged = [
            v
            for v in verdicts
            if v.get("bucket") == bucket and v.get("status") in ("hit", "miss")
        ]
        buckets[bucket] = {
            "hit": sum(1 for v in judged if v.get("hit")),
            "total": len(judged),
        }

    miss = [v for v in verdicts if v.get("status") == "miss"]
    no_sample = [v for v in verdicts if v.get("status") == "no_sample"]
    # 只在「主线低位补涨」出现、不在「明日关注」展示的题材：单列一行，不进兑现分母。
    pullback_only: List[str] = []
    pullback_merged: List[str] = []
    for rows in (prev.get("model") or {}).values():
        for row in rows or []:
            if isinstance(row, dict) and row.get("shown") is False:
                theme = str(row.get("theme") or "").strip()
                if theme and theme not in pullback_only:
                    pullback_only.append(theme)
    # 2026-12-18 审计 P2-16：上一期同时进了主线的补涨题材（补涨股挂在主线条目下），
    # 不在 pullback_only 里；单记一份，页面写明「已并入主线、不重复计」。
    for rows in (prev.get("model") or {}).values():
        for row in rows or []:
            if not isinstance(row, dict) or row.get("shown") is False:
                continue
            theme = str(row.get("theme") or "").strip()
            if not theme or theme in pullback_only or theme in pullback_merged:
                continue
            if any(
                isinstance(s, dict) and str(s.get("role") or "").strip() == "补涨"
                for s in (row.get("stocks") or [])
            ):
                pullback_merged.append(theme)

    # 未成立条目补实际涨跌：个股走批量行情，板块用当日题材表里的板块涨幅。
    codes = _name_code_map(payload)
    hit_items = [
        v for v in verdicts if isinstance(v, dict) and v.get("status") == "hit"
    ]
    wanted = [
        codes.get(str(s.get("name") or ""))
        for v in miss + hit_items
        for s in v.get("stocks") or []
    ]
    want_codes = [c for c in wanted if c]
    pct = _batch_pct(want_codes, day)
    quote_extras = _batch_quote_extras(want_codes, day)
    failed_quotes = [c for c in dict.fromkeys(want_codes) if c not in pct]
    if failed_quotes:
        print(
            f"prior result: 个股行情取数失败（已重试）{len(failed_quotes)} 只："
            + "、".join(failed_quotes),
            file=sys.stderr,
        )
    sector = {
        _theme_key(item.get("theme")): item.get("sector_strength_pct")
        for item in payload.get("today_themes") or []
        if item.get("sector_strength_pct") is not None
    }
    prev_rows: Dict[str, Any] = {}
    try:
        doc = json.loads((ZT_DIR / f"{prev.get('date')}.json").read_text(encoding="utf-8"))
        for r in doc.get("rows") or []:
            nm = str(r.get("name") or "").strip()
            if nm:
                prev_rows[nm] = r
                code = str(r.get("code") or "").strip()
                if len(code) == 6 and code.isdigit():
                    codes.setdefault(nm.replace(" ", ""), code)
    except (OSError, ValueError):
        prev_rows = {}
    today_rows: Dict[str, Any] = {}
    for r in zt_pool.normalize_rows(payload.get("em_zt") or []):
        nm = str(r.get("name") or "").strip()
        if nm:
            today_rows[nm] = r
    zt_ready = bool(today_rows)
    if not zt_ready:
        print(
            "prior result: 涨停池为空或未取到，limit_up 记 null（不当成未涨停）",
            file=sys.stderr,
        )
    strength = ((payload.get("extra") or {}).get("strength_all") or [])
    if not strength:
        try:
            doc = json.loads((HISTORY_DIR / f"{day}.json").read_text(encoding="utf-8"))
            strength = doc.get("strength_all") or []
        except (OSError, ValueError):
            strength = []
    strength_by_key = {
        _theme_key(x.get("name")): x
        for x in strength
        if isinstance(x, dict) and str(x.get("name") or "").strip()
    }
    line_today = {
        _theme_key(x.get("line")): int(x.get("today") or 0)
        for x in ((payload.get("matrix") or {}).get("lines") or [])
        if isinstance(x, dict) and str(x.get("line") or "").strip()
    }
    for v in miss + hit_items:
        rows = []
        for s in v.get("stocks") or []:
            name = str(s.get("name") or "")
            code = codes.get(name)
            rows.append({"name": name, "pct": pct.get(code) if code else None})
        v["stock_pct"] = rows
        theme_key = _theme_key(str(v.get("theme") or ""))
        st = strength_by_key.get(theme_key) or {}
        sector_pct = sector.get(theme_key)
        if sector_pct is None and st.get("pct") is not None:
            sector_pct = st.get("pct")
        v["sector_pct"] = sector_pct
        v["theme_net"] = st.get("main_force_net")  # 2026-12-28 只采用主力净额
        v["in_mainline"] = bool(line_today.get(theme_key, 0) >= 2) or "进主线追踪" in str(v.get("why") or "")
        v["stock_today"] = []
        for s in v.get("stocks") or []:
            name = str(s.get("name") or "").strip()
            if not name:
                continue
            code = codes.get(name)
            tr = today_rows.get(name) or {}
            try:
                tb = int(tr.get("boards") or 0)
            except (TypeError, ValueError):
                tb = 0
            # 2026-12-18 审计 P1-3/P1-19：涨停以涨停池字段为准，不按 member_ups 推断；
            # 涨停池没取到（为空）时 limit_up 记 null，区分「当日无涨停」与「没取到」。
            extra_q = (quote_extras.get(code) or {}) if code else {}
            row = {
                "name": name,
                "pct": pct.get(code) if code else None,
                "limit_up": bool(tb) if zt_ready else None,
                "boards": (tb or None) if zt_ready else None,
                "amount_wan": extra_q.get("amount_wan"),
                "vol_ratio": extra_q.get("vol_ratio"),
            }
            if not code:
                row["pct_note"] = "代码缺失，未取行情"
            elif code not in pct:
                row["pct_note"] = "取数失败（已重试）"
            if code and code in pct and not extra_q:
                row["extras_note"] = "成交额/量比取数失败（已重试）"
            v["stock_today"].append(row)
        v["theme_today"] = {
            "zt_count": v.get("theme_zt_count"),
            "zt_names": list(v.get("theme_zt_names") or [])[:5],
            "sector_pct": sector_pct,
            "net_yi": st.get("main_force_net"),
            "in_mainline": v["in_mainline"],
            "code_why": str(v.get("why") or ""),
        }
        v["signal_eval"] = _signal_eval(
            v.get("signal"), v.get("stocks"), rows, prev_rows, today_rows, strength
        )

    total = sum(x["total"] for x in buckets.values())
    hit = sum(x["hit"] for x in buckets.values())
    layers: Dict[str, int] = {}
    for v in verdicts:
        layer = str(v.get("layer") or "").strip()
        if layer:
            layers[layer] = layers.get(layer, 0) + 1
    # 名字对不上分类的那几条单独计数：日志要能区分「真没炒」与「没得比」。
    unaligned = [v for v in no_sample if v.get("name_aligned") is False]
    tail = f"{len(no_sample) - len(unaligned)} 个今天未出现明显资金炒作迹象、题材成员无涨停"
    if unaligned:
        tail += f"，{len(unaligned)} 个题材名与盘面分类尚需对齐、今日不做判断"
    print(
        f"prior result: {prev.get('date')} 晚报推荐 {total + len(no_sample)} 个题材："
        f"{total} 个看得出结果、兑现 {hit} 个，{len(miss)} 个没兑现，"
        f"{tail}",
        file=sys.stderr,
    )
    return {
        "source_date": prev.get("date"),
        "rule_version": prev.get("rule_version"),
        "checked_on": day,
        "buckets": buckets,
        "hit": hit,
        "total": total,
        "layers": layers,
        "items": verdicts,
        "miss": miss,
        "no_sample": no_sample,
        "pullback_only": pullback_only,
        "pullback_merged": pullback_merged,
    }


_NO_INDEPENDENT_CONCLUSION = "该观察点无独立结论"
_DIRECTION_WORDS = ("偏多", "偏空", "中性")


def _split_then_else(then: Any) -> Tuple[str, str]:
    """把「若…则 B；否则 C」的 then 拆成 (B, C)；无「否则」时 C 为空串。"""
    t = str(then or "").strip()
    for sep in ("；否则", ";否则", "，否则", ",否则", "否则"):
        if sep in t:
            a, b = t.split(sep, 1)
            b = b.strip(" ，,；;。")
            if b.startswith("则"):
                b = b[1:].strip(" ，,；;。")
            return a.strip(" ，,；;。"), b
    return t.strip(" ，,；;。"), ""


def _normalize_watch_review(
    review: List[Dict[str, Any]], prior_watch: Optional[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """回检模板：整体结论 1 条 + 每个观察点/风险各 1 条（12-18 审计第 2/18 条）。

    - 模型把同一句整体结论复制到多条时，只留第一条作整体结论，其余按上一期
      「若…则 B；否则 C」切 then 句：触发取 B、未触发取 C，切不出写
      「该观察点无独立结论」；
    - prior_watch 里有、模型没回检的条目补一条「无法判定」，不静默丢掉。
    """
    watch = [w for w in ((prior_watch or {}).get("watch") or []) if isinstance(w, dict)]
    by_if = {str(w.get("if") or "").strip(): w for w in watch if str(w.get("if") or "").strip()}
    counts: Dict[str, int] = {}
    for r in review:
        c = str(r.get("conclusion") or "").strip()
        if c:
            counts[c] = counts.get(c, 0) + 1
    overall_done = any(str(r.get("kind") or "") == "整体结论" for r in review)
    for r in review:
        cond = str(r.get("if") or "").strip()
        c = str(r.get("conclusion") or "").strip()
        dup = bool(c) and counts.get(c, 0) > 1
        restated = c.startswith(("若", "如果")) and "则" in c
        if dup and not overall_done and any(k in c for k in _DIRECTION_WORDS):
            r["kind"] = "整体结论"
            overall_done = True
            continue
        if not (not c or dup or restated):
            continue
        w = by_if.get(cond) or {}
        then_a, else_b = _split_then_else(w.get("then"))
        triggered = str(r.get("triggered") or "").strip()
        if triggered == "未触发":
            new_c = else_b or _NO_INDEPENDENT_CONCLUSION
        else:
            new_c = then_a or _NO_INDEPENDENT_CONCLUSION
        r["conclusion"] = new_c
        if new_c == _NO_INDEPENDENT_CONCLUSION and not str(r.get("conclusion_verdict") or "").strip():
            r["conclusion_verdict"] = "无法判定"
    have = {str(r.get("if") or "").strip() for r in review}
    for w in watch:
        cond = str(w.get("if") or "").strip()
        if not cond or cond in have:
            continue
        then_a, _else = _split_then_else(w.get("then"))
        review.append(
            {
                "if": cond,
                "then": str(w.get("then") or "").strip(),
                "verdict": "无法判定",
                "evidence": "",
                "kind": str(w.get("kind") or "观察点").strip(),
                "triggered": "无法判定",
                "conclusion": then_a or _NO_INDEPENDENT_CONCLUSION,
                "conclusion_verdict": "无法判定",
                "conclusion_evidence": "模型未回检该条",
            }
        )
    return review


def _parse_read(
    text: str, today_turnover_yi: Any = None, prior_watch: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Accept the JSON contract; fall back to paragraphs so a bad reply still prints.

    The model is told to emit bare JSON. Models sometimes wrap it in a fence or
    add a sentence before it, so the fence and any leading prose are stripped
    before parsing rather than thrown away.
    """
    raw = (text or "").strip()
    if not raw:
        return {}
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            doc = json.loads(raw[start : end + 1])
        except ValueError:
            doc = None
        if isinstance(doc, dict):
            sections = [
                {"h": str(s.get("h") or ""), "p": str(s.get("p") or "").strip()}
                for s in (doc.get("sections") or [])
                if isinstance(s, dict) and str(s.get("p") or "").strip()
            ]
            dissent = _dissent_view(doc.get("dissent"))
            watch = []
            for item in doc.get("watchlist") or []:
                if not isinstance(item, dict):
                    continue
                theme = str(item.get("theme") or "").strip()
                stocks = []
                for st in item.get("stocks") or []:
                    if isinstance(st, dict):
                        name = str(st.get("name") or "").strip()
                        if name:
                            stocks.append(
                                {
                                    "name": name,
                                    "tag": str(st.get("tag") or "").strip(),
                                    "note": str(st.get("note") or "").strip(),
                                }
                            )
                    elif isinstance(st, str) and st.strip():
                        stocks.append({"name": st.strip(), "role": "", "tag": "", "note": ""})
                if theme and stocks:
                    watch.append(
                        {
                            "theme": theme,
                            "signal": str(item.get("signal") or "").strip(),
                            "stocks": stocks,
                        }
                    )
            tomorrow = []
            for item in doc.get("tomorrow_candidates") or []:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                if name:
                    tomorrow.append(
                        {
                            "name": name,
                            "theme": str(item.get("theme") or "").strip(),
                            "note": str(item.get("note") or "").strip(),
                        }
                    )
            # P0-7 的观察点：过去只写进「趋势展望」正文，次日没人读得到。
            # 这里必须透传，否则模型给了也会被白名单挡掉——2026-12-10 首次
            # 落地时漏了这一处，页面 watch 恒为空数组。
            watch_points = []
            for item in doc.get("watch") or []:
                if not isinstance(item, dict):
                    continue
                cond = str(item.get("if") or "").strip()
                then = str(item.get("then") or "").strip()
                if not cond or not then:
                    continue
                watch_points.append(
                    {
                        "kind": str(item.get("kind") or "观察点").strip(),
                        "if": cond,
                        "then": then,
                        "metric": str(item.get("metric") or "其他").strip(),
                    }
                )
            watch_points = _reconcile_watch(sections, str(doc.get("risk") or ""), watch_points)
            watch_points = _clamp_watch_turnover(
                watch_points, sections, doc, today_turnover_yi
            )
            focus = {}
            raw_focus = doc.get("focus")
            if isinstance(raw_focus, dict):
                for bucket in ("潜伏", "主线", "活跃"):
                    items = []
                    for item in raw_focus.get(bucket) or []:
                        if not isinstance(item, dict):
                            continue
                        theme = _CROSS_REF_RE.sub("", str(item.get("theme") or "")).strip()
                        stocks = []
                        for st in item.get("stocks") or []:
                            if isinstance(st, dict):
                                name = str(st.get("name") or "").strip()
                                if name:
                                    stocks.append(
                                        {
                                            "name": name,
                                            # 主线内部分主攻与补涨，模型写在
                                            # role 里；早报台账的补涨档全靠
                                            # 这一列，丢了这个字段整档就空。
                                            "role": str(st.get("role") or "").strip(),
                                            "tag": str(st.get("tag") or "").strip(),
                                            "note": str(st.get("note") or "").strip(),
                                        }
                                    )
                            elif isinstance(st, str) and st.strip():
                                stocks.append({"name": st.strip(), "role": "", "tag": "", "note": ""})
                        if theme and stocks:
                            items.append(
                                {
                                    "theme": theme,
                                    "signal": str(item.get("signal") or "").strip(),
                                    "reason": str(item.get("reason") or "").strip(),
                                    "stocks": stocks,
                                }
                            )
                    if items:
                        focus[bucket] = items
            # 2026-12-16：review 透传。页面 _recap_html 与 ai_trace 都读 read["review"]，
            # 这里返回的是白名单字典；漏了 review 会把模型给的逐条回检整个丢掉
            # （12-16 红项 review=[] 的根因：不是模型没判，是白名单没放行）。
            review = []
            for item in doc.get("review") or []:
                if not isinstance(item, dict):
                    continue
                cond = str(item.get("if") or "").strip()
                verdict = str(item.get("verdict") or "").strip()
                triggered = str(item.get("triggered") or "").strip()
                conclusion = str(item.get("conclusion") or "").strip()
                c_verdict = str(item.get("conclusion_verdict") or "").strip()
                ok_old = verdict in ("成立", "未成立", "无法判定")
                ok_new = triggered in ("触发", "未触发", "无法判定") or c_verdict in (
                    "成立", "不成立", "无法判定"
                )
                if not cond or not (ok_old or ok_new):
                    continue
                row = {
                    "if": cond,
                    "then": str(item.get("then") or "").strip(),
                    "verdict": verdict if ok_old else c_verdict,
                    "evidence": str(item.get("evidence") or "").strip(),
                }
                if triggered or conclusion or c_verdict:
                    row.update(
                        {
                            "kind": str(item.get("kind") or "观察点").strip(),
                            "triggered": triggered if triggered in ("触发", "未触发", "无法判定") else "",
                            "conclusion": conclusion,
                            "conclusion_verdict": c_verdict if c_verdict in ("成立", "不成立", "无法判定") else "",
                            "conclusion_evidence": str(item.get("conclusion_evidence") or "").strip(),
                        }
                    )
                review.append(row)
            if prior_watch is not None:
                review = _normalize_watch_review(review, prior_watch)
            return {
                "poem": str(doc.get("poem") or "").strip(),
                "poem_from": str(doc.get("poem_from") or "").strip(),
                "poem_year": str(doc.get("poem_year") or "").strip(),
                "poem_by": str(doc.get("poem_by") or "").strip(),
                "headline": str(doc.get("headline") or "").strip(),
                "risk": str(doc.get("risk") or "").strip(),
                "sections": sections,
                "block_refs": _clean_block_refs(doc.get("block_refs")),
                "watch": watch_points,
                "review": review,
                "watchlist": watch,
                "tomorrow_candidates": tomorrow,
                "focus": focus,
                "dissent": dissent,
            }
    paras = [p.strip() for p in re.split(r"\n+", raw) if p.strip()]
    return {"headline": "", "sections": [{"h": "", "p": p} for p in paras], "dissent": {"checks": [], "summary": ""}}


# 诗句留痕：每次调用把每一次尝试写进 log/poem.json，只留最近 POEM_LOG_KEEP 次。
POEM_LOG = Path("log") / "poem.json"
POEM_LOG_KEEP = 200


def _write_poem_log(day: str, trace: List[Dict[str, Any]], banned: Any) -> None:
    """把这次调用里诗句的每一次尝试追加进 ``log/poem.json``。

    12-08、12-09 连续两天页面没有开篇引子，手上只有一条 warning，分不清是
    模型主动留空、还是重试时 poem_from 空被 ``if got2 and`` 挡掉。这里只记
    事实——每次拿到的 poem / poem_from / poem_by、落在哪一步、当时禁用了哪些
    题名——不做判断，也不改写任何东西。写不了不报错：留痕不该拖垮晚报。
    """
    try:
        path = POEM_LOG
        path.parent.mkdir(parents=True, exist_ok=True)
        rows: List[Any] = []
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                # 文件坏了就当没有：留痕不值得为一行旧记录停下来。
                loaded = None
            if isinstance(loaded, list):
                rows = loaded
        rows.append(
            {
                "date": day,
                "at": datetime.now(timezone(timedelta(hours=8))).strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                "banned": sorted(str(item) for item in (banned or ())),
                "trace": list(trace),
            }
        )
        path.write_text(
            json.dumps(rows[-POEM_LOG_KEEP:], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001 - 留痕写不了不影响出报
        print(f"poem: 留痕写不了: {exc}", file=sys.stderr)


POEM_ONLY_PROMPT = """你是给 A 股晚报挑开篇引子的人。给你当日的四段研判，选一首诗的一到四句作引子。

规则：
- poem 是必填项，但「贴合」优先于「非空」：不许交白卷，也不许交一首与下面这份盘面事实对不上、或放之四海皆可的励志句。先按最突出的气质找，不合就换一个相邻气质再找，直到有一首能和盘面站在一起。要换的是诗，不是盘面判断。
- 必须是真实存在的诗，字句照原样一个字都不许改；署真名真朝代，年份拿不准就留空。不许编，不许把两首诗各取一句拼起来，不许改字凑气质。
- 诗句不得出现「死」字（如《过零丁洋》「人生自古谁无死」一律不用），含「死」的诗句直接换一首。
- 七言取同一首里相连的两句（14 字）；五言取完整的四句（20 字）。只给诗句本身，句间用原诗标点连写，不加作者、不加书名号、不换行。
- 最近 30 天用过的诗一律不许用，这是硬禁止。{friday}
{recent}

只返回 JSON：{{"poem": "…", "poem_from": "《诗名》", "poem_year": "767", "poem_by": "杜甫（唐）"}}"""


def _poem_facts(payload: Dict[str, Any]) -> str:
    """当日盘面事实的极简版：指数、涨跌家数、涨停、成交额、连板高度。

    只取 ``build_model_input`` 里 kpi 与 breadth 两块——诗句要贴合的是盘面气质，
    不是个股名单，把整份 model input 塞进去只会把短请求变回长请求。
    """
    try:
        facts = build_model_input(payload) or {}
    except Exception as exc:  # noqa: BLE001 - 拼不出来就退到只有四段研判
        print(f"poem: 盘面事实取不到: {exc}", file=sys.stderr)
        return ""
    picked: Dict[str, Any] = {}
    for key in ("kpi", "breadth"):
        block = facts.get(key)
        if not isinstance(block, dict):
            continue
        # 只留有值的字段：一整片 null 发给模型，等于告诉它「没有盘面」，
        # 它就会挑一首通用的——这正是要防的。
        trimmed = {k: v for k, v in block.items() if v not in (None, "", [], {})}
        # 日期不是盘面气质：只剩 date 不算有事实。
        trimmed.pop("date", None)
        if trimmed:
            picked[key] = trimmed
    if not picked:
        return ""
    return json.dumps(picked, ensure_ascii=False)[:900]


def _poem_only_body(
    body: Dict[str, Any],
    read: Dict[str, Any],
    payload: Dict[str, Any],
    banned: Optional[List[str]] = None,
    banned_texts: Optional[List[str]] = None,
    friday_texts: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """空 poem 时的兜底：只给当日盘面事实与四段研判，别的字段一个不要。

    重复同一份长 prompt 拿不到的东西，重复第三次也拿不到——那份 prompt 要同时
    填 sections、watchlist、focus、dissent 四块，模型在结构压力下把 poem 省了。
    这里输出上限 300 token，除了一首诗没有别的地方可省。

    盘面事实与四段研判都拿不到时返回 ``None``，调用方就不发这个请求：那时挑任何
    一首都是「不顾盘面给一首」，正是这条规则要防的。只要有一样在，就照发。
    """
    facts = _poem_facts(payload)
    brief = "\n".join(
        f"{section.get('h') or '研判'}：{str(section.get('p') or '').strip()}"
        for section in (read.get("sections") or [])
        if isinstance(section, dict) and str(section.get("p") or "").strip()
    )[:1500]
    if not facts and not brief:
        # 没有盘面事实也没有研判，挑任何一首都是「不顾盘面给一首」，
        # 那正是这条规则要防的。宁可留空并留痕。
        return None
    parts = []
    if facts:
        parts.append(f"当日盘面事实：\n{facts}")
    if brief:
        parts.append(f"当日四段研判：\n{brief}")
    return {
        "model": body.get("model"),
        "messages": [
            {
                "role": "system",
                "content": POEM_ONLY_PROMPT.format(
                    friday=_friday_poem_rule(_payload_date(payload)),
                    recent=_recent_poem_rule(
                        _payload_date(payload), "", used=banned or [], used_texts=friday_texts or []
                    ),
                ),
            },
            {"role": "user", "content": "\n\n".join(parts)},
        ],
        "temperature": 0.5,
        "max_tokens": 300,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }


POEM_LIBRARY_PATH = Path(__file__).resolve().parent.parent / "data" / "poems_fallback.json"


def _load_poem_library() -> Dict[str, Any]:
    try:
        data = json.loads(POEM_LIBRARY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"poem: 备选库读取失败: {exc}", file=sys.stderr)
        return {}
    return data if isinstance(data, dict) else {}


def _market_mood(payload: Dict[str, Any]) -> str:
    """只按盘面宽度分三种气质：hot / cold / mixed。缺数时退 mixed。"""
    kpi = (payload or {}).get("kpi") or {}

    def num(key: str) -> Optional[float]:
        try:
            value = kpi.get(key)
            return float(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            return None

    adv, dec = num("adv"), num("dec")
    up_ratio = (
        adv / (adv + dec) * 100
        if adv is not None and dec is not None and adv + dec > 0
        else None
    )
    limit_up, limit_down = num("limit_up"), num("limit_down")
    phase = str(kpi.get("emotion_phase") or "")
    if "冰点" in phase or "退潮" in phase:
        return "cold"
    if "高潮" in phase:
        return "hot"
    if up_ratio is not None:
        if up_ratio >= 60:
            return "hot"
        if up_ratio <= 35:
            return "cold"
    if limit_up is not None and limit_down is not None:
        if limit_up >= 80 and limit_down <= 5:
            return "hot"
        if limit_down >= 20 and limit_up <= 40:
            return "cold"
    return "mixed"


def _fallback_poem(
    date: Any,
    payload: Dict[str, Any],
    banned: Any,
    banned_texts: Any,
) -> Optional[Dict[str, str]]:
    """模型连续失败后的确定性兜底：只从本地已核验库中挑，不编造、不冒署。"""
    data = _load_poem_library()
    if not data:
        return None
    friday = _is_friday(date)
    pool = data.get("friday" if friday else "ancient") or []
    if not isinstance(pool, list):
        return None
    banned_titles = {str(x).strip() for x in (banned or ())}
    banned_keys = {str(x) for x in (banned_texts or ()) if str(x)}
    usable = []
    for entry in pool:
        if not isinstance(entry, dict):
            continue
        poem = _clean_poem(entry.get("poem"))
        src = _clean_poem_from(entry.get("poem_from"))
        if not poem or src in banned_titles:
            continue
        if "死" in poem:
            # 2026-12-16 用户口径：开篇诗句不得出现带「死」的诗句（如《过零丁洋》）
            continue
        key = _poem_key(poem)
        if not key or key in banned_keys:
            continue
        usable.append(entry)
    if not usable:
        return None
    mood = _market_mood(payload)
    matched = [x for x in usable if mood in (x.get("moods") or [])]
    # 2026-12-24：只按心情筛会把候选压到 1 首，连续两晚都是《送友人》。
    # 心情匹配排前面，其余仍轮换，避免同一首反复出现。
    candidates = matched + [x for x in usable if x not in matched]
    try:
        day = datetime.strptime(str(date or "")[:10], "%Y-%m-%d").date()
        index = day.toordinal() % len(candidates)
    except (ValueError, TypeError):
        index = 0
    pick = candidates[index]
    return {
        "poem": _clean_poem(pick.get("poem")),
        "poem_from": _clean_poem_from(pick.get("poem_from")),
        "poem_year": _clean_poem_year(pick.get("poem_year")),
        "poem_by": _clean_poem_by(pick.get("poem_by")),
    }


def _poem_verdict(read: Dict[str, Any], banned: Any, banned_texts: Any) -> str:
    poem = _clean_poem((read or {}).get("poem"))
    if not poem:
        return "empty"
    if "死" in poem:
        # 2026-12-16 用户口径：开篇诗句不得出现带「死」的诗句，同题名禁用一样走换诗/兜底
        return "banned"
    src = _clean_poem_from((read or {}).get("poem_from"))
    if src in {str(x).strip() for x in (banned or ())}:
        return "banned"
    if _poem_key(poem) in {str(x) for x in (banned_texts or ()) if str(x)}:
        return "duplicate"
    return "ok"


_CJK_RE = re.compile(r"[一-鿿]")


def _has_cjk(text: Any) -> bool:
    return bool(_CJK_RE.search(str(text or "")))


def _foreign_news_items(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    res = payload.get("resonance") or {}
    for key in ("resonated", "strong_only"):
        for row in res.get(key) or []:
            if not isinstance(row, dict):
                continue
            for field in ("news", "news_related"):
                for it in row.get(field) or []:
                    if not isinstance(it, dict):
                        continue
                    title = str(it.get("title") or "").strip()
                    if title and not _has_cjk(title):
                        out.append(it)
    return out


def translate_foreign_news(payload: Dict[str, Any], conf: Dict[str, Any], timeout: float = 90.0) -> int:
    """2026-12-18 审计 P2-21：英文源标题译成中文标题并括注原文。

    读者页的「相关新闻」必须是中文；模型不可用或失败时保持原样，页面照旧
    跳过不含中文的标题（宁可少一条也不印英文原文）。
    """
    items = _foreign_news_items(payload)
    if not items:
        return 0
    key_env = conf.get("api_key_env") or "DASHSCOPE_API_KEY"
    api_key = os.environ.get(key_env, "").strip()
    if not api_key:
        print(f"no {key_env}; skip foreign news translation", file=sys.stderr)
        return 0
    url = str(conf.get("base_url") or "").rstrip("/") + "/chat/completions"
    titles = [str(it.get("title") or "").strip() for it in items]
    body = {
        "model": conf.get("model") or "qwen3.8-flash",
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是财经新闻翻译。把输入的英文新闻标题逐条译成中文标题："
                    "公司名、机构名、人名用中文常见译名并在首次出现时括注英文原名；"
                    "保留关键数字与幅度；每条用一句话说清谁做了什么，不超过 40 个汉字。"
                    '只输出 JSON：{"titles":[{"i":0,"zh":"..."}]}，i 对应输入序号，'
                    "不增删条目，不输出英文原句。"
                ),
            },
            {"role": "user", "content": json.dumps({"titles": titles}, ensure_ascii=False)},
        ],
        "temperature": 0.2,
        "max_tokens": 1500,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }

    def _post(payload_body: Dict[str, Any]) -> Dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload_body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))

    try:
        try:
            doc = _post(body)
        except urllib.error.HTTPError as exc:
            if exc.code != 400:
                raise
            body.pop("response_format", None)
            body.pop("enable_thinking", None)
            doc = _post(body)
        text = str(doc["choices"][0]["message"]["content"] or "")
    except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"foreign news translation failed: {exc}", file=sys.stderr)
        return 0
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    s, e = text.find("{"), text.rfind("}")
    if s < 0 or e <= s:
        return 0
    try:
        data = json.loads(text[s : e + 1])
    except ValueError:
        return 0
    done = 0
    for row in data.get("titles") or []:
        if not isinstance(row, dict):
            continue
        try:
            idx = int(row.get("i"))
        except (TypeError, ValueError):
            continue
        zh = str(row.get("zh") or "").strip()
        if not (0 <= idx < len(items)) or not _has_cjk(zh):
            continue
        orig = titles[idx]
        items[idx]["title"] = f"{zh}（原文 {orig}）"
        items[idx]["title_original"] = orig
        items[idx]["title_zh"] = zh
        done += 1
    return done


def llm_read(
    payload: Dict[str, Any],
    conf: Dict[str, Any],
    timeout: float = 420.0,
    page_base: str = "",
    out_input: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ask the model for the written read. A failure costs the page only that block."""
    key_env = conf.get("api_key_env") or "DASHSCOPE_API_KEY"
    api_key = os.environ.get(key_env, "").strip()
    if not api_key:
        print(f"no {key_env}; skipping the written read", file=sys.stderr)
        return {}
    url = str(conf.get("base_url") or "").rstrip("/") + "/chat/completions"
    # 取一次，禁令文本与后面的命中校验共用同一份名单；否则重试时会对不上。
    _attach_lhb_strength(payload)
    _sort_lhb_by_ratio(payload)
    recent_usage = _recent_poem_usage(_payload_date(payload), page_base)
    recent_titles = recent_usage["titles"]
    banned_texts = set(recent_usage["texts"])
    friday_texts = list(recent_usage["friday_texts"])
    # 发出去的就是这一份：留痕与请求共用同一个对象，不各算一遍。
    model_input = build_model_input(payload)
    if out_input is not None:
        out_input.update(model_input)
    body = {
        "model": conf.get("model") or "qwen3.8-flash",
        "messages": [
            {"role": "system", "content": SUMMARY_PROMPT.format(
                    rule=ROTATION_RULE,
                    friday=_friday_poem_rule(_payload_date(payload)),
                    recent=_recent_poem_rule(
                        _payload_date(payload), page_base, used=recent_titles, used_texts=friday_texts
                    ),
                )},
            {"role": "user", "content": json.dumps(model_input, ensure_ascii=False)},
        ],
        "temperature": 0.4,
        "max_tokens": 4200,
        # qwen3 默认开思考，一次能跑满五分钟；这份活要的是按模板填判断，
        # 不需要思维链，关掉后通常三十秒内返回。
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }
    def _post(payload_body: Dict[str, Any]) -> Dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload_body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))

    try:
        try:
            doc = _post(body)
        except urllib.error.HTTPError as exc:
            # Not every endpoint accepts response_format; the prompt already
            # demands bare JSON, so dropping the constraint costs only insurance.
            if exc.code != 400:
                raise
            print("response_format/enable_thinking rejected; retrying without them", file=sys.stderr)
            body.pop("response_format", None)
            body.pop("enable_thinking", None)
            doc = _post(body)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"written read failed: {exc}", file=sys.stderr)
        return {}
    try:
        choice = doc["choices"][0]
        text = choice["message"]["content"]
    except (KeyError, IndexError, TypeError):
        print("written read: unexpected response shape", file=sys.stderr)
        return {}
    # dissent 改成逐条核对后输出变长，截断会静默退化成 fallback 解析：JSON 少了
    # 一截，_parse_read 找不到闭合括号就把整段当段落，页面看起来只是"模型没写
    # 结构"。finish_reason 是唯一能当场分清这两种情况的信号。
    finish = str(choice.get("finish_reason") or "")
    if finish and finish != "stop":
        print(
            f"written read: finish_reason={finish} — 输出可能被截断，"
            "检查 max_tokens 与 focus/dissent 的字数上限",
            file=sys.stderr,
        )
    today_turnover_yi = (
        ((payload.get("extra") or {}).get("breadth") or {})
        .get("today", {})
        .get("turnover_yi")
    )
    read = _parse_read(
        str(text or ""), today_turnover_yi, _prior_watch_input(payload, _payload_date(payload))
    )
    banned = {f"《{t}》" for t in recent_titles}
    blank_reason = "empty"
    used_fallback = False
    trace: List[Dict[str, Any]] = []

    def _note(
        attempt: str, doc_read: Dict[str, Any], verdict: str, source: str = "model"
    ) -> None:
        trace.append(
            {
                "attempt": attempt,
                "verdict": verdict,
                "source": source,
                "poem": _clean_poem(doc_read.get("poem")),
                "poem_from": _clean_poem_from(doc_read.get("poem_from")),
                "poem_by": _clean_poem_by(doc_read.get("poem_by")),
            }
        )

    first_verdict = _poem_verdict(read, banned, banned_texts)
    _note("first", read, first_verdict)
    if first_verdict in ("banned", "duplicate"):
        got = _clean_poem_from(read.get("poem_from"))
        reason = "题名" if first_verdict == "banned" else "正文"
        print(f"poem: 复用了最近用过的 {got}（{reason}重复），重试一次", file=sys.stderr)
        retry_body = json.loads(json.dumps(body, ensure_ascii=False))
        retry_body["messages"][0]["content"] += (
            f"\n\n- **上一次输出用了 {got}，这首在最近 30 天的禁用清单里。**"
            "必须换一首没出现过的，宁可换同气质的另一首。"
        )
        try:
            doc2 = _post(retry_body)
            text2 = doc2["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001 - 重试失败就保留首次结果
            print(f"poem: 重试失败: {exc}", file=sys.stderr)
        else:
            read2 = _parse_read(
                str(text2 or ""), today_turnover_yi, _prior_watch_input(payload, _payload_date(payload))
            )
            verdict2 = _poem_verdict(read2, banned, banned_texts)
            _note("banned-retry", read2, verdict2)
            if verdict2 == "ok":
                read = read2
                print(f"poem: 重试改用 {_clean_poem_from(read2.get('poem_from'))}", file=sys.stderr)
            else:
                read = dict(read)
                read["poem"] = ""
                read["poem_from"] = ""
                read["poem_year"] = ""
                read["poem_by"] = ""
                got2 = _clean_poem_from(read2.get("poem_from"))
                if got2 and verdict2 == "banned":
                    banned.add(got2)
                key2 = _poem_key(read2.get("poem"))
                if key2:
                    banned_texts.add(key2)
                    if _is_friday(_payload_date(payload)) and key2 not in {
                        _poem_key(x) for x in friday_texts
                    }:
                        friday_texts.append(_clean_poem(read2.get("poem")))
                blank_reason = (
                    "banned" if verdict2 == "banned" else ("duplicate" if verdict2 == "duplicate" else "empty")
                )
                print(
                    f"poem: 重试仍是 {got2 or '(empty)'}，改用只问诗的短请求换一首",
                    file=sys.stderr,
                )

    if _poem_verdict(read, banned, banned_texts) != "ok":
        if _clean_poem(read.get("poem")):
            read = dict(read)
            read["poem"] = ""
            read["poem_from"] = ""
            read["poem_year"] = ""
            read["poem_by"] = ""
        if blank_reason == "banned":
            print("poem: 撞库后换诗，改用只问诗的短请求", file=sys.stderr)
        elif blank_reason == "duplicate":
            print("poem: 正文重复后换诗，改用只问诗的短请求", file=sys.stderr)
        else:
            print("poem: 模型未返回 poem 字段，改用独立短请求补一首", file=sys.stderr)
        for attempt in range(1, 4):
            poem_body = _poem_only_body(
                body, read, payload, sorted(banned), sorted(banned_texts), friday_texts
            )
            if poem_body is None:
                print("poem: 盘面事实与研判都缺，跳过短请求", file=sys.stderr)
                break
            try:
                doc3 = _post(poem_body)
                read3 = _parse_read(str(doc3["choices"][0]["message"]["content"] or ""), today_turnover_yi)
            except Exception as exc:  # noqa: BLE001 - 失败就继续下一次，最多三次
                print(f"poem: 第 {attempt} 次补诗请求失败: {exc}", file=sys.stderr)
                continue
            verdict3 = _poem_verdict(read3, banned, banned_texts)
            attempt_name = (
                f"swap-retry-{attempt}"
                if blank_reason in ("banned", "duplicate")
                else f"empty-retry-{attempt}"
            )
            _note(attempt_name, read3, verdict3)
            if verdict3 == "ok":
                read = _merge_poem(read, read3)
                print(
                    f"poem: 第 {attempt} 次换诗取到 {_clean_poem_from(read3.get('poem_from'))}",
                    file=sys.stderr,
                )
                break
            got3 = _clean_poem(read3.get("poem"))
            src3 = _clean_poem_from(read3.get("poem_from"))
            if verdict3 == "banned":
                banned.add(src3)
            elif verdict3 == "duplicate":
                key3 = _poem_key(got3)
                if key3:
                    banned_texts.add(key3)
                    if _is_friday(_payload_date(payload)) and key3 not in {
                        _poem_key(x) for x in friday_texts
                    }:
                        friday_texts.append(got3)
            print(
                f"poem: 第 {attempt} 次换诗仍不可用（{verdict3}，{src3 or '(empty)'}）",
                file=sys.stderr,
            )
        if not _clean_poem(read.get("poem")):
            fallback = _fallback_poem(_payload_date(payload), payload, banned, banned_texts)
            if fallback:
                read = _merge_poem(read, fallback)
                used_fallback = True
                _note("fallback", read, "used", source="fallback")
                print(
                    f"poem: 模型三次换诗仍失败，启用本地备选库 {fallback['poem_from']}",
                    file=sys.stderr,
                )
        if not _clean_poem(read.get("poem")):
            reason = "模型三次换诗与本地备选库都不可用"
            print(
                f"::warning title=post-market poem::{reason}，本期页面无开篇引子",
                file=sys.stdout,
                flush=True,
            )
    _note(
        "final",
        read,
        "printed" if _clean_poem(read.get("poem")) else "blank",
        source="fallback" if used_fallback else "model",
    )
    _write_poem_log(_payload_date(payload), trace, banned)
    _prune_focus_lhb(read, payload)
    # 2026-12-30：三块引用落位（模型句优先、模板兜底），在留痕与渲染之前完成。
    read, _block_ref_trace = _apply_block_refs(read, model_input)
    # 周五要求自创，模型仍引了现成诗句时只留痕，不改写：把别人的句子署成自己的
    # 名字比少一首诗糟得多，宁可让日志暴露这件事。
    if _is_friday(_payload_date(payload)):
        got = _clean_poem_from(read.get("poem_from"))
        if got != "《无题》":
            print(
                f"poem: Friday needs a self-composed piece, got {got or '(empty)'}",
                file=sys.stderr,
            )
    return read


def _post_card(
    url: str, title: str, desp: str, timeout: float, short: str = ""
) -> "tuple[bool, str]":
    """One POST attempt. Returns (delivered, detail) instead of raising."""
    # Server酱 parses the body as a form. Posting JSON leaves ``title`` unset and
    # the API answers 400 "title 不能为空" — the field is simply not there as far
    # as its parser is concerned.
    fields = {"title": title, "desp": desp}
    # ``short`` is the line the WeChat card prints before the body is opened.
    # Left out, the card falls back to the first line of ``desp`` — which is now
    # Markdown, so the recipient would read ``## 冰点极致分化`` with the hashes.
    if short:
        fields["short"] = short
    body = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:  # noqa: BLE001 - the body is a bonus, not a requirement
            pass
        return False, f"HTTP {exc.code} {detail}".strip()
    except (urllib.error.URLError, OSError) as exc:
        return False, str(exc)
    print(f"webhook response: {raw[:300]}")
    try:
        doc = json.loads(raw)
    except ValueError:
        # An error page is not a delivery receipt. Treating it as success is how a
        # broken endpoint keeps printing "push: ok" while nothing ever lands.
        return False, f"non-JSON response: {raw[:120]}"
    code = doc.get("code", doc.get("errno", 0))
    if code in (0, "0", None):
        return True, ""
    return False, f"code={code} {raw[:200]}"


def _quota_exhausted(detail: str) -> bool:
    """Server酱 的每日额度拒绝：code 40001，文案「超过当天的发送次数限制」。

    识别它只为一件事：把「今天推得太多」和「接口真的坏了」分开。前者重跑只会
    继续被拒、次日 0 点自愈；后者重跑可能就好。两种都让 run 变红——把额度问题
    伪装成绿才是更坏的结果（2026-11-30 晚报跑了三遍，第 2 个 endpoint 的文字版
    和长图都没送到，日志里只留一行 HTTP 400）。
    """
    return "40001" in detail


def _load_webhook_banners() -> List[str]:
    """Read data/webhook_banners.json: one greeting per endpoint, by position.

    The same file the morning digest reads, so a recipient sees the same line in
    both cards. A missing or malformed file simply means no banners.
    """
    candidates = [Path("data/webhook_banners.json")]
    here = globals().get("__file__")
    if here:
        candidates.append(Path(here).resolve().parent.parent / "data" / "webhook_banners.json")
    for path in candidates:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows = doc.get("banners") if isinstance(doc, dict) else None
        if isinstance(rows, list):
            return [str(row or "").strip() for row in rows]
        return []
    return []


def push_webhook(
    urls: str, title: str, desp: str, timeout: float = 30.0, short: str = ""
) -> bool:
    """POST one card to every endpoint listed in HORIZON_WEBHOOK_URL.

    The morning digest reads the same variable as a list — comma or newline
    separated, one entry per recipient — and pairs each entry with a greeting
    from data/webhook_banners.json, by position. The evening card mirrors that,
    so both cards reach the same people in the same shape. Posting the raw value
    as a single URL would build a malformed address the moment a second
    subscriber is appended.

    No retry: a rejected request still counts against the free daily quota, so a
    second attempt on a bad payload only burns another message.
    """
    targets = [u.strip() for u in re.split(r"[,\n]+", urls or "") if u.strip()]
    if not targets:
        print("webhook failed: no endpoint", file=sys.stderr)
        return False
    banners = _load_webhook_banners()
    # The pairing is positional, so a short banner list silently means "no
    # greeting" for the tail recipients. Print the non-empty count so an empty
    # slot for the first recipient is not mistaken for a delivered greeting.
    non_empty = sum(1 for banner in banners if banner)
    print(f"push: {len(targets)} endpoints, {non_empty} banners")
    delivered = 0
    for index, url in enumerate(targets):
        banner = banners[index] if index < len(banners) else ""
        # Bold, so the greeting reads as a dedication above the card rather
        # than as the first sentence of the brief. Skipped when the entry
        # already carries its own emphasis.
        if banner and "*" not in banner:
            banner = f"**{banner}**"
        body = f"{banner}\n\n{desp}" if banner else desp
        # Position and presence only: the URL carries the send key, the banner
        # carries a name, and neither belongs in a public Actions log.
        print(f"push[{index + 1}/{len(targets)}]: banner={'yes' if banner else 'no'}")
        ok, detail = _post_card(url, title, body, timeout, short)
        # The URL carries the send key, so only the position is logged.
        print(f"push[{index + 1}/{len(targets)}]: {'ok' if ok else 'failed'}")
        if ok:
            delivered += 1
        else:
            print(f"webhook failed: {detail}", file=sys.stderr)
            if _quota_exhausted(detail):
                print(
                    f"push[{index + 1}/{len(targets)}]: 该推送地址当日额度已用尽"
                    f"（免费版 5 条/天，订阅版 1000 条/天）——这一条没送达；"
                    f"重跑无效，需等次日 0 点或升级该地址所属账号",
                    file=sys.stderr,
                )
    return delivered == len(targets)


def _load_ai_conf(path: Path) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc.get("ai") or {}


def collect(
    no_browser: bool = False,
    fetch_concepts: bool = True,
    save_concepts: bool = False,
    date: str = "",
) -> Dict[str, Any]:
    """Fetch the public sources and parse them into one payload.

    Each source is allowed to fail on its own: a page that will not load costs
    its section, not the whole brief. The browser half is the only one that
    needs a dependency, so it is also the only one that can be switched off.
    """
    payload: Dict[str, Any] = {
        "matrix": {},
        "kpi": {},
        "filter": {},
        "extra": {},
        "lianban": {},
        "lhb": {},
        "regulatory": {},
        "concepts": {},
        "macro": {},
        "errors": [],
    }
    try:
        payload["matrix"] = build_matrix(fetch(MAINLINE_URL))
    except Exception as exc:  # noqa: BLE001 - reported, then the page degrades
        payload["errors"].append(f"mainline: {exc}")
    try:
        payload["kpi"] = parse_kpi(json.loads(fetch(OPENDATA_URL)))
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"opendata: {exc}")
    try:
        payload["filter"] = parse_filter(fetch(FILTER_URL, referer=MAINLINE_URL))
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"filter: {exc}")
    try:
        payload["lhb"] = parse_lhb(fetch(LHB_URL, referer=MAINLINE_URL))
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"lhb: {exc}")
    try:
        payload["regulatory"] = parse_alerts(fetch(ZAOPAN_URL, referer=MAINLINE_URL))
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"regulatory: {exc}")
    if not no_browser:
        try:
            payload["extra"] = collect_extra(date=date)
        except Exception as exc:  # noqa: BLE001
            payload["errors"].append(f"browser: {exc}")
    # 外部因子（10Y／美元／离岸人民币／金铜油／费半）：晚报不印这一块，
    # 只作次日推演的参考输入。取不到就留空，模型输入里 external_macro 为空
    # 对象，prompt 已写明「空表示这期没取到，正文不要提」。
    try:
        payload["macro"] = macro.fetch_macro()
    except Exception as exc:  # noqa: BLE001 - 少这一组不挡晚报
        payload["errors"].append(f"macro: {exc}")
    # 个股题材归属：先查本地索引，索引里没有的票现抓（限速 ~2.3s/只），
    # 抓不到的留空，不借邻座的题材。
    try:
        payload["concepts"] = attach_concepts(
            payload, fetch_missing=fetch_concepts, save=save_concepts
        )
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"concepts: {exc}")
    return payload


# Section heads carry one icon each: the emoji are fixed-colour glyphs, so they
# read the same on a light and a dark background, which is exactly what a CSS
# colour cannot promise here. Body text stays plain — decoration everywhere is
# what makes a long card hard to scan.
_SECTION_ICONS = {
    "盘面总结": "📊",
    "重点信号": "🔍",
    "盘面变动归因": "🔄",
    "趋势展望": "🔭",
}
_FOCUS_ICONS = {"主线": "🎯", "活跃": "🔥", "潜伏": "🌱"}
# 对外叫法（2026-12-08）：内部 key 仍是「潜伏」，已落盘的
# data/focus_themes/*.json 与 prompt 的 JSON schema 都按这个 key 读，
# 改 key 会让旧产物全部读不到。只改标题这一层。
_FOCUS_LABELS = {"主线": "主线", "活跃": "活跃", "潜伏": "蓄势", "外溢": "概念外溢（不作推荐依据）"}


_NUMBERED_MARK_RE = re.compile(r"(?:(?<=[。；;])|^)\s*([1-9])\s*[.、．]\s*")


def _split_numbered(text: str) -> List[str]:
    """Break a run-on "1. … 2. … 3. …" paragraph into separate items.

    The model writes the key-signals section as one paragraph with inline
    numbering, which arrives as a single wall of text. Splitting on the marks
    only when there are at least two keeps ordinary prose — and sentences that
    merely mention a figure — untouched.
    """
    marks = list(_NUMBERED_MARK_RE.finditer(text))
    if len(marks) < 2:
        return [text]
    items: List[str] = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        seg = text[mark.end():end].strip()
        if seg:
            items.append(f"{mark.group(1)}. {seg}")
    return items if len(items) >= 2 else [text]


def _head(level: int, icon: str, text: str) -> str:
    """One heading line: level, optional icon, then the label."""
    marks = "#" * level
    return f"{marks} {icon} {text}" if icon else f"{marks} {text}"


def _clean_poem(raw: Any) -> str:
    """模型偶尔自带题名、引号或作者署名，统一剥掉，只留诗句本身。"""
    text = str(raw or "").strip()
    # 《登高》无边落木萧萧下 —— 先把整段题名去掉，否则 strip 只吃掉左书名号，
    # 会留下「登高》」这种半个符号。
    text = re.sub(r"^《[^》]{1,20}》\s*", "", text)
    text = text.strip().strip("「」“”\"'《》")
    text = re.sub(r"[（(][^）)]{0,20}[）)]\s*$", "", text).strip()
    # 整首绝句是四句连写（28 字加三个标点），模型可能带换行或空格：换行留着会
    # 把推送里的 ## 标题截断，所以压成一行；40 字装不下带标点的七绝，放到 48。
    return re.sub(r"\s+", "", text)[:48]


def _clean_poem_from(raw: Any) -> str:
    """出处只留《诗名》：作者与年份各有自己的字段，这里不许混进来。"""
    text = str(raw or "").strip().strip("「」“”\"'")
    text = re.sub(r"^[-—–~·\s]+", "", text)
    # 老回复把「《登高》· 杜甫」写在同一项里，作者交给 poem_by，这里只取题名。
    text = text.split("·")[0].split("，")[0].strip()
    hit = re.search(r"《([^》]{1,20})》?", text)
    if hit:
        return f"《{hit.group(1)}》"
    text = text.strip("《》").strip()
    return f"《{text}》" if text else ""


def _clean_poem_year(raw: Any) -> str:
    """创作年份：只要四位数字，补一个「年」；拿不准就是空，不猜。"""
    hit = re.search(r"(\d{3,4})", str(raw or ""))
    return f"{hit.group(1)}年" if hit else ""


def _clean_poem_by(raw: Any) -> str:
    """诗人（朝代）：半角括号统一成全角，和页面同一副样子。"""
    text = str(raw or "").strip().strip("「」“”\"'")
    text = re.sub(r"^[-—–~\s]+", "", text)
    text = text.replace("(", "（").replace(")", "）")
    return text[:20]


def _merge_poem(read: Dict[str, Any], poem_read: Dict[str, Any]) -> Dict[str, Any]:
    """把「只问诗」短请求的结果并进主 read：只取诗的四项，其余字段原样保留。

    ``poem_read`` 来自只问诗的 prompt，sections / focus / watchlist 全为空。
    2026-12-11 之前这里写的是 ``read = read3``，等于把正文四段、明日关注、
    对照与回检一起清掉——只在「首次没给诗」时触发，所以一直没被看见。
    """
    merged = dict(read or {})
    for key in ("poem", "poem_from", "poem_year", "poem_by"):
        merged[key] = str((poem_read or {}).get(key) or "")
    return merged


def _focus_markdown(
    read: Dict[str, Any], payload: Optional[Dict[str, Any]] = None
) -> List[str]:
    """明日关注的 Markdown 行，不含大标题。

    位置由调用方决定：data_markdown 把它挂在「与第三方复盘结论对比」之后，
    读者看完今日与别人的判断，再读明天要盯的题材。每类只留标题、题材、个股，
    不解释票池怎么来的。

    主线只留主攻；补涨是同一条线里还没走的位置，统一由紧随其后的
    「主线低位补涨」独立块承接，避免同一只票在明日关注里出现两次。
    蓄势（原「潜伏」）不分档，它本来就不是次日热点候选。
    """
    focus = read.get("focus") or {}
    if not any(focus.get(b) for b in ("主线", "活跃", "潜伏")):
        return []
    payload = payload or {}
    meta = _theme_meta(payload)
    loose_meta = {_loose(k): v for k, v in meta.items()}
    pos = _filter_pos(payload)
    board_map = _lhb_map(payload)

    # 连板高度：涨停池里有 boards（1=首板，4=4连板）。
    # 审计指出推荐池缺这一项，读者看不出接力风险。零额外请求，
    # 用的是 _save_zt_pool 刚写下的同日文件。
    zt_boards: Dict[str, int] = {}
    try:
        _fp = Path("data/zt_pool") / (str(payload.get("date") or "") + ".json")
        if _fp.exists():
            with _fp.open(encoding="utf-8") as _fh:
                for _r in (json.load(_fh) or {}).get("rows") or []:
                    _n = str(_r.get("name") or "").replace(" ", "")
                    if _n:
                        zt_boards[_n] = int(_r.get("boards") or 0)
    except Exception:  # noqa: BLE001 - 缺涨停池不影响推荐块
        zt_boards = {}

    out: List[str] = []
    for bucket in ("主线", "活跃", "潜伏", "外溢"):
        rows = focus.get(bucket) or []
        if not rows:
            continue
        bucket_out: List[str] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            theme = str(row.get("theme") or "").strip()
            signal = str(row.get("signal") or "").strip()
            info = meta.get(theme) or loose_meta.get(_loose(theme)) or {}
            # 潜伏的题材是票自己的板块，不是当日涨停线，不挂涨停家数。
            chip = (
                f"{info['count']} 家涨停"
                if bucket not in ("潜伏", "外溢") and info.get("count")
                else ""
            )
            entries: List[Tuple[str, str]] = []
            for stock in row.get("stocks") or []:
                if not isinstance(stock, dict):
                    continue
                name = str(stock.get("name") or "").strip()
                if not name:
                    continue
                role = str(stock.get("role") or "").strip()
                # 明日关注·主线只留主攻；补涨统一由下方「主线低位补涨」承接。
                if bucket == "主线" and role == "补涨":
                    continue
                key = name.replace(" ", "")
                hit = pos.get(key) or {}
                bits = []
                tag = str(stock.get("tag") or "").strip()
                if tag:
                    bits.append(tag)
                if stock.get("overflow_from"):
                    bits.append(f"外溢自{stock['overflow_from']}（不作推荐理由）")
                elif stock.get("theme_flag"):
                    bits.append(stock["theme_flag"])
                if hit.get("gain60"):
                    bits.append(f"60日 {hit['gain60']}")
                if hit.get("from_high"):
                    bits.append(high_position(hit["from_high"]))
                _b = zt_boards.get(key)
                if _b:
                    bits.append(f"{_b}连板" if _b > 1 else "首板")
                # ST 是名字里就能读出来的风险，不需要额外数据源。
                if "ST" in name.upper():
                    bits.append("ST")
                board = board_map.get(key) or {}
                if bucket == "活跃" and board.get("net"):
                    bits.append(f"龙虎榜 {board['net']}")
                line = f"- **{name}**" + (f" · {' · '.join(bits)}" if bits else "")
                entries.append((role, line))
            if not entries:
                continue
            if theme:
                # 题材名本身常带括号（光刻机（胶）），再套一层括号会挤成一团，
                # 用间隔号把家数分出去。
                badge = str(row.get("badge") or "").strip()
                extra = " · ".join(x for x in [chip, badge] if x)
                bucket_out.append(f"**{theme}**" + (f" · {extra}" if extra else ""))
            if signal:
                bucket_out.append(f"> {signal}")
            # 主线只留主攻；补涨已由下方独立块承接，这里不再重复分档。
            bucket_out.append("\n".join(ln for _, ln in entries))
        if bucket_out:
            out.append(_head(3, _FOCUS_ICONS.get(bucket, ""), _FOCUS_LABELS.get(bucket, bucket)))
            out.extend(bucket_out)
        # 补涨另起一块，放在主线之后、活跃之前
        if bucket == "主线":
            pb = _pullback_summary_md(rows, pos)
            if pb:
                out.extend(pb)
    return out


def _pullback_summary_md(rows, pos):
    """主线低位补涨的独立汇总段（Markdown）。

    与页面版同一口径：只收 role=补涨 的票，数据复用 pos 里的
    gain60 / from_high，不另算。明日关注·主线不再重复呈现补涨，
    统一由这一段承接。
    """
    blocks = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        theme = str(row.get("theme") or "").strip()
        lines = []
        for st in row.get("stocks") or []:
            if not isinstance(st, dict):
                continue
            if str(st.get("role") or "主攻").strip() != "补涨":
                continue
            name = str(st.get("name") or "").strip()
            if not name:
                continue
            hit = pos.get(name.replace(" ", "")) or {}
            bits = []
            if hit.get("gain60"):
                bits.append("60日 " + str(hit["gain60"]))
            if hit.get("from_high"):
                bits.append(high_position(hit["from_high"]))
            lines.append("- **" + name + "**" + (" · " + " · ".join(bits) if bits else ""))
        if not lines:
            continue
        blocks.append("**" + theme + "**" if theme else "**主线内未归题材**")
        blocks.append("\n".join(lines))
    if not blocks:
        return []
    head = [
        _head(3, "", "主线低位补涨"),
        "> 由模型从题材池完整成员里筛选：当日未涨停、"
        "60 日涨幅不超 30%。不是第三方榜单。",
    ]
    return head + blocks


def _ledger_lines() -> List[str]:
    """近 20 个交易日的命中率，挂在明日关注之后。

    没有回填过就整行不印：0/0 会让读者读成「这三类从没中过」。这一行是给读者
    的，也是给自己看的——口径改完之后，命中率是唯一能判它有没有变好的数。
    """
    try:
        agg = focus_ledger.stats(20)
    except Exception:  # noqa: BLE001 - 台账读不动不该影响出报
        return []
    parts = [
        f"{bucket} {agg[bucket]['hit']}/{agg[bucket]['total']}"
        for bucket in ("主线", "活跃", "潜伏")
        if (agg.get(bucket) or {}).get("total")
    ]
    if not parts:
        return []
    return [f"> 近 20 个交易日命中：{' · '.join(parts)}（题材次日涨停或进主线算命中）"]


def _poem_lines(poem: str) -> List[str]:
    """按句切开，每两句合成一行。

    整首绝句四句：手机上四行诗会把开篇撑到半屏，两句一行正好两行。两句的
    旧格式切出来仍是一行，不因这次改动变形。
    """
    parts = [x for x in re.findall(r"[^，。！？；]+[，。！？；]?", poem) if x.strip()]
    if len(parts) <= 1:
        return [poem] if poem else []
    return ["".join(parts[i : i + 2]) for i in range(0, len(parts), 2)]


def _poem_markdown(read: Dict[str, Any]) -> str:
    """诗句块：诗句写成引用块里的二级标题，出处三行跟在下面。

    微信只渲染 Markdown，字号只能靠标题级别、颜色只能靠容器：把 ``##`` 放进
    引用块，字号就和 headline 同级，底色仍是引用块的灰蓝——「一样大、不一样
    颜色」在这里只有这样能同时成立。出处用正文大小、同一个引用块，读者一眼
    看出是标注而不是第二句诗。
    """
    poem = _clean_poem(read.get("poem"))
    if not poem:
        return ""
    # 四句分两行。微信的标题只占一行，四句挤在一个 ## 里会在句中折断；两行都
    # 写成 ## 才能让字号一致。两句的旧格式仍是一行。
    rows = _poem_lines(poem)
    if len(rows) > 1:
        lines = [f"> ## 「{rows[0]}"]
        lines += [f"> ## {x}" for x in rows[1:-1]]
        lines.append(f"> ## {rows[-1]}」")
    else:
        lines = [f"> ## 「{poem}」"]
    ann: List[str] = []
    src = _clean_poem_from(read.get("poem_from"))
    if src:
        ann.append(f"——{src}")
    year = _clean_poem_year(read.get("poem_year"))
    if year:
        ann.append(year)
    by = _clean_poem_by(read.get("poem_by"))
    if by:
        ann.append(by)
    for item in ann:
        lines.append(">")
        lines.append(f"> {item}")
    return "\n".join(lines)


_RISK_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _risk_text(payload: Dict[str, Any], read: Optional[Dict[str, Any]]) -> str:
    """明日风险：模型写的那一段，先过数字校验再交给渲染。

    读者拿这一节防明天，所以宁可整节不印，也不能印一个输入里没有的数字。
    校验用子串比对：正文里出现的每个数字，都得能在当日输入 JSON 里找到；
    找不到就整节丢掉，只在日志里点名是哪几个数——校验失败不该悄悄放过。
    """
    text = str((read or {}).get("risk") or "").strip()
    if not text:
        return ""
    if len(text) > 220:
        cut = text.rfind("。", 0, 220)
        text = text[: cut + 1] if cut > 0 else text[:220].rstrip() + "。"
    nums = _RISK_NUM_RE.findall(text)
    if nums:
        haystack = json.dumps(payload, ensure_ascii=False, default=str)
        missing = sorted({n for n in nums if n not in haystack})
        if missing:
            print(
                "::warning::明日风险：正文数字不在当日输入里（"
                + "、".join(missing)
                + "），整节不印",
                file=sys.stderr,
            )
            return ""
    return text


def _read_sections_markdown(read: Dict[str, Any]) -> List[str]:
    """四段研判：每段一条分隔线加三级标题，排在数字板块之后。"""
    out: List[str] = []
    for sec in read.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        head = str(sec.get("h") or "").strip()
        body = str(sec.get("p") or "").strip()
        if not head and not body:
            continue
        parts = ["---"]
        if head:
            parts.append(_head(3, _SECTION_ICONS.get(head, ""), head))
        if body:
            items = _split_numbered(body)
            # One blank-line-joined block per section: keeping the numbered
            # items on adjacent lines lets Markdown render them as one list.
            parts.append("\n".join(items) if len(items) > 1 else body)
        out.append("\n\n".join(parts))
    return out


def _dissent_markdown(read: Dict[str, Any], payload: Optional[Dict[str, Any]]) -> List[str]:
    """与第三方复盘结论对比：紧接在「第三方复盘」之后，两段连着读才成对照。"""
    dis = _dissent_view(read.get("dissent"))
    # 代码侧兜底：lianban 的复盘没过当日校验时 ai_review 已被清空，模型手里
    # 根本没有第三方内容，它写出来的「分歧」就是对着空气反驳。这一节由数据
    # 决定去留，不指望 prompt 让模型自己闭嘴。
    if not str((payload or {}).get("lianban", {}).get("ai_review") or "").strip():
        dis = {"checks": [], "summary": ""}
    # 结语不上推文：逐条核对已经说清同异，一句总结只是重复，还常写成无法
    # 核对的判断。summary 只用于日志里的长度诊断。
    if not dis["checks"]:
        return []
    parts = ["---", _head(3, "⚖️", "与第三方复盘结论对比")]
    for c in dis["checks"]:
        bits = [f"**{c['verdict']}**"] if c.get("verdict") else []
        if c.get("claim"):
            bits.append(c["claim"])
        line = " · ".join(bits)
        if c.get("basis"):
            line += f" — {c['basis']}"
        parts.append(f"- {line}")
    return ["\n\n".join(parts)]


def _card_short(read: Dict[str, Any], note: str = "", limit: int = 48) -> str:
    """The one line WeChat shows on the card, before the body is opened.

    Server酱 renders ``desp`` as Markdown but prints ``short`` as plain text on
    the notification card. Without it the card shows the raw ``##`` and ``**``
    of the first line; with it the recipient sees a sentence.
    """
    head = str((read or {}).get("headline") or "").strip()
    stats = note.strip().strip("（）()").strip()
    line = f"{head}｜{stats}" if head and stats else (head or stats)
    line = " ".join(line.split())
    if len(line) > limit:
        # Drop a dangling separator before the ellipsis: a card ending in "｜…"
        # reads as a rendering bug rather than as a shortened sentence.
        line = line[:limit].rstrip("｜|·、，, ") + "…"
    return line


from typing import Any, Dict, List


def _join(items: List[str], sep: str = " · ") -> str:
    return sep.join(x for x in items if x)


def _rows(items: List[str], per_line: int = 4) -> List[str]:
    """长列表按 per_line 折行：一行塞十项在手机上会横向溢出。"""
    return [_join(items[i:i + per_line]) for i in range(0, len(items), per_line)]


def _panel_list(payload: Dict[str, Any]) -> List[Dict[str, str]]:
    return ((payload.get("extra") or {}).get("panel") or [])


def _index_lines(payload: Dict[str, Any]) -> List[str]:
    """六个分类指数当日涨跌，放在盘面最前一行。

    模型正文里写「科创50 与创业板涨幅远超主板，呈现显著分化」——这是全篇最
    核心的一句判断，却一直是读者唯一无法核对的一句：indices 只进了模型输入，
    没进过页面（2026-11-29 补）。一行就够，指数之间用竖线隔开。
    """
    rows = (payload.get("extra") or {}).get("indices") or []
    cells = [
        f"{r['name']} {r['pct']}"
        for r in rows
        if isinstance(r, dict) and r.get("name") and r.get("pct")
    ]
    if not cells:
        return []
    return [_join(cells, " ｜ ")]


_MONEY_SCALE = {"万亿": 1e12, "亿": 1e8, "万": 1e4}


def _money_parts(text: str) -> "tuple[float, str]":
    """从「1.82万亿」「-813亿」里取出数值与量级单位。"""
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(text or ""))
    if not m:
        return 0.0, ""
    tail = str(text)[m.end():]
    for unit in ("万亿", "亿", "万"):
        if tail.startswith(unit):
            return float(m.group(0)), unit
    return float(m.group(0)), ""


def _prev_money_value(value: str, delta: str) -> str:
    """今日值 − 变化量 = 昨日值，万亿与亿先换算再相减。

    面板写的是「两市成交 1.82万亿 / 较前日 -813亿」，两个数单位不同，直接用
    ``_prev_value`` 相减会得出 814.82万亿。小数位跟着今日值走，不多印一位。
    """
    vnum, vunit = _money_parts(value)
    dnum, dunit = _money_parts(delta)
    if not vunit or not vnum:
        return ""
    vscale, dscale = _MONEY_SCALE.get(vunit), _MONEY_SCALE.get(dunit)
    if vscale is None or dscale is None:
        return ""
    prev = (vnum * vscale - dnum * dscale) / vscale
    raw = re.search(r"[-+]?\d+(?:\.\d+)?", str(value or ""))
    decimals = len(raw.group(0).split(".")[1]) if raw and "." in raw.group(0) else 0
    return f"{prev:.{decimals}f}{vunit}"


def _kpi_lines(payload: Dict[str, Any]) -> List[str]:
    kpi = payload.get("kpi") or {}
    panel = _panel_map(payload)

    def val(label: str) -> str:
        return str((panel.get(label) or {}).get("value") or "").strip()

    def sub(label: str) -> str:
        return str((panel.get(label) or {}).get("sub") or "").strip()

    out: List[str] = []
    out.append(_join([
        f"涨停 **{kpi['limit_up']}**" if kpi.get("limit_up") is not None else "",
        f"跌停 **{kpi['limit_down']}**" if kpi.get("limit_down") is not None else "",
        f"封板率 **{kpi['seal_rate_pct']}%**" if kpi.get("seal_rate_pct") is not None else "",
        f"炸板 {kpi['zhaban']}" if kpi.get("zhaban") is not None else "",
        f"连板 {kpi['lianban']}" if kpi.get("lianban") is not None else "",
        f"最高 {kpi['max_board']} 板" if kpi.get("max_board") is not None else "",
    ]))
    # 成交额与融资余额要带前值：只写「1.82 万亿」读者分不出放量还是缩量。
    # 面板这两行的 sub 是「较前日 -813亿」，与涨停那几行的「较前值 +20」不是
    # 同一套写法，所以单独算一次昨日值，单位不同时先换算。
    turnover = val("两市成交")
    turnover_prev = _prev_money_value(turnover, sub("两市成交"))
    if kpi.get("adv") is not None and kpi.get("dec") is not None:
        out.append(_join([
            f"上涨 {kpi['adv']} / 下跌 {kpi['dec']}",
            (f"两市成交 {turnover}" + (f"（昨 {turnover_prev}）" if turnover_prev else ""))
            if turnover
            else "",
        ]))
    margin = next(
        (r for r in _panel_list(payload) if str(r.get("label") or "").startswith("融资余额")),
        {},
    )
    if margin.get("value"):
        mlabel = str(margin.get("label") or "")
        masof = mlabel[len("融资余额"):].strip()
        mprev = _prev_money_value(str(margin.get("value")), str(margin.get("sub") or ""))
        out.append(_join([
            f"融资余额{'（' + masof + '）' if masof else ''} {margin['value']}"
            + (f"（昨 {mprev}）" if mprev else ""),
            str(margin.get("sub") or "").replace("较前日", "较昨日"),
        ]))
    phase = str(kpi.get("emotion_phase") or "").strip() or val("情绪周期")
    hl = val("新高/新低63日")
    out.append(_join([
        f"情绪 **{phase}**" if phase else "",
        sub("情绪周期"),
        f"新高/新低 {hl}" if hl else "",
    ]))
    # 较昨日逐项来自面板的 sub，按页面顺序拼成一行；括号里是昨日收盘值，
    # 由今日值减变化量算出（面板的「前值」就是上一交易日）。
    deltas = []
    for r in _panel_list(payload):
        raw_sub = str(r.get("sub") or "")
        if not raw_sub.startswith("较前值"):
            continue
        delta = raw_sub.replace("较前值", "").strip()
        prev = _prev_value(r.get("value"), delta)
        label = str(r.get("label") or "").strip()
        deltas.append(f"{label} {delta}" + (f"（昨 {prev}）" if prev else ""))
    if deltas:
        out.append("较昨日：" + _join(deltas))
    yl_v, yl_s = val("昨涨停今表现"), sub("昨涨停今表现")
    if yl_v:
        out.append(_join([f"昨涨停今表现 **{yl_v}**", yl_s,
                          f"炸板率 {sub('炸板').replace('率 ', '')}" if sub("炸板") else ""]))
    return [x for x in out if x]


# 主线名 → 东财概念板块名。两边不同名是常态（芯片在概念板块里可能叫半导体），
# 先按别名精确对，对不上再按名称包含兜底；都对不上就跳过并记日志。
_STRENGTH_ALIASES = {
    "芯片": ("芯片概念", "芯片", "半导体", "国产芯片", "半导体概念"),
    "PCB": ("PCB概念", "PCB", "印制电路板", "覆铜板"),
    "农业": ("农业种植", "农牧饲渔", "种业", "转基因"),
    "机器人": ("机器人概念", "人形机器人", "机器人"),
    "AI应用": ("AI应用", "多模态AI", "AI语料", "AIGC概念"),
    "算力": ("算力概念", "东数西算(算力)", "东数西算", "算力租赁", "云计算"),
    # 同花顺没有裸「华为」，只有华为概念与华为昇腾/鲲鹏/欧拉等细分。主线「华为」
    # 指的是那个 42 家涨停的总板块，不是某个细分，必须精确对到「华为概念」。
    "华为": ("华为概念", "华为"),
    "家电": ("家用电器", "家电"),
    # 光通信在同花顺没有同名板块，炒作主体就是共封装光学(CPO)，按等价处理。
    "光通信": ("共封装光学(CPO)", "CPO", "光通信", "光模块"),
    "商业航天": ("商业航天", "航天概念"),
    "智能电网": ("智能电网", "特高压"),
    # 化工在同花顺没有裸名板块：12-03 化工 20 家涨停成为唯一主线，却因
    # 「化工 未匹配到板块」整条线没有涨幅，选股参考跟着漏掉当日主线。
    # 按同花顺板块名的可能写法依次尝试，命中哪个日志会写明；都不中就仍跳过。
    "化工": ("化工行业", "化学制品", "氟化工概念", "煤化工概念"),
    # 只收确定同义的。「酿酒→白酒概念」不收：酿酒含白酒、啤酒、黄酒，
    # 映射到白酒概念会偏；这类留在 strength_missing 里标「无对应指数」。
    "烟草制品": ("烟草", "烟草概念"),
    # 基础建设在同花顺没有同名概念，题材映射表已核定到 PPP概念（覆盖 72.7%，参考级）。
    "基础建设": ("基础建设", "基建", "PPP概念"),
}

# 同花顺没有单列的题材，用多个同花顺概念等权平均合成一条；各项都必须在全量里才出数。
# 物理AI（2026-12-16 用户定）：多模态AI + 无人驾驶，两项同日涨幅 -0.01% / +0.16%，合成 +0.1%。
# 涨停数反查：多模态AI 2 家 + 无人驾驶 4 家，并集 5 家，覆盖 lianban 物理AI 3 只（思特奇、千里科技、天奇股份）。
# 端侧AI（2026-12-18 定）：同花顺 390 个概念无同名单一板块；按终端形态取
# AI眼镜 + 智能座舱 + 智能音箱 + 智能穿戴 等权平均。12-17 成分反查覆盖 lianban 端侧AI
# 9 只涨停中的 6 只（国光电器、美格智能、广和通、思特奇、千里科技、惠威科技）；
# AI PC 不在当日全量 gnzjl（387 个）里，不纳入合成，避免缺项整行落空。
_STRENGTH_COMPOSITES = {
    "物理AI": ("多模态AI", "无人驾驶"),
    "端侧AI": ("AI眼镜", "智能座舱", "智能音箱", "智能穿戴"),
}

# 行业池（hyzjl 90 个）的别名。连板网里当行业用的题材名走这一张。
# 只收能对得上的；「医药」不在内：行业池把它拆成医药商业、化学制药、
# 中药、生物制品、医疗器械、医疗服务六个二级行业，没有总量口径，
# 硬指一个就是造假，留给「无对应」标注。
def _zt_sector_counts(date: str) -> Dict[str, int]:
    """涨停股按同花顺行业归类，用于校验题材→板块的映射。

    12-07 涨停池 51 家里 sector="医疗服务" 正好 2 家（创新医疗、澳洋健康），
    而连板网矩阵里「医药」也是 2 家——这就是名字对不上时的硬校验。
    只靠名字会把「医药」映射到「医药商业」（实际 0 家涨停），靠这个能筛掉。
    """
    fp = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data", "zt_pool", f"{date}.json",
    )
    try:
        with open(fp, encoding="utf-8") as fh:
            rows = (json.load(fh) or {}).get("rows") or []
    except Exception:  # noqa: BLE001 - 缺涨停池不影响主表
        return {}
    cnt: Dict[str, int] = {}
    for r in rows:
        sec = re.sub(r"[ⅠⅡⅢ]+$", "", str(r.get("sector") or "").strip()).strip()
        if sec:
            cnt[sec] = cnt.get(sec, 0) + 1
    return cnt


_STRENGTH_ALIASES_HY = {
    "食品饮料": ("食品加工制造", "饮料制造"),
    "酿酒": ("白酒", "饮料制造"),
    "地产链": ("房地产",),
    "通信": ("通信设备", "通信服务"),
    "零售": ("零售", "互联网电商"),
    "美容护理": ("美容护理",),
    "机器人": ("自动化设备", "通用设备"),
    "光通信": ("通信设备", "光学光电子"),
    # 食品饮料/医药/零售在同花顺只有白酒、创新药、无人零售这类子类，涨幅口径
    # 与主线不是一回事，故意不配别名——宁可不出数字，也不给读者一个对不上的涨幅。
}


def _concept_match(theme: str, boards: List[Dict[str, Any]], aliases=None):
    """主线名 → 最贴近的板块，返回 (板块, 命中名)；对不上返回 (None, "")。"""
    key = re.split(r"[（(]", unescape_markdown_label(theme))[0].strip()
    if not key:
        return None, ""
    table = _STRENGTH_ALIASES if aliases is None else aliases
    by_name = {b["name"]: b for b in boards}
    for name in (key, *table.get(key, ())):
        hit = by_name.get(name)
        if hit is not None:
            return hit, name
    # 板块池是全量 387 个时，子串兜底会把「零售」配到「无人零售」、「医药」配到
    # 「医药电商」，前缀兜底也躲不掉（医药电商同样以「医药」开头），涨幅与主线
    # 都不是一回事。只认「主线名 + 概念/板块/指数」这种同义改名（「芯片」→
    # 「芯片概念」），其余宁可不显示数字，也不给读者一个对不上的涨幅。
    candidates = [
        b for b in boards if b["name"] in (key + "概念", key + "板块", key + "指数")
    ]
    if not candidates:
        return None, ""
    hit = candidates[0]
    return hit, hit["name"]


def _prev_trade_date(payload: Dict[str, Any], date: str) -> str:
    """矩阵表头里的上一交易日。

    matrix.dates 是站点那十天热力矩阵的表头，新→旧排列，本身就是交易日历。
    取严格早于 date 的最大一个：矩阵偶尔滞后一个交易日，直接拿 dates[1] 会取到
    今天自己。拿不到就返回空串，调用方据此不印「较昨日」。
    """
    dates = [
        d for d in ((payload.get("matrix") or {}).get("dates") or [])
        if d and d < date
    ]
    return max(dates) if dates else ""


# 同花顺概念板块指数：data.10jqka 的公开 JSON，不需要 hexin-v 签名、不需要 cookie。
# 行情中心的 /gn/detail/ 列表页有 chameleon 签名墙（401），这条接口没有。
_THS_BLOCK_TOP_URL = (
    "https://data.10jqka.com.cn/dataapi/limit_up/block_top"
    "?filter=HS,GEM2STAR&date={date}"
)
_THS_BLOCK_TOP_REFERER = (
    "https://data.10jqka.com.cn/datacenterph/limitup/limtupInfo.html"
)


def _ths_block_top(date: str) -> Optional[List[Dict[str, Any]]]:
    """同花顺概念板块指数当日涨幅，按涨停家数排的前 20 个板块。

    字段 ``change`` 是同花顺自编板块指数的涨跌幅，与东财 ``concept_flow`` 是
    同一类东西——第三方编制的板块指数，不是交易所发布的官方指数（交易所不发
    "华为昇腾""算力租赁"这种概念指数）。两家编制方不同，数字不可互换。

    覆盖范围只有当日涨停家数前 20，不是全市场 390 个概念，调用方要按命中率
    决定是否降级到东财全量。返回 ``None`` 表示接口没通，``[]`` 表示通了但没数据。
    """
    ymd = str(date or "").replace("-", "").strip()
    if len(ymd) != 8 or not ymd.isdigit():
        print(f"strength: 同花顺 block_top 日期非法 {date!r}", file=sys.stderr)
        return None
    req = urllib.request.Request(
        _THS_BLOCK_TOP_URL.format(date=ymd),
        headers={
            "User-Agent": UA,
            "Referer": _THS_BLOCK_TOP_REFERER,
            "Accept": "application/json, text/plain, */*",
        },
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
    except Exception as exc:  # noqa: BLE001 - 缺一块，不是整份晚报失败
        print(f"strength: 同花顺 block_top 请求失败: {exc}", file=sys.stderr)
        return None
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        print(f"strength: 同花顺 block_top 解析失败: {exc}", file=sys.stderr)
        return None
    # status_code=0 是成功；不能写成 `or -1`，0 会被当成假值，成功反被判成失败。
    try:
        status = int(data.get("status_code"))
    except (TypeError, ValueError):
        status = -1
    if status != 0:
        print(f"strength: 同花顺 block_top status_code={status}", file=sys.stderr)
        return None
    boards: List[Dict[str, Any]] = []
    for b in data.get("data") or []:
        name = str(b.get("name") or "").strip()
        if not name:
            continue
        try:
            pct = float(b.get("change"))
        except (TypeError, ValueError):
            continue
        boards.append(
            {
                "name": name,
                "pct": pct,
                "limit_up": int(b.get("limit_up_num") or 0),
                "continuous": int(b.get("continuous_plate_num") or 0),
            }
        )
    print(
        f"strength: 同花顺 block_top {len(boards)} 个板块 "
        f"{len(raw) // 1024}KB {time.time() - started:.1f}s",
        file=sys.stderr,
    )
    return boards


# 同花顺概念资金流页：服务端渲染的 GBK 表格，每页 50 个概念板块，翻 8 页就是
# 全量 387 个。同域的 ajax 接口有 chameleon 签名墙（401），这个页面没有。
# 与 block_top 是同一套同花顺概念指数——12-02 实测前 20 个板块涨跌幅逐条相同
# （20/20，差 0.00），区别只在这里没有涨停家数。
# gnzjl = 概念资金流（387 个），hyzjl = 行业资金流（90 个）。
# 连板网的题材名有一半是行业分类，概念池里没有对等物，
# 2026-12-07 食品饮料、零售、美容护理、地产链就是因此被丢弃的。
# 两级匹配：先概念，后行业。
_THS_BLOCK_ALL_URL = (
    "https://data.10jqka.com.cn/funds/{kind}/field/tradezdf/order/desc/page/{page}/"
)
_THS_BLOCK_ALL_REFERER = "https://data.10jqka.com.cn/funds/{kind}/"
# 387 个板块按 50 一页是 8 页，第 9 页是空页收尾；板块数将来变多也能兜住。
_THS_BLOCK_ALL_PAGES = 9
# 2026-12-29：12-29 晚报 gnzjl 第 6 页、hyzjl 第 2 页 SSL 握手超时，整份只拿到
# 前 5 页（250/387）与前 1 页（50/90）。单页失败后隔 1s 重试一次，仍失败才停，
# 已拿到的照用；最坏多等约一次超时（20s）。
_THS_BLOCK_ALL_TIMEOUT = 20.0
_THS_BLOCK_ALL_RETRY_DELAY = 1.0


def _parse_ths_block_rows(html: str) -> List[Dict[str, Any]]:
    """从概念资金流页的表格里取「板块名 + 涨跌幅」。

    页面是服务端渲染的固定表格：第 2 列板块名、第 4 列涨跌幅。2026-12-28 起只采用
    主力净额、不采用资金净额，第 7 列资金净额不解析、不落盘。不引 HTML 解析依赖，
    正则切行就够；解析不出来的行直接跳过，不猜。
    """
    out: List[Dict[str, Any]] = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells = [
            re.sub(r"<[^>]+>", "", c).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        ]
        if len(cells) < 4:
            continue
        name, pct_raw = cells[1], cells[3]
        if not name or not pct_raw.endswith("%"):
            continue
        try:
            pct = float(pct_raw.rstrip("%"))
        except ValueError:
            continue
        out.append({"name": name, "pct": pct})
    return out


def _ths_block_all(kind: str = "gnzjl", pages: int = 0) -> Optional[List[Dict[str, Any]]]:
    """同花顺全量概念板块的当日涨跌幅（387 个），按涨幅降序。

    block_top 只给当日涨停家数前 20，主线里「昨天有、今天没涨停」的那几条不在
    其中；这个页面给全部概念板块，用来补齐。返回值语义与 _ths_block_top 一致：
    ``None`` 一页都没通，``[]`` 通了但没数据；单页失败（含 SSL 超时）重试一次，
    仍失败就停，已拿到的照用。
    """
    boards: List[Dict[str, Any]] = []
    started = time.time()
    ok_pages = 0
    for page in range(1, (pages or _THS_BLOCK_ALL_PAGES) + 1):
        req = urllib.request.Request(
            _THS_BLOCK_ALL_URL.format(kind=kind, page=page),
            headers={"User-Agent": UA, "Referer": _THS_BLOCK_ALL_REFERER.format(kind=kind)},
        )
        raw: Optional[bytes] = None
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(req, timeout=_THS_BLOCK_ALL_TIMEOUT) as resp:
                    raw = resp.read()
                break
            except Exception as exc:  # noqa: BLE001 - 缺一页，不是整份晚报失败
                hint = "，%.0fs 后重试一次" % _THS_BLOCK_ALL_RETRY_DELAY if attempt == 1 else "，重试仍失败"
                print(f"strength: 同花顺{kind}第 {page} 页失败{hint}: {exc}", file=sys.stderr)
                if attempt == 1:
                    time.sleep(_THS_BLOCK_ALL_RETRY_DELAY)
        if raw is None:
            break
        rows = _parse_ths_block_rows(raw.decode("gbk", "replace"))
        if not rows:
            break
        boards.extend(rows)
        ok_pages += 1
    if not boards:
        print(f"strength: 同花顺{kind} 0 个板块", file=sys.stderr)
        return [] if ok_pages else None
    print(
        f"strength: 同花顺{kind} {len(boards)} 个板块 {ok_pages} 页 "
        f"{time.time() - started:.1f}s",
        file=sys.stderr,
    )
    return boards


def _concept_strength(payload: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """主线在概念板块里的当日涨跌幅，条长按涨跌幅绝对值归一。

    板块涨幅按「同花顺全量 → 同花顺 block_top → 东财 → 连板网」四级降级取：

    1. 同花顺全量 ``gnzjl``：概念资金流页的 387 个板块，与 block_top 同一套指数、
       涨跌幅逐条一致，覆盖全部概念板块，每次晚报都拉。
    2. 同花顺 ``block_top``：免签名公开 JSON，带涨停家数，但只覆盖当日涨停家数
       前 20 的板块；全量一页都没通时兜底。
    3. 东财 ``concept_flow``：全市场概念板块，覆盖最全，但 12-01 起对 GitHub
       Actions 的出口频繁 502（国内直连正常，海外出口被 push2 的 CDN 断开）。
    4. 连板网 ``#s-strength``：前三级都拿不到时回退，由调用方保留原值。

    同花顺命中不到一半主线时整块改用东财，不把两家的数字混在同一张表里——
    同花顺与东财各编各的板块指数，同一行混两种口径，读者无从核对。

    返回值分三种：``None`` 两级接口都没通（调用方回退连板网那份），``[]`` 接口
    通了但一条主线都没对上板块（故障与匹配问题要分开看日志），否则是按涨幅
    降序的行，每行带 ``src`` 标明这一块用的是哪家口径。
    """
    lines = (payload.get("matrix") or {}).get("lines") or []
    # 2026-12-18 审计 P1-12：主线强度只列在榜主线（今日有涨停的线）；昨日有、今日归零的
    # 断档线单独放「今日断档主线」，不进强度表、也不参与强弱排序（页面表头早已这么写，
    # 之前这里把 today==0 的线也收进来，两处口径对不上）。
    themes = [
        (str(r.get("line") or "").strip(), int(r.get("today") or 0))
        for r in lines
        if str(r.get("line") or "").strip() and int(r.get("today") or 0) > 0
    ]
    if not themes:
        return []

    # 同花顺那 387 个是「概念板块」，而连板网的题材名很多是「行业分类」
    # （食品饮料、地产链、美容护理、医药、零售）。两套名字空间没有对等物，
    # 硬映射会造假（「食品饮料→食品安全」是错的）。
    # 但以前是直接 continue，15 条只出 7 条，另外 8 条连存在都不告诉读者。
    # 2026-12-07 食品饮料 2 家涨停就这么消失了，而当日白酒概念 +2.36% 领涨。
    missing: List[Dict[str, Any]] = []

    def _rows_for(boards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        used: set = set()
        missing.clear()
        for theme, _n in themes:
            _key = re.split(r"[（(]", theme)[0].strip()
            _comp = _STRENGTH_COMPOSITES.get(_key)
            if _comp:
                _by_name = {str(b.get("name") or ""): b for b in boards}
                _parts = [_by_name[n] for n in _comp if n in _by_name]
                if len(_parts) == len(_comp):
                    _vals = [float(b["pct"]) for b in _parts]
                    _matched = "+".join(_comp)
                    if _matched in used:
                        continue
                    used.add(_matched)
                    out.append(
                        {
                            "name": theme,
                            "value": sum(_vals) / len(_vals),
                            "matched": _matched,
                            "composite": _matched,
                        }
                    )
                    continue
            hit, matched = _concept_match(theme, boards)
            if hit is None:
                # 把含这个名字的板块列出来：下次调别名表时照日志改，不靠猜。
                _key = re.split(r"[（(]", theme)[0].strip()
                _near = [
                    str(b.get("name") or "")
                    for b in boards
                    if _key and _key in str(b.get("name") or "")
                ][:5]
                print(
                    f"strength: {theme} 未匹配到板块"
                    + (f"（含此名的板块：{'、'.join(_near)}）" if _near else ""),
                    file=sys.stderr,
                )
                missing.append({"name": theme, "pct": "—", "missing": True})
                continue
            # 同一条线在 matrix 里会有带括号和不带括号两条（AI应用 / AI应用(AI视频)），
            # 落到同一个板块时只留先出现的那条，不把同一个数字印两遍。
            if matched in used:
                continue
            used.add(matched)
            out.append({"name": theme, "value": float(hit["pct"]), "matched": matched})
        return out

    got_source = False
    rows: List[Dict[str, Any]] = []
    src = ""
    pool = 0
    # 概念全量与行业全量共用一次同花顺板块主力净额取数，避免同一轮晚报重复拉两张全量表。
    _mf_map = None

    # 第一级：同花顺全量（387 个板块）。与 block_top 是同一套概念指数、涨跌幅逐条
    # 一致，覆盖全部概念，所以每次都拉，不按命中率决定要不要拉——目标是 13 条能对
    # 上几条就显示几条，不是「至少一半」。block_top 时代的半数门槛是为了「换源要
    # 整块换」才设的，同口径的全量不存在混排，门槛不适用。
    _mf_concept: Optional[Dict[str, float]] = None
    _mf_industry: Optional[Dict[str, float]] = None
    _mf_map: Optional[Dict[str, float]] = None
    all_boards = _ths_block_all()
    if all_boards:
        # 387 个板块的全量截面留一份：页面只用命中主线的那几行，落盘要全量，
        # 明天算「这个板块连续几天走强」才有得比。
        _mf_concept, _mf_industry = _ths_main_force_maps()
        _mf_map = dict(_mf_concept)
        _mf_map.update(_mf_industry)
        if not _mf_concept:
            payload.setdefault("errors", []).append(
                "ths main_force_net: 同花顺凭证概念板块主力净额不可用，main_force_net 留空（页面不出资金净额列）"
            )
        if not _mf_industry:
            payload.setdefault("errors", []).append(
                "ths main_force_net: 同花顺凭证行业板块主力净额不可用，main_force_net 留空（页面不出资金净额列）"
            )
        payload.setdefault("extra", {})["strength_all"] = [
            {
                "name": r.get("name"), "pct": r.get("pct"),
                "main_force_net": _mf_map.get(str(r.get("name") or "")),
            }
            for r in all_boards
            if r.get("name")
        ]
        got_source = True
        rows = _rows_for(all_boards)
        src = "同花顺全量"
        pool = len(all_boards)
        print(
            f"strength: 同花顺全量命中 {len(rows)}/{len(themes)}",
            file=sys.stderr,
        )

    # 全量一页都没通时才退回 block_top（1 次请求，只覆盖涨停家数前 20）。
    if not rows:
        ths_boards = _ths_block_top(str(payload.get("date") or ""))
        if ths_boards is not None:
            got_source = True
            rows = _rows_for(ths_boards)
            src = "同花顺"
            pool = len(ths_boards)

    # 2026-12-27 A5：取消「不足半数整块降级东财」——东财不再作为降级层，
    # 涨跌幅列用同花顺公开接口（gnzjl / block_top），main_force_net 只认凭证 thsdk，
    # 缺失留空标源，不拿资金净额填充。
    if not rows:
        if got_source:
            print(f"strength: {src or '板块源'} 0 行，本块留空", file=sys.stderr)
            return []
        print("strength: 同花顺全量/block_top 都没通，回退连板网", file=sys.stderr)
        return None


    # 两级匹配：概念池对不上的，再拿行业池试一次。
    # 食品饮料、零售、美容护理、地产链这类名字在同花顺是行业不是概念，
    # 只查 gnzjl 永远查不到，读者就只看到一个「—」。
    if missing:
        _hy = _ths_block_all("hyzjl", 3)
        if _hy:
            _mf_hy = _mf_industry if _mf_industry is not None else _ths_main_force_maps()[1]
            payload.setdefault("extra", {})["industry_all"] = [
                {
                    "name": b.get("name"), "pct": b.get("pct"),
                    "main_force_net": _mf_hy.get(str(b.get("name") or "")),
                }
                for b in _hy
                if b.get("name")
            ]
            _fixed = []
            for m in list(missing):
                h2, m2 = _concept_match(m["name"], _hy, _STRENGTH_ALIASES_HY)
                if h2 is not None:
                    _fixed.append({
                        "name": m["name"],
                        "value": float(h2["pct"]),
                        "pct": h2["pct"],
                        "matched": m2,
                        "src": "行业",
                    })
                    missing.remove(m)
            # 三级：名字对不上时，用涨停家数校验。
            # 「医药」在行业池里没有同名项，但涨停池 sector=医疗服务 正好 2 家，
            # 与矩阵给的 2 家吹平。要求语义有重叠且涨停数完全相等，
            # 且最高重叠度唯一——并列就放弃，宁可标「无对应」也不猜。
            if missing:
                _zt = _zt_sector_counts(str(payload.get("date") or ""))
                _today = {nm: n for nm, n in themes}
                for m in list(missing):
                    need = _today.get(m["name"], 0)
                    if not need or not _zt:
                        continue
                    _c = []
                    for b in _hy:
                        nm2 = str(b.get("name") or "")
                        if not nm2:
                            continue
                        ov = len(set(m["name"]) & set(nm2))
                        if not ov or _zt.get(nm2, 0) != need:
                            continue
                        _c.append((ov, nm2, b))
                    if not _c:
                        continue
                    _c.sort(key=lambda x: -x[0])
                    if len(_c) > 1 and _c[0][0] == _c[1][0]:
                        print(
                            "strength: " + m["name"] + " 涨停数校验有并列候选，放弃",
                            file=sys.stderr,
                        )
                        continue
                    _ov, _nm2, _b2 = _c[0]
                    _fixed.append({
                        "name": m["name"],
                        "value": float(_b2["pct"]),
                        "pct": _b2["pct"],
                        "matched": _nm2,
                        "src": "行业",
                    })
                    missing.remove(m)
                    print(
                        "strength: " + m["name"] + " 靠涨停数对到 " + _nm2,
                        file=sys.stderr,
                    )

            if _fixed:
                rows.extend(_fixed)
                print(f"strength: 行业池补中 {len(_fixed)} 条", file=sys.stderr)

    rows.sort(key=lambda r: -r["value"])

    # 表头要能说清这一块覆盖多大、命中几条主线：同花顺全量与 block_top 是同一套
    # 指数但覆盖 387 个 vs 前 20 个，写死一句话就变成另一种口径误导。
    #
    # 必须在行业池补行之后才定：2026-12-08 那天概念池命中 11 条，
    # 行业池又补了 4 条，表头却写着「16 条主线命中 11 条」，而下面列了 15 个
    # 板块——读者数一遍就知道对不上。
    payload.setdefault("extra", {})["strength_meta"] = {
        "src": src,
        "pool": pool,
        "total": len(themes),
        "hit": len(rows),
    }

    # 主表只收「有涨停的题材」（themes 来自主连板矩阵），普跌日必然全负。
    # 2026-12-07 白酒、酒店餐饮、食品饮料、贵金属当日逆势领涨，一条都没进表，
    # 而「明日关注」又推荐了酿酒——两处自相矛盾。全量板块已经在上面落盘，
    # 这里单独补一段「当日涨幅前列」，与主表分开展示，不混入 strength_em。
    _top_rows: List[Dict[str, Any]] = []
    if all_boards:
        _hit = {str(r.get("matched") or "") for r in rows}
        _cand = [
            {"name": str(b.get("name") or ""), "pct": b.get("pct")}
            for b in all_boards
            if str(b.get("name") or "") and str(b.get("name") or "") not in _hit
        ]
        _top_rows = _strength_sorted(_cand)[:6]
        payload.setdefault("extra", {})["strength_top"] = _top_rows
    if missing:
        payload.setdefault("extra", {})["strength_missing"] = list(missing)
        print(f"strength: {len(missing)} 条无对应概念指数，已标注", file=sys.stderr)
        print(
            f"strength: 当日涨幅前列 {len(_top_rows)} 条已落盘",
            file=sys.stderr,
        )
    # 一行汇总写进日志：核对同花顺与东财的差异时，grep 一次就能看到每条主线
    # 落到了哪个板块、取的是多少、用的哪家口径。
    print(
        f"strength[{src}]: "
        + " · ".join(f"{r['name']}→{r['matched']} {r['value']:+.1f}%" for r in rows),
        file=sys.stderr,
    )
    top = max(abs(r["value"]) for r in rows) or 1.0
    for r in rows:
        # 条长按涨跌幅绝对值归一：同一天里跌得最狠的那条满格，剩下的按比例缩。
        # 涨跌幅和条长是两个维度，颜色分涨跌、长度分幅度，读者不用换算。
        r["bar"] = max(2, min(100, int(round(abs(r["value"]) / top * 100))))
        r["pct"] = pct_text(r["value"])
        # 行业池补中的行保留 src="行业"，其余行写全局源（同花顺全量/东财）。
        if r.get("src") != "行业":
            r["src"] = src
        del r["value"]
    return rows


_STRENGTH_SOURCE_NOTE = {
    "同花顺": "口径：同花顺概念板块指数，只覆盖当日涨停家数前 20 的板块；未进前 20 的主线不显示涨幅。",
    "同花顺全量": "口径：同花顺概念板块指数（全量 387 个板块），与「涨停家数前 20」是同一套指数、同一口径。",
}


def _strength_note(payload: Dict[str, Any]) -> List[str]:
    """主线强度用的是哪家板块指数、覆盖多大、命中几条主线，在表头交代一次。

    同花顺与东财各编各的板块指数，数字不可互换；读者要拿这个涨幅去页面上对，
    得先知道看的是哪一家。覆盖数与命中数随当日实际取值变，不能写死。
    """
    extra = payload.get("extra") or {}
    rows = extra.get("strength_em") or []
    meta = extra.get("strength_meta") or {}
    src = str(meta.get("src") or next((r.get("src") for r in rows if r.get("src") and r.get("src") != "行业"), ""))
    pool, total, hit = meta.get("pool"), meta.get("total"), meta.get("hit")
    if src == "同花顺全量":
        head = (
            f"口径：同花顺概念板块指数（全量 {pool} 个板块），"
            if pool
            else "口径：同花顺概念板块指数（全量），"
        ) + "与「涨停家数前 20」是同一套指数、同一口径。"
    else:
        head = _STRENGTH_SOURCE_NOTE.get(src)
    if not head:
        return []
    if "涨跌幅" not in head:
        head += "数值为今日涨跌幅。"
    if total and hit is not None:
        head += f"当日 {total} 条主线命中 {hit} 条。"
    missing_names = [
        str(r.get("name") or "").strip()
        for r in (extra.get("strength_missing") or [])
        if isinstance(r, dict) and r.get("name")
    ]
    if missing_names:
        head += "缺：" + "、".join(missing_names) + "（无对应板块指数）。"
    # 只报「命中几条主线」会让读者以为全市场只有那几条在动。
    # 2026-12-07 是 49 涨 / 336 跌，比「7 条主线全负」有用得多。
    _sa = extra.get("strength_all") or []
    _up = _dn = 0
    for _b in _sa:
        try:
            _v = float(str(_b.get("pct") or "").replace("%", "").replace("+", ""))
        except (TypeError, ValueError):
            continue
        if _v > 0:
            _up += 1
        elif _v < 0:
            _dn += 1
    if _up or _dn:
        head += f"全量 {_up + _dn} 个板块中上涨 {_up} 个、下跌 {_dn} 个。"
    # 行业分类的题材（食品饮料、零售、地产链）概念池里没有，用行业池补，
    # 表头必须说清楚，否则读者以为全是概念指数。
    # 2026-12-18 审计 P2-17：表头区分概念指数与行业指数，并点名哪几条用的是行业指数
    # （行上的 src 之前被统一覆盖成全局源，导致下面这层区分拿不到信息）。
    ind_rows = [str(r.get("name") or "") for r in rows if r.get("src") == "行业" and r.get("name")]
    if ind_rows:
        head += (
            "行业分类的题材改用同花顺行业指数（非概念指数）："
            + "、".join(ind_rows)
            + "，括号内是实际对应的行业名。"
        )
    elif extra.get("industry_all"):
        head += "行业分类的题材用同花顺行业指数补中，括号内是实际对应的行业名。"
    comps = [f"{r['name']} 取{r['composite']}等权平均" for r in rows if r.get("composite")]
    if comps:
        head += "；".join(comps) + "。"
    return [head]

def _strength_lines(payload: Dict[str, Any]) -> List[str]:
    """主线强度：页面与推送读同一份行，不在这里另算一遍。"""
    extra = payload.get("extra") or {}
    rows = extra.get("strength_em")
    if rows is None:
        rows = extra.get("strength") or []
    # 与页面同一个排序：推送里也是涨得最多的一条排在最前，不然同一天两份
    # 文字顺序不一样，读者会以为是两套数。
    rows = _strength_sorted(rows)
    def _cell(r):
        # 合成行标明是哪两项等权平均，不把合成数说成同花顺单只指数。
        if r.get("composite"):
            return f"{r['name']} {r['pct']}（{r['composite']}等权平均）"
        # 行业池补中的行，标出实际对到的行业名，读者能看出不是同名。
        if r.get("src") == "行业" and r.get("matched") and r.get("matched") != r.get("name"):
            return f"{r['name']} {r['pct']}（{r['matched']}）"
        return f"{r['name']} {r['pct']}"

    items = [_cell(r) for r in rows if r.get("name")]
    out = _rows(items, 4)
    miss = extra.get("strength_missing") or []
    if miss:
        out.append("")
        out.append("**概念池无对应指数**（有涨停但无同名板块，不给涨跌幅，避免硬映射）")
        out.extend(_rows([f"{r['name']} —" for r in miss if r.get("name")], 4))
    top = extra.get("strength_top") or []
    if top:
        out.append("")
        out.append("**当日涨幅前列**（全量板块里涨得最好的，不要求有涨停）")
        out.extend(_rows([f"{r['name']} {r['pct']}" for r in top if r.get("name")], 3))
    return out


# 主力资金里混着的账户类与名单类标签：它们不是板块，读者拿「融资融券 +254 亿
# / -0.01%」对不出任何行情（2026-11-27 就是这样一行排在第 4 位）。名单类
# （专精特新、MSCI 成分）同理：涨跌幅属于名单里的股票，不属于「这个板块」。
_ACCOUNT_TAG_RE = re.compile(
    r"^(融资融券|股权激励|机构重仓|基金重仓|社保重仓|QFII|北向|陆股通|深股通|沪股通|转债标的|"
    r"专精特新|MSCI|标普|富时罗素|昨日涨停|昨日连板|昨日首板|昨日触板|昨日炸板|"
    r"预盈预增|预亏预减|业绩预增|业绩预减|业绩预升|业绩预降|业绩扭亏|业绩首亏|高送转|送转|"
    r"高股息|央企|中字头|中特估|红利|国企改革|破净|低价股|高价股|次新股|"
    r"微盘股|小盘股|大盘股|中盘股|权重股)"
)


def _flow_lines(payload: Dict[str, Any]) -> List[str]:
    """主力资金：板块流入/流出、个股流入/流出四组，按页面顺序全量输出。

    页面每组八行，截到前五会把读者最想看的尾部（净额较小的那几只）切掉。
    每组标题单独一行，条目每行三条，手机上不会横向溢出。

    账户类与名单类标签先剔掉：它们是「哪些票共用一个属性」，不是「哪个板块
    在涨」，与同一张表里的行业/概念板块不是一套口径，混排会让读者误读。
    """
    flows = (payload.get("extra") or {}).get("flows") or {}
    out = []
    dropped = []
    for label, rows in flows.items():
        cells = []
        for r in rows or []:
            name = str(r.get("name") or "")
            if not name:
                continue
            if label.startswith("板块") and _ACCOUNT_TAG_RE.match(name):
                dropped.append(name)
                continue
            cells.append(f"{name} {r['amount']}" + (f"（{r['pct']}）" if r.get("pct") else ""))
        if not cells:
            continue
        out.append(f"**{label}**")
        out.extend(_rows(cells, 3))
    if dropped:
        print("flows: 账户类/名单类标签已剔除 " + "、".join(dropped), file=sys.stderr)
    return out


def _board_flow_lines(payload: Dict[str, Any]) -> List[str]:
    """资金流向近期趋势的文字版，与页面共用同一份 extra.board_flow。"""
    bf = (payload.get("extra") or {}).get("board_flow") or {}
    if not isinstance(bf, dict):
        return []
    industry = [r for r in (bf.get("industry") or []) if isinstance(r, dict)]
    raw_concept = [r for r in (bf.get("concept") or []) if isinstance(r, dict)]
    concept = board_flow_visible(raw_concept)
    excluded = board_flow_excluded(raw_concept)
    if not industry and not concept:
        return []
    source = str(bf.get("source") or "")
    src = {"lianban": "第三方信源", "eastmoney": "东财", "ths": "同花顺主力净额（仅当日）"}.get(source, source or "第三方信源")
    has5 = any(isinstance(r.get("net_5d"), (int, float)) for r in industry + concept)

    def _num(v: Any) -> str:
        return f"{v:+.2f}" if isinstance(v, (int, float)) else "—"

    def _pick(rows: List[Dict[str, Any]], descending: bool) -> List[Dict[str, Any]]:
        return board_flow_rank(rows, industry + concept, descending, 5)

    out: List[str] = []
    for group, label, rows in (("行业板块", "行业", industry), ("概念题材", "概念", concept)):
        if not rows:
            continue
        out.append(f"**{group}**")
        # 2026-12-22 审计 P2-3：排序键是近 5 日净额，标题把窗口写在前面，如「行业 - 5日净流入前5」。
        # 2026-12-30 用户要求：每张表单独标注排序口径，流入/流出分别写明。
        win = "5日" if has5 else "当日"
        for descending, flow_word in ((True, "净流入"), (False, "净流出")):
            out.append(f"**{label} · {win}{flow_word}前5**（按{win}主力{flow_word}排序）")
            for r in _pick(rows, descending):
                head = [str(r.get("name") or "")]
                if isinstance(r.get("pct"), (int, float)):
                    head.append(f"今日涨跌幅：{r['pct']:+.2f}%")
                leader = str(r.get("leader") or "").strip()
                # 2026-12-18 审计 P1-7：领涨股与板块净额分列两行；涨幅取不到写「—（取数失败）」。
                leader_line = ""
                if leader:
                    leader_pct = r.get("leader_pct")
                    pct_txt = f"{leader_pct:+.2f}%" if isinstance(leader_pct, (int, float)) else "—（取数失败）"
                    leader_line = f"  领涨股：{leader}（{pct_txt}）"
                net_val = r.get("net")
                net_txt = f"{_num(net_val)}亿" if isinstance(net_val, (int, float)) else "—（取数失败）"
                bits = []
                if has5:
                    bits.append(f"3日 {_num(r.get('net_3d'))} · 5日 {_num(r.get('net_5d'))} · 10日 {_num(r.get('net_10d'))}")
                # 2026-12-22 审计 P2-2：尾盘Δ 缺值也要显式标「—」，不整项省略。
                tail_val = r.get("tail_delta")
                bits.append(
                    f"尾盘Δ {_num(tail_val) if isinstance(tail_val, (int, float)) else '—'}"
                )
                if r.get("limit_up") is not None:
                    bits.append(f"涨停 {r['limit_up']}")
                out.append("- " + " ".join(head) + ((" " + " · ".join(bits)) if bits else ""))
                if leader_line:
                    out.append(leader_line)
                out.append(f"  板块当日净额：{net_txt}")
    if not out:
        return []
    hint = f"（{src}口径 · {'按近5日主力净额排序' if has5 else '按当日主力净额排序'}"
    if excluded:
        hint += " · 已剔除走势/资金属性板块：" + "、".join(excluded)
    # 2026-12-18 审计 P2-13：概念段 3 日净额全缺时写明原因（源站只给 5/10 日）。
    if concept and not any(isinstance(r.get("net_3d"), (int, float)) for r in concept):
        hint += " · 概念段源站仅提供 5/10 日净额，3 日缺"
    elif concept and any(not isinstance(r.get("net_3d"), (int, float)) for r in concept):
        hint += " · 表中「3日 —」为源站未提供该板块 3 日净额"
    hint += "）"
    return [hint] + out


def _drop_account_tags(payload: Dict[str, Any]) -> None:
    """把账户类/名单类标签从资金榜里摘掉，页面、推送、模型输入共用一份。

    这些标签是「哪些票共用一个属性」，不是「哪个板块在涨」：融资融券、专精
    特新、基金重仓的涨跌幅属于名单里的股票，不属于「这个板块」。文字推送早
    就剔了，页面却直接渲染原表——2026-11-30 页面「板块流入」第 2 行还是
    「专精特新 +84.19亿」，同一份晚报两套口径，读者对不出这是哪个板块。
    """
    flows = (payload.get("extra") or {}).get("flows") or {}
    dropped: List[str] = []
    for label, rows in list(flows.items()):
        if not str(label).startswith("板块"):
            continue
        keep = []
        for r in rows or []:
            name = str(r.get("name") or "")
            if _ACCOUNT_TAG_RE.match(name):
                dropped.append(name)
                continue
            keep.append(r)
        flows[label] = keep
    if dropped:
        print("flows: 页面同口径剔除 " + "、".join(dropped), file=sys.stderr)


def _matrix_lines(payload: Dict[str, Any]) -> List[str]:
    matrix = payload.get("matrix") or {}
    dates = matrix.get("dates") or []
    target = str(payload.get("date") or "")
    # 矩阵整页可能还停在上一交易日。2026-11-30 18:30 那次抓到的当日列还没定版
    # （人形机器人 31 家、昨日 25 家），19:36 才变成 56 家 / 56 家；而同一篇的
    # 盘后洞察写的是「今日达 56 家」——两个数并列，读者无从判断哪个是真的。
    # 表头最新列不是目标日期时，宁可整块不展示，也不把旧列当成今日。
    if target and dates and dates[0] != target:
        return [f"（矩阵最新为 {dates[0]}，{target} 当日未定版，本节暂缺）"]
    out = []
    faded = []
    for row in matrix.get("lines") or []:
        today, prev = row.get("today", 0), row.get("prev", 0)
        if today == 0 and prev == 0:
            continue
        if today == 0:
            # 昨日有、今日归零：单独归到「今日 0 涨停」，不混进主线表。
            faded.append(
                f"- **{row['line']}** 昨日 {prev} 家 → 今日 0 家（第三方信源口径）"
                f"{' · 显著降温' if prev >= 5 else ''}"
                f"（当日涨停数{row['delta1']:+d} · 今日断档）"
            )
            continue
        bits = [
            f"昨 {prev}",
            f"当日涨停数{row['delta1']:+d}",
            f"连续{row['streak']}天进入主线",
        ]
        if row.get("state"):
            bits.append(str(row["state"]))
        out.append(f"- **{row['line']}** {today} 家涨停（" + " · ".join(bits) + "）")
        if len(out) >= 8:
            break
    if faded:
        out.append("")
        out.append("今日 0 涨停：")
        out.extend(faded)
    return out


def _driver_lines(payload: Dict[str, Any]) -> List[str]:
    matrix = payload.get("matrix") or {}
    day = matrix.get("day") or {}
    dates = matrix.get("dates") or []
    target = str(payload.get("date") or "")
    # 与主线追踪同一道闸：矩阵整页停在旧日期时，下面回退用的「矩阵当日列」
    # 本身也是旧数，回退等于换个说法继续冒充今日，所以这里直接不出。
    if target and dates and dates[0] != target:
        return [f"（矩阵最新为 {dates[0]}，{target} 当日未定版，本节暂缺）"]
    stale = day.get("stale")
    if stale is None:
        stale = bool(day.get("date") and dates and day.get("date") != dates[0])
    if stale or not day.get("lines"):
        # 每日主线块滞后时用矩阵当日列，并写明口径，别让读者以为那是原表。
        fb = [x for x in (matrix.get("lines") or []) if x.get("today", 0) > 0][:6]
        if not fb:
            return []
        items = [f"**{x['line']}** {x['today']} 家" for x in fb]
        return ["（产业线口径 · 页面每日主线为 " + str(day.get("date") or "前一日") + "）"] + _rows(items, 3)
    out = []
    for x in day["lines"]:
        line = f"- **{x['name']}** {x['count']} 家"
        if x.get("driver"):
            line += f"｜{x['driver']}"
        if x.get("leader"):
            line += f"｜龙头 {x['leader']}"
        out.append(line)
    return out


def _pick_lines(payload: Dict[str, Any], limit: int = 4) -> List[str]:
    out = []
    if payload.get("filter"):
        # 这一块的 60 日涨幅是信源原值，不是 price_stage 算的。
        # 2026-12-07 审计把它当成我们的数字，反推出「系统性偏低 0.5–3.5pct」：
        # 实测信源用的是后复权（古井 12.44%、今世缘 13.34%），
        # 而我们的 price_stage 现在是前复权（15.94%、16.21%）。
        # 不改信源值（它是这三个池的入选依据，改了池和数就对不上），
        # 但必须把口径说在前面。
        out.append("60 日涨幅为信源原值（后复权口径），与本报自算的前复权值可能相差 0.5–3.5 个百分点。")
    for label, block in (payload.get("filter") or {}).items():
        rows = block.get("rows") or []
        if not rows:
            continue
        total = block.get("total")
        head = f"**{label}**" + (f" 共 {total} 只" if total else "")
        out.append(head)
        for r in rows[:limit]:
            bits = _join([str(r.get("sector") or ""), f"60日 {r.get('gain60')}" if r.get("gain60") else "",
                          high_position(r.get("from_high60"))])
            out.append(f"- **{r.get('name')}**" + (f" {bits}" if bits else ""))
    return out


def _lhb_lines(payload: Dict[str, Any], limit: int = 8) -> List[str]:
    items = (payload.get("lhb") or {}).get("items") or []
    concepts = payload.get("concepts") or {}
    out = []
    for it in items:
        if len(out) >= limit:
            break
        # 转债与可交换债不上个股龙虎榜的逻辑：读者拿它对不上题材，涨跌幅口径也
        # 不同。先滤掉再取前 8，不能让一只转债占掉一个位置。
        if _is_bond(it.get("code")):
            continue
        theme = ""
        for t in ((concepts.get(it.get("code") or "") or {}).get("themes") or [])[:1]:
            theme = t
        bits = _join([str(it.get("net") or ""), str(it.get("chg") or ""), theme])
        out.append(f"- **{it.get('name')}**" + (f" {bits}" if bits else ""))
    return out


def _regulatory_prior(payload: Dict[str, Any], window: int = 10) -> Dict[str, str]:
    """近 window 个交易日里，每只票最后一次出现在监管异动名单上的日期。

    只做标注，不删行：展示块按口径给完整名单，读者要能分清「今天新触发」与
    「连着几天挂在名单上」。选股侧的 10 日硬剔除在 ``focus_history``，两处口径
    各自独立——展示要全，选股要干净，不能拿同一个筛子两头用。
    """
    date = str(payload.get("date") or "")
    out: Dict[str, str] = {}
    try:
        docs = theme_streak.load_history(HISTORY_DIR, window=window + 1)
    except Exception:  # noqa: BLE001 - 历史读不到就全部按新触发，不挡整块
        return out
    for doc in docs:
        day = str((doc or {}).get("date") or "")
        if not day or day == date:
            continue
        for item in (doc or {}).get("regulatory") or []:
            name = str((item or {}).get("name") or "").strip()
            if name and (name not in out or day > out[name]):
                out[name] = day
    return out


def _regulatory_lines(payload: Dict[str, Any]) -> List[str]:
    """监管异动：当日名单全量列出，不截断、不按历史去重。

    站点这份名单是当日快照（``parse_alerts`` 已按今年连板数重排），本身就是
    「今天被交易所点名的所有票」。原先 ``limit=8`` 把 2026-12-11 的 19 只截成
    8 只，读者会以为那就是全部；用户 2026-12-11 定口径：展示块用完整名单。
    近 10 日出现过的票加一句日期标注，让「新触发」与「延续」可分，但重复出现
    不隐藏——去重只在选股侧做。
    """
    items = (payload.get("regulatory") or {}).get("items") or []
    if not items:
        return []
    prior = _regulatory_prior(payload)
    out: List[str] = []
    repeated = 0
    for it in items:
        name = str(it.get("name") or "").strip()
        bits = _join([str(it.get("kind") or ""),
                      f"今年 {it['boards']} 板" if it.get("boards") else ""])
        day = prior.get(name)
        if day:
            repeated += 1
            bits = _join([bits, f"{day[5:]} 已在名单"])
        out.append(f"- **{it.get('name')}**" + (f" {bits}" if bits else ""))
    if repeated:
        head = f"共 {len(items)} 只，其中 {repeated} 只近 10 日已出现过（带日期的几条）"
    else:
        head = f"共 {len(items)} 只，均为今日新触发"
    return [head] + out


def _review_lines(payload: Dict[str, Any]) -> List[str]:
    doc = payload.get("lianban") or {}
    text = str(doc.get("ai_review") or "").strip()
    if not text:
        # 站点正文收盘后才写进当日页面，18:30 抓的那次可能还没有（2026-11-30
        # 就是：18:30 为空、19:36 才有 439 字）。整块不出现会让读者以为漏了，
        # 写一行说明，其余各块照出。
        return ["（今日第三方复盘未出，本节暂缺）"]
    # 全文照登：第二段「重点游资」是席位信息最密的地方，截断会把结论切掉，
    # 读者看到的「…」不是排版省略，是内容缺失。
    body = text.replace("连板网", "第三方信源").replace("lianban.net", "第三方信源")
    paras = [p.strip() for p in body.split("\n\n") if p.strip()]
    # 每段一个引用行、段间留一个空引用行：Markdown 里这仍是同一个引用块的两段，
    # 不会裂成两个灰框。
    return ["\n>\n".join("> " + p.replace("\n", "\n> ") for p in paras)]


# 连板网的「今日信号面」不是当日信号。它是站点按自己的指标、对一段行情给出的
# 结构判断，不定期更新——改的是内容本身，不是每天按当日 K 线重算。2026-11-23 那
# 次已经查清：标题写「今日」，内容却是 11-20 收出的大阴触发的，站点自己在同一位置
# 标着「2026-11-20 前瞻今日表现」。
#
# 所以不再拿当日盘面去筛它。原先的「信号说跌、当日该指数涨过 1% 就丢」会误杀：
# 2026-11-24 的 🔵 科创超跌 说的是「超跌反弹区」，正文里带「大跌/下跌」被当成看跌，
# 又因为科创50 当日 +1.81% 判成矛盾，恰好删在它被验证的那天。
#
# 改成按「内容有没有变」决定出不出：
#
#   内容变了   -> 当天晚报放一次，并把这一版落成一个新文件
#   内容没变   -> 整块隐藏，直到站点下次更新
#   没抓到     -> 不出，也不改动已记录的那一版
#   回补历史   -> 不出，也不碰状态（「最新」在历史页上没有意义）
#
# 每一版存成 data/signals/<日期>_<时刻>.json，旧的从不覆盖：文件名按时间排好，
# `ls data/signals` 本身就是一份更新履历，不必翻 git log。判定只看最新那个文件
# ——内容变了就再落一个，没变就继续隐藏。
#
# 标题因此叫「最新大盘信号」。这块内容也不进模型输入（见 build_model_input），
# 免得模型把一段跨日的结构判断当成当日盘面来解读。
SIGNAL_DIR = Path("data/signals")


def _shanghai_now() -> datetime:
    return datetime.now(timezone(timedelta(hours=8)))


def _shanghai_today() -> str:
    return _shanghai_now().strftime("%Y-%m-%d")


def _weekend_notice(now, *, allow_weekend: bool) -> str:
    """周末不出晚报时返回一句提示，否则返回空串。

    2026-12-13 加。晚报此前没有这道闸：休市闸问的是「东财涨停池有没有今天的
    数」，周日问不到就判休市，18:30 照推一份「休市提示」；东财答不上来时按
    开市处理，用周五的盘面写一份周日的报。两种都不该发。
    判定与早报同一处（``src.processing.weekend``），这里只换称呼。
    """
    return weekend_notice(now, allow_weekend=allow_weekend, noun="晚报")


def _signal_fingerprint(rows: List[Dict[str, str]]) -> str:
    """只按内容算指纹：空白差异不算更新，改了字才算。"""
    norm = [
        [
            re.sub(r"\s+", "", str(r.get("chip") or "")),
            re.sub(r"\s+", "", str(r.get("text") or "")),
        ]
        for r in rows
        if (r.get("chip") or r.get("text"))
    ]
    return hashlib.sha256(
        json.dumps(norm, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _signal_versions() -> List[Path]:
    """已记录的每一版，按文件名升序。文件名是 <日期>_<时刻>.json，排序即时间序。"""
    try:
        return sorted(p for p in SIGNAL_DIR.glob("*.json") if p.is_file())
    except OSError as exc:  # noqa: BLE001
        print(f"signals: 版本目录读不出来（{exc}），按首次处理", file=sys.stderr)
        return []


def _load_latest_signal() -> Dict[str, Any]:
    """读最新那一版。读不出来时返回 {"_broken": True}。

    这里故意不「往前找一版继续比」：上一版是旧的，拿它当基准会把一次真实的更新
    判成「没变」而整块藏掉。宁可多出一次，也不能把站点新给的判断漏掉——而且这一期
    会顺手重记一版，下一期就恢复正常了。
    """
    versions = _signal_versions()
    if not versions:
        return {}
    latest = versions[-1]
    try:
        doc = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # noqa: BLE001
        print(
            f"signals: {latest.name} 读不出来（{exc}），按「上次不明」处理",
            file=sys.stderr,
        )
        return {"_broken": True}
    if not isinstance(doc, dict) or not doc.get("fingerprint"):
        print(f"signals: {latest.name} 结构不对，按「上次不明」处理", file=sys.stderr)
        return {"_broken": True}
    doc["_file"] = latest.name
    return doc


def _save_signal_version(rows: List[Dict[str, str]], date: str) -> str:
    """内容一变就落一个新文件，旧的从不覆盖。返回文件名，写不进去返回空串。"""
    now = _shanghai_now()
    state = {
        "fingerprint": _signal_fingerprint(rows),
        "shown_on": date,
        "recorded_at": now.isoformat(timespec="seconds"),
        "rows": [
            {"chip": str(r.get("chip") or ""), "text": str(r.get("text") or "")}
            for r in rows
        ],
    }
    stem = f"{date}_{now.strftime('%H%M%S')}"
    path = SIGNAL_DIR / f"{stem}.json"
    n = 2
    # 同一秒里改两次几乎不可能，但真撞上就加序号，绝不覆盖已经记下的那一版。
    while path.exists():
        path = SIGNAL_DIR / f"{stem}_{n}.json"
        n += 1
    try:
        SIGNAL_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:  # noqa: BLE001 - 存不下就退化成每天出，不影响别的块
        print(f"signals: 版本写不进去（{exc}），下一期会重出", file=sys.stderr)
        return ""
    return path.name


def _signal_row_key(row: Dict[str, Any]) -> tuple:
    return (
        re.sub(r"\s+", "", str(row.get("chip") or "")),
        re.sub(r"\s+", "", str(row.get("text") or "")),
    )


def _published_signal_rows() -> set:
    """历史所有已发布版本（data/signals/*.json）里出现过的行。"""
    seen = set()
    for path in _signal_versions():
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for row in (doc.get("rows") or []) if isinstance(doc, dict) else []:
            if isinstance(row, dict):
                key = _signal_row_key(row)
                if key[0] or key[1]:
                    seen.add(key)
    return seen


def _select_signals(rows: List[Dict[str, str]], date: str) -> List[Dict[str, str]]:
    """决定这一期出不出这一块，返回要渲染的几条；空列表表示整块不出。"""
    if not rows:
        print("signals: 页面上没有这一块，本期不出，状态不变", file=sys.stderr)
        return []
    if date != _shanghai_today():
        print(f"signals: 回补 {date}，不碰状态，本期不出", file=sys.stderr)
        return []
    latest = _load_latest_signal()
    if latest.get("_broken"):
        name = _save_signal_version(rows, date)
        print(
            f"signals: 上一版读不出来，本期照常放出 {len(rows)} 条并重记"
            f"（{name or '未落盘'}）",
            file=sys.stderr,
        )
        return rows
    prev = str(latest.get("fingerprint") or "")
    shown_on = str(latest.get("shown_on") or "")
    fresh = _signal_fingerprint(rows)
    if fresh != prev:
        # 2026-12-16：与上一版不同不代表站点出了新信号。当日两条分别是 12-07 出过的
        # 「大盘跌势延续(创业板 12-04 起)」与 11-20/23 出过的「游资资金面防守提示」，
        # 都是旧内容重新组合。规则：只要每一条都在历史已发布版本里出现过，就是旧内容，
        # 整块不出、不记新版本；至少有一条从未出过，才算站点更新。
        known = _published_signal_rows()
        fresh_rows = [r for r in rows if _signal_row_key(r) not in known]
        if not fresh_rows:
            print(
                f"signals: 与上一版不同，但 {len(rows)} 条全是历史已出过的旧内容，本期隐藏",
                file=sys.stderr,
            )
            return []
        name = _save_signal_version(rows, date)
        print(
            f"signals: 内容变了，本期放出 {len(rows)} 条"
            f"（{date}，记入 {name or '未落盘'}）",
            file=sys.stderr,
        )
        return rows
    if shown_on == date:
        # 同一天重跑（手动 dispatch 或补跑）：当天已经出过，继续出，
        # 否则重跑一次就把页面上的这一节弄丢了。
        print(f"signals: 与上一版相同，但 {date} 已出过，重跑仍出", file=sys.stderr)
        return rows
    print(
        f"signals: 与上一版相同（{shown_on or '无记录'} 出的），本期隐藏",
        file=sys.stderr,
    )
    return []


def _signal_lines(payload: Dict[str, Any]) -> List[str]:
    """最新大盘信号：形态 + 历史统计，一条一段。

    标签自带 🔴/🔵/❄️，那是连板网用来区分「风险 / 机会 / 防守」的唯一标记，
    去掉这三个 emoji 就只剩三行长得一样的话。
    """
    out: List[str] = []
    for row in ((payload.get("extra") or {}).get("signals")) or []:
        chip = str(row.get("chip") or "").strip()
        text = str(row.get("text") or "").strip()
        if chip and text:
            out.append(f"**{chip}** {text}")
    return out


def _overseas_lines(payload: Dict[str, Any]) -> List[str]:
    """外盘：当日亚太在上、前夜美股在下，标签把时点写在脸上。

    读者先关心今天亚洲怎么走（当日），再看昨夜美股（前夜），所以亚太排前面；
    标签也把时点写明，免得把隔夜的跌幅当成今天亚太的。
    """
    groups = (payload.get("extra") or {}).get("overseas") or []
    order = (("亚太", "当日亚太"), ("美股", "前夜美股"))

    def _key(group: Dict[str, Any]) -> int:
        label = str(group.get("label") or "").split(" · ")[0]
        for i, (word, _) in enumerate(order):
            if word in label:
                return i
        return len(order)

    out: List[str] = []
    for g in sorted(groups, key=_key):
        items = [f"{x['name']} {x['pct']}" for x in (g.get("items") or []) if x.get("name")]
        label = str(g.get("label") or "").split(" · ")[0]
        if not items:
            # 休市那一组只有原因没有数：照页面同一条口径，不印旧数据。
            note = str(g.get("note") or "")
            if note:
                for word, shown in order:
                    if word in label:
                        label = shown
                        break
                out.append(f"**{label}** {note}")
            continue
        for word, shown in order:
            if word in label:
                label = shown
                break
        line = f"**{label}** " + " · ".join(items)
        # 有数也有休市说明：亚太可能一部分市场开了、一部分没开。说明跟在
        # 数字后面，不占掉这一组的位置，也不让读者以为整组都休市。
        note = str(g.get("note") or "")
        if note:
            line += f"（{note}）"
        out.append(line)
    return out


def _pack(lines: List[str]) -> List[str]:
    """连续的列表行用单换行连成一块。

    Markdown 把空行分隔的 ``- `` 项渲染成松散列表，每项套一层 <p>，
    手机上间距翻倍；同一块里的项只换行不空行，才是紧凑列表。
    """
    out: List[str] = []
    buf: List[str] = []
    for x in lines:
        if x.startswith(("- ", "> ")):
            buf.append(x)
            continue
        if buf:
            out.append("\n".join(buf))
            buf = []
        out.append(x)
    if buf:
        out.append("\n".join(buf))
    return out


def data_markdown(
    payload: Dict[str, Any],
    focus_lines: Optional[List[str]] = None,
    read: Optional[Dict[str, Any]] = None,
    note: str = "",
) -> str:
    """整条推文正文：研判与数字板块按读者实际读下去的顺序拼成一份 Markdown。

    诗句 → 定性 → 温度 → 盘面 → 外盘参考 → 最新大盘信号 → 四段研判 → 第三方
    复盘 → 与第三方复盘结论对比 → 主力资金 → 主线追踪 → 主线强度 → 龙虎榜 →
    监管异动 → 明日关注 → 选股参考 → 今日人气榜。

    开篇只放当天最硬的三个事实，研判紧跟其后；第三方复盘与逐条对比连着放；
    资金、主线、龙虎榜、监管属于明细佐证，靠后放，读者要查再往下翻；选股参考
    收在最后，先看我们的判断，再看别人的候选池，两套口径不会混在一起。
    """
    read = read or {}
    chunks: List[str] = []

    poem = _poem_markdown(read)
    if poem:
        chunks.append(poem)
    headline = str(read.get("headline") or "").strip()
    if headline:
        chunks.append(f"## {headline}")
    # The stats line stays a blockquote under the verdict: grey, indented and
    # visibly a footnote, so it never competes with the call above it.
    if note:
        chunks.append(f"> 🌡️ {note}")

    def sec(title: str, lines: List[str]) -> None:
        if lines:
            chunks.append(f"## {title}\n\n" + "\n\n".join(_pack(lines)))

    # 开篇只留四样：盘面、今日催化、外盘、最新大盘信号。盘面回答「今天怎么样」，
    # 催化紧跟着回答「盘中出了什么事」，外盘与信号讲的是跨日的结构。
    mark = len(chunks)
    sec("盘面", _index_lines(payload) + _kpi_lines(payload))
    sec("今日催化", catalyst_push_lines(payload.get("catalysts")))
    sec("外盘参考", _overseas_lines(payload))
    sec("最新大盘信号", _signal_lines(payload))
    if len(chunks) > mark:
        chunks.insert(mark, "---")

    # 研判四段接在后面：先看事实，再听解释。
    for block in _read_sections_markdown(read):
        chunks.append(block)
    # 第三方复盘与逐条对比连着放，中间不插任何东西，两段才成对照。
    sec("第三方复盘", _review_lines(payload))
    for block in _dissent_markdown(read, payload):
        chunks.append(block)

    # 明细数据靠后：资金、主线、龙虎榜、监管是佐证，读者要查再往下翻。资金先于
    # 主线——先看钱往哪去，再看哪条线在走；主线追踪与主线强度前后相接。
    mark = len(chunks)
    sec("主力资金今日动向", _flow_lines(payload))
    sec("资金流向近期趋势", _board_flow_lines(payload))
    sec("主线追踪", _matrix_lines(payload))
    sec("主线强度", _strength_note(payload) + _strength_lines(payload))
    sec("龙虎榜 · 题材归属", _lhb_lines(payload))
    sec("监管异动", _regulatory_lines(payload))
    if len(chunks) > mark:
        chunks.insert(mark, "---")

    if focus_lines:
        sec("明日关注", _pack(focus_lines) + _ledger_lines())
    if payload.get("risk_text"):
        sec("明日风险", [str(payload["risk_text"])])
    sec("第三方信源选股参考", _pick_lines(payload))
    # 人气榜收在最末：它是「今天谁被看得最多」，不是判断，放在判断之后。
    sec("今日人气榜", renqi_push_lines(payload.get("renqi") or {}))
    return "\n\n".join(chunks)


# ---------------------------------------------------------------------------
# 第三方复盘：从当日页面上取，按内容判，不等 status
#
# 站点要到 21:30 前后才把 status 标成 final（11-16 至 11-23 五个交易日实测
# 21:30:06～21:30:15），但正文本身收盘后就写进 days/<date>.html 了：11-24
# 13:41 盘中抓那一页，#airv 还是空的；11-23 定版后同一位置是 399 字。
#
# 既然正文先到、标签后到，就按正文判：页面是当日那一页（render_day 保证），
# 正文非空、且自报的日期与计数跟当日对得上，就收；为空或对不上，这段整块
# 不要，晚报其余部分照出。不再等 final——等它等于把整份晚报押到 21:30。
# ---------------------------------------------------------------------------
_EMPTY_AIRV = re.compile(r'<div class="airv" id="airv">\s*</div>')
_AIRV_BLOCK = re.compile(r'<div class="airv" id="airv">(.*?)<div class="aisig"', re.S)
_AIRV_BODY = re.compile(r'<div class="aib">(.*?)</div>', re.S)
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_DATE_FULL = re.compile(r"(\d{4})\s*[-年]\s*(\d{1,2})\s*[-月]\s*(\d{1,2})")
_DATE_MD = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")
# 站点的正文用「只」，早前的页面用过「家」，两种都收。
_REVIEW_COUNTS = {
    "limit_up": re.compile(r"涨停\s*(\d+)\s*[只家]"),
    "limit_down": re.compile(r"跌停\s*(\d+)\s*[只家]"),
    "adv": re.compile(r"上涨\s*(\d+)\s*[只家]"),
    "dec": re.compile(r"下跌\s*(\d+)\s*[只家]"),
}
# 题材涨停数有两种写法：紧挨着的「机器人概念67只」，和隔了半句的
# 「机器人开盘成群启动，以19只涨停居题材首位」。两种都要能读到，
# 否则正文一变写法，校验就一项都命中不了（11-24 就是这样）。
_REVIEW_THEME_NEAR = re.compile(r"([\u4e00-\u9fa5A-Za-z]{2,10})\s*(\d+)\s*只")
_REVIEW_THEME_FAR = re.compile(r"([\u4e00-\u9fa5A-Za-z]{2,10})[^。；\n]{0,15}?(\d+)\s*只涨停")


def _review_text(page: str) -> str:
    """页面里「今日AI复盘」的正文，盘中为空串。"""
    if _EMPTY_AIRV.search(page):
        return ""
    block = _AIRV_BLOCK.search(page)
    if not block:
        return ""
    body = _AIRV_BODY.search(block.group(1))
    if not body:
        return ""
    raw = _BR_RE.sub("\n", body.group(1))
    text = _html.unescape(_TAG_RE.sub("", raw))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _theme_limit(name: str, limits: Dict[str, Any]) -> Any:
    """把正文里的题材名对到当日题材块的名字上。

    正文可能写简称（「机器人」对「机器人概念」），也可能因为隔了半句而把
    描述一起吞进来（「机器人开盘成群启动」），所以从全名开始逐段截前缀去试。
    """
    if name in limits:
        return limits[name]
    for cut in range(len(name), 1, -1):
        head = name[:cut]
        if head in limits:
            return limits[head]
        for key, val in limits.items():
            if key.startswith(head):
                return val
    return None


def _review_matches_day(
    text: str, date: str, kpi: Dict[str, Any], themes: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """正文里的日期与数字，跟当日对一遍。

    这里要挡的只有一件事：站点把上一日的正文留在今天的页面上。所以判定分两档：

    - **日期写错了**（正文写 11月23日、页面是 11-24）→ 直接不收，没有余地。
    - **数字对不上** → 只有当「一项都对不上」时才不收。正文写的是收盘后某一刻
      的数、KPI 后来又更新过，单项差几个数很常见；只要还有一项能对上，就说明
      这份正文写的是今天，收。一项可比项都没提到时也不收不了——页面本身就是
      当日那一页，正文非空即当日的。
    """
    agrees: List[str] = []
    conflicts: List[str] = []
    checked = 0
    date_wrong = ""

    full = _DATE_FULL.search(text)
    if full:
        got = f"{int(full.group(1)):04d}-{int(full.group(2)):02d}-{int(full.group(3)):02d}"
        checked += 1
        if got != date:
            date_wrong = f"正文日期={got}"
    else:
        for m in _DATE_MD.finditer(text):
            got = f"{int(m.group(1)):02d}-{int(m.group(2)):02d}"
            checked += 1
            if not date.endswith(got):
                date_wrong = f"正文日期={got}"

    for key, pat in _REVIEW_COUNTS.items():
        hit = pat.search(text)
        want = kpi.get(key)
        if not hit or want is None:
            continue
        checked += 1
        if int(hit.group(1)) == int(want):
            agrees.append(f"{key}={want}")
        else:
            conflicts.append(f"{key} 正文{hit.group(1)}≠当日{want}")

    limits = {
        str(t.get("name") or "").strip(): t.get("limit_up")
        for t in themes or []
        if str(t.get("name") or "").strip()
    }
    seen = set()
    for pat in (_REVIEW_THEME_NEAR, _REVIEW_THEME_FAR):
        for m in pat.finditer(text):
            name, num = m.group(1).strip(), int(m.group(2))
            if name in seen:
                continue
            # 正文写「机器人」、题材块写「机器人概念」，按前缀认同一个；
            # 反过来，远距离那条正则可能把描述一起吞进来（「机器人开盘成群
            # 启动」），所以逐段缩短前缀再试一次。
            want = _theme_limit(name, limits)
            if want is None:
                continue
            seen.add(name)
            checked += 1
            if int(want) == num:
                agrees.append(f"{name}={want}")
            else:
                conflicts.append(f"{name} 正文{num}只≠当日{want}只")

    ok = not date_wrong and (not conflicts or bool(agrees))
    return {
        "ok": ok,
        "checked": checked,
        "agrees": agrees,
        "conflicts": conflicts,
        "date_wrong": date_wrong,
        "reasons": ([date_wrong] if date_wrong else []) + conflicts,
    }


def parse_day_review(page: str, date: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """当日页上的「今日AI复盘」，只在内容确实是这一天的才收。

    不收时返回 ai_review 为空、date_verified 为 False：页面与推送都不渲染那
    一段，模型也拿不到第二意见，其余各块不受影响。
    """
    kpi = payload.get("kpi") or {}
    themes = kpi.get("_themes") or []
    text = _review_text(page)
    base = {
        "status": kpi.get("_status"),
        "updated_at": kpi.get("_updated_at"),
        "themes": themes,
        "ai_review": "",
        "page": f"{BASE}/days/{date}.html",
    }
    if not text:
        base["date_check"] = {
            "requested": date, "chars": 0, "checked": 0,
            "reasons": ["页面里的今日AI复盘为空"],
        }
        base["date_verified"] = False
        print(
            f"third-party review: date={date} absent — the section stays empty",
            file=sys.stderr,
        )
        return base

    verdict = _review_matches_day(text, date, kpi, themes)
    base["date_check"] = {"requested": date, "chars": len(text), **verdict}
    base["date_verified"] = bool(verdict["ok"])
    if not verdict["ok"]:
        print(
            f"third-party review: date={date} rejected — {verdict['reasons']};"
            " the section stays empty",
            file=sys.stderr,
        )
        return base
    base["ai_review"] = text
    print(
        f"third-party review: date={date} accepted — {len(text)} chars,"
        f" {verdict['checked']} cross-checks passed",
        file=sys.stderr,
    )
    return base


def _review_fallback(date: str) -> Dict[str, Any]:
    """页面里读不到 AI 复盘时，走站点 MCP 取同一天的复盘正文。

    2026-12-15：站点把「今日AI复盘」改成 today.html 上的按钮浮层，
    days/<date>.html 的 #airv 为空；MCP 仍返回同一份正文。
    18:30 时正文可能已出、status 尚未到 final，因此这里不要求 final，
    仍由 _check_day 核对 kpi.date / page / updated_at / 正文计数。
    """
    try:
        review = mcp_review(date, timeout=25.0, require_final=False)
    except Exception as exc:  # noqa: BLE001 - 兜底失败不挡晚报
        print(f"third-party review: MCP fallback failed — {exc}", file=sys.stderr)
        return {}
    check = review.get("date_check") or {}
    if not review.get("date_verified") or not str(review.get("ai_review") or "").strip():
        reasons = check.get("reasons") or review.get("error") or "空"
        print(
            f"third-party review: MCP fallback rejected — {reasons}",
            file=sys.stderr,
        )
        return {}
    print(
        f"third-party review: date={date} accepted via MCP — "
        f"{len(str(review.get('ai_review') or ''))} chars",
        file=sys.stderr,
    )
    return _round_review_pct(review)


def _stamp(date: str) -> str:
    """``2026-11-20`` → ``11月20日``。

    Server酱 的 title 只收 32 个字符，完整写法「Kenny's Horizon 2026-11-20
    盘后洞察晚报」是 33 个字符，被砍掉的正好是「晚报」的「报」。日期改写成
    「11月20日」省 4 个字符，落在 29，产品名一个字不动。
    """
    match = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", date or "")
    if not match:
        return date
    return f"{int(match.group(1))}月{int(match.group(2))}日"


def _closed(day: str) -> tuple:
    """``(是否休市, 原因)``。

    判据与早报同一条，只认报价日期：东财涨停池当天有池子就是开市，回的是更早
    的日期就是休市。日历只用来补「为什么」，判定不看它——周末、临时休市（台风、
    国葬）都不在任何一张年表里，但报价日期上一眼就能看出来。

    问不到（网络、限流）时不下结论：晚报多印一份的代价，比在交易日漏掉整份
    晚报小得多。所以 ``None`` 按开市处理，日志留一行。
    """
    # 收盘前不判休市。
    #
    # 这条闸只看「东财涨停池当天有没有数」，而盘前那口池子必然是空的，
    # 取回来的 qdate 停在上一交易日——那不是「今天没开市」，是「今天还没开」。
    # 2026-12-09 07:25 晚报被提前触发，就是这样把 12-09 判成休市，
    # 推了一条「Kenny's Horizon 12月9日 休市提示」。
    # 晚报是收盘后的产品，15:00 之前根本不该走到这个判断。
    now = datetime.now(timezone(timedelta(hours=8)))
    if day == now.strftime("%Y-%m-%d") and now.hour < 15:
        print(
            f"closed check skipped for {day}: {now:%H:%M} is before the close",
            file=sys.stderr,
        )
        return False, ""
    try:
        state = session.opened(day)
    except Exception as exc:  # noqa: BLE001 - 判不出来就照常出稿
        print(f"session probe {day} failed: {exc}", file=sys.stderr)
        return False, ""
    if state is False:
        return True, market_calendar.reason(day, "CN")
    if state is None:
        print(
            f"session probe {day}: unknown, publishing as a trading day",
            file=sys.stderr,
        )
    return False, ""


def closed_markdown(payload: Dict[str, Any]) -> str:
    """休市日的推文正文：一句原因，加外盘与人气榜，别的一概不印。

    顺序照抄交易日那份：先交代今天为什么没有盘，再给还在动的东西。盘面、
    题材、龙虎榜、资金面、研判全部缺席——它们每一块都以「今天交易过」为前提，
    拿上一交易日的数顶上去，读者读到的是昨天。
    """
    closed = payload.get("closed") or {}
    line = str(closed.get("line") or "国内股市今日休市")
    chunks = [
        f"## {line}",
        "",
        "今日没有盘面可复盘：盘面、题材、龙虎榜与研判均不出，以下两块不受休市影响。",
    ]
    overseas = _overseas_lines(payload)
    if overseas:
        chunks.append("## 外盘参考\n\n" + "\n".join(_pack(overseas)))
    renqi = renqi_push_lines(payload.get("renqi") or {})
    if renqi:
        chunks.append("## 今日人气榜\n\n" + "\n".join(_pack(renqi)))
    return "\n\n".join(chunks)


def _publish_closed(args: argparse.Namespace, day: str, reason: str) -> int:
    """休市日的那一份：写页面、推送，只留不受休市影响的部分。

    2026-11-28 之前晚报没有这道闸。休市日 18:30 照跑，``date`` 从连板网/东财
    取到上一交易日，于是把昨天那份页面重写一遍、再把昨天的判断推一次：读者
    收到旧数据，站点上那一天的文件还被覆盖了一次。现在休市日走这条路——页面
    写休市日自己的文件名，历史页一个字节都不动。

    休市日仍然出稿，因为还有东西在动：亚太与美股照常开市，人气榜按自然日累积。
    诗句、盘面、题材、龙虎榜、资金面这些必须以当日交易为前提的块，一律不印。
    """
    payload: Dict[str, Any] = {
        "date": day,
        "closed": {"reason": reason, "line": market_calendar.cn_closed_line(day)},
        "extra": {},
        "errors": [],
    }
    # 外盘与早报同一份口径：当日亚太 + 前夜美股 + 今日期指。
    try:
        payload["extra"]["overseas"] = fetch_overseas(day)
    except Exception as exc:  # noqa: BLE001 - 少一块不挡这一份
        payload["errors"].append(f"overseas: {exc}")
    # 人气榜不依赖当日涨停：它数的是「今天谁被看得最多」，休市日照常给。
    try:
        payload["renqi"] = collect_renqi(day)
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"renqi: {exc}")
        payload["renqi"] = {}
    for err in payload["errors"]:
        print(f"source failed: {err}", file=sys.stderr)
    try:
        for _w in failure_stats.record_and_check(date, payload["errors"]):
            print(f"::warning::{_w}")
    except Exception as exc:  # noqa: BLE001
        print(f"source failed: failure_stats: {exc}", file=sys.stderr)

    page_url = f"{args.base_url.rstrip('/')}/{day}.html"
    html = render_html(payload, {}, page_url)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    day_path = out_dir / f"{day}.html"
    day_path.write_text(html, encoding="utf-8")
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    print(f"page: {day_path} ({len(html.encode('utf-8'))} B)")
    print(f"closed: {day} {payload['closed']['line']}")

    # 故障分级（docs/FAILURE_GRADING.md）：页面为空/未生成属逻辑故障，停止推送。
    fail_on_logic = os.environ.get("HORIZON_FAIL_ON_LOGIC", "1").strip() != "0"
    if fail_on_logic and (not day_path.exists() or not html.strip()):
        print("LOGIC_FAIL: page missing or empty; push stopped", file=sys.stderr)
        return 1

    if args.no_push:
        print("push skipped (--no-push)")
        return 0

    hook = os.environ.get("HORIZON_WEBHOOK_URL", "").strip()
    if not hook:
        print("HORIZON_WEBHOOK_URL not set; push skipped", file=sys.stderr)
        return 0
    title = f"Kenny's Horizon {_stamp(day)} 休市提示"
    if len(title) > 32:
        print(f"warning: title {len(title)} chars > 32, Server酱 will cut it", file=sys.stderr)
    desp = closed_markdown(payload)
    print(
        f"push: title={len(title)} chars / {len(title.encode('utf-8'))} bytes, "
        f"desp={len(desp)} chars"
    )
    ok = push_webhook(hook, title, desp, short=payload["closed"]["line"])
    print(f"push: {'ok' if ok else 'failed'}")
    if not ok:
        try:
            Path(".push-failed").write_text(
                f"{day} {datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8"
            )
        except OSError as exc:  # noqa: BLE001 - a marker must not mask the real error
            print(f"push marker not written: {exc}", file=sys.stderr)
    return 0 if ok else 1


def _late_backfill_date(now: datetime, args_date: Optional[str]) -> Optional[str]:
    """收盘前跑起来时该补哪一天；返回 None 表示按当天出报。

    晚报是收盘后的产品。15:05 之前（盘前、盘中、午休）跑起来，手上只有盘中数，
    照常出今天的报就是把半天的行情当成收盘。这时补上一个工作日，而不是拿
    昨天的数硬出一份今天的。

    判据只看墙钟，不看 ``status``：站点在 18:30 仍是 ``active``（final 要到 21:30），
    用 status 当闸门会把准点那次也挡掉。

    两次真实事故：
    - 2026-12-09 07:24：UTC 12:00 的 schedule 在队列里压了 11 个半小时，跑到盘前。
    - 2026-12-10 10:44：同一类延迟，压了 14h44m，跑到盘中，把 active 数据出了报。
      那一次 workflow 无条件传 ``--date``，这段闸被绕过；现在 workflow 只在显式
      回补时传 ``--date``。

    用 ``--date`` 显式回补的不受影响：那是人在指定历史日期，不是被延迟的定时任务。
    """
    if args_date:
        return None
    cutoff = now.replace(hour=15, minute=5, second=0, microsecond=0)
    if now >= cutoff:
        return None
    back = (now - timedelta(days=1)).date()
    while back.weekday() >= 5:
        back -= timedelta(days=1)
    return back.strftime("%Y-%m-%d")


def _export_target(date: str) -> None:
    """把最终归档日期交给 workflow 的后续步骤。

    workflow 在 Build 之前按「今天或 dispatch 输入」算了一个 TARGET，但脚本可能在
    收盘前把它改成上一个工作日。后面的步骤拿 TARGET 去取
    ``data/market_history/<date>.json``、写 commit message，猜错就会读空文件、
    把补发的报记成今天的。GITHUB_ENV 后写覆盖先写，这里覆盖一次。
    """
    env_path = os.environ.get("GITHUB_ENV")
    if not env_path:
        return
    try:
        with open(env_path, "a", encoding="utf-8") as fh:
            fh.write(f"TARGET={date}\n")
    except OSError as exc:  # noqa: BLE001 - 写不了不该挡住出报
        print(f"could not export TARGET: {exc}", file=sys.stderr)


def _page_online(url: str, timeout: int = 10) -> bool:
    """HEAD 一次线上页面，200 才算已经出过。

    晚报页面只发布在 gh-pages 分支，main 工作区里从来没有 ``docs/post-market/<date>.html``。
    2026-12-10 之前 backfill 判的是本地路径，CI 上恒为「不存在」，等于没判——
    延迟的 run 会重发前一天的报、覆盖页面、再推一次微信。改成探线上。
    探测失败一律当「没有」：宁可重写一次页面，也不能因为网络抖动把该补的报跳过。
    """
    req = urllib.request.Request(
        url, method="HEAD", headers={"User-Agent": "horizon-post-market"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return getattr(resp, "status", 0) == 200
    except Exception:  # noqa: BLE001 - 探不到就当没有
        return False


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Post-close brief: matrix, screens, written read")
    parser.add_argument("--out-dir", default="docs/post-market")
    parser.add_argument("--base-url", default="https://kennyneverland.github.io/Horizon/post-market")
    parser.add_argument("--config", default="data/config.github.json")
    parser.add_argument("--date", help="override the date in the filename (debug)")
    parser.add_argument("--no-llm", action="store_true", help="skip the written read")
    parser.add_argument("--no-browser", action="store_true", help="skip the rendered blocks")
    parser.add_argument("--no-mcp", action="store_true", help="skip the third-party review")
    parser.add_argument("--no-push", action="store_true", help="write the page, do not push")
    parser.add_argument("--dump-model-input", action="store_true", help="print the model payload and exit")
    parser.add_argument(
        "--no-fetch-concepts",
        action="store_true",
        help="only use the shipped concept index; do not fetch missing tickers",
    )
    parser.add_argument(
        "--save-concepts",
        action="store_true",
        help="write newly fetched tickers back into the concept index",
    )
    parser.add_argument(
        "--ignore-holiday",
        action="store_true",
        help="休市闸关掉：按交易日出稿（调试、补历史时用）",
    )
    parser.add_argument(
        "--allow-weekend",
        action="store_true",
        help="周六、周日也出晚报：只给回补与重跑用，定时任务不要带",
    )
    args = parser.parse_args(argv)

    today = args.date or _shanghai_today()

    # 周末不出晚报。这道闸必须排在休市闸前面：休市闸只会把周日判成「休市」，
    # 然后照推一份「休市提示」；判不出来时还会按开市处理，用上一交易日的盘面
    # 写一份周日的报。取数、生成、推送一律不做。
    #
    # 判据是「这份报的日期」，不是「现在几点」：周末手动回补周五那一期，today
    # 是周五，不该被自己挡住。日期认不出来就不下结论，照常往下走。
    try:
        brief_day = datetime.strptime(today, "%Y-%m-%d")
    except (TypeError, ValueError):
        brief_day = None
    notice = (
        _weekend_notice(brief_day, allow_weekend=args.allow_weekend)
        if brief_day is not None
        else ""
    )
    if notice:
        print(f"{notice}：跳过取数、生成与推送", file=sys.stderr)
        return 0
    # 收盘前跑起来，说明这是被 GitHub 延迟的兜底 cron，不是准点那次。
    # 该补哪一天、为什么不能出今天的报，判据与两次事故都写在 _late_backfill_date 里。
    backfill = _late_backfill_date(
        datetime.now(timezone(timedelta(hours=8))), args.date
    )
    if backfill:
        args.date = backfill
        print(
            f"late run; backfilling {args.date} "
            "instead of building today's brief before the close",
            file=sys.stderr,
        )
        # 延迟补发不推微信：前一天那份大概率已经发过，再推一次是打扰，
        # 也白烧 Server酱 的日额度。页面照写，数据照落。
        args.no_push = True
        # 页面只在 gh-pages 上，main 里没有这个文件——判「有没有出过」只能探线上。
        # 2026-12-10 之前这里判的是本地路径，CI 上恒为不存在，等于没判。
        existing_url = f"{args.base_url.rstrip('/')}/{args.date}.html"
        if _page_online(existing_url):
            print(
                f"backfill skipped: {existing_url} already online",
                file=sys.stderr,
            )
            return 0
    # 今天开不开市，先答这一问。休市日按 date 取回来的每个数都是上一交易日的：
    # 页面会盖掉那天自己的文件，推送也会把昨天的判断再发一遍。这一闸排在
    # collect() 之前，省掉一整套取数，也避免把上一交易日的题材写进概念缓存。
    if not args.ignore_holiday:
        closed, reason = _closed(today)
        if closed:
            return _publish_closed(args, today, reason)

    payload = collect(
        no_browser=args.no_browser,
        fetch_concepts=not args.no_fetch_concepts,
        save_concepts=args.save_concepts,
        date=args.date or "",
    )
    matrix = payload["matrix"]
    kpi = payload["kpi"]
    date = args.date or kpi.get("date") or (matrix.get("dates") or [""])[0]
    if not date:
        print("no date from any source; aborting", file=sys.stderr)
        return 2
    payload["date"] = date
    _export_target(date)
    # 主线强度只算一次：页面和推送都读 extra["strength_em"]，两边的名字、涨跌幅
    # 和条长才是同一份数。接口没通时返回 None，保留连板网抓下来的那份兜底。
    _strength = _concept_strength(payload)
    if _strength is not None:
        payload.setdefault("extra", {})["strength_em"] = _strength
    # 今日催化：盘中 09:15–15:05 的政策与产业快讯，命中板块的挂当日涨幅。
    # 必须排在 llm_read 之前——第三段「盘面变动归因」要先说消息面，模型拿不到
    # 这份消息就只能写资金面。板块涨幅用刚算好的主线强度，与页面同一份数。
    # 只并排时间与数据，不写因果；取不到就整块不印，不挡整份晚报。
    try:
        _extra = payload.get("extra") or {}
        payload["catalysts"] = collect_catalysts(
            date, _extra.get("strength_em") or _extra.get("strength") or []
        )
    except Exception as exc:  # noqa: BLE001
        payload.setdefault("errors", []).append(f"catalysts: {exc}")
        payload["catalysts"] = {}
    # 信号块只存在于 days/<date>.html，而且那块要等页面自己的脚本跑完才出现
    # （直接 HTTP 抓回来的是 6 KB 空壳）。date 是上面几个源合出来的，所以放在
    # 这里抓：进 collect() 的时候还不知道该抓哪一天。
    if not args.no_browser:
        try:
            day_page = render_day(date)
        except Exception as exc:  # noqa: BLE001 - 少一块，不影响别的
            payload["errors"].append(f"signals: {exc}")
        else:
            # 只在站点更新了这块内容的那一期放出来；没更新就整块不出。
            try:
                payload["extra"]["signals"] = _select_signals(
                    parse_signals(day_page), date
                )
            except Exception as exc:  # noqa: BLE001
                payload["extra"]["signals"] = []
                payload["errors"].append(f"signals: {exc}")
            # 第三方复盘与信号面同页，同一份 DOM 里取，不再单独打一次 MCP。
            if not args.no_mcp:
                try:
                    payload["lianban"] = _round_review_pct(
                        parse_day_review(day_page, date, payload)
                    )
                except Exception as exc:  # noqa: BLE001
                    payload["errors"].append(f"third-party review: {exc}")
        # 页面解析拿不到（页面改版成按钮浮层 / 渲染超时）时走 MCP 兜底。
        if not args.no_mcp and not str(
            (payload.get("lianban") or {}).get("ai_review") or ""
        ).strip():
            fb = _review_fallback(date)
            if fb:
                payload["lianban"] = fb
    # 涨停池：2026-12-22 起同花顺 Financial-API 为主源，东财留兜底（#17 第一层）。
    # 两源都取一次：同花顺成功时东财只用于日对照日志，失败时东财顶上。
    zt_em_rows: List[Dict[str, Any]] = []
    zt_ths_rows: List[Dict[str, Any]] = []
    zt_ths_error = ""
    try:
        zt_em_rows = (eastmoney.pool("ZT", date) or {}).get("rows") or []
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"eastmoney pool: {exc}")
    try:
        zt_ths_rows = ths_finance.fetch_limit_up_pool(date)
    except Exception as exc:  # noqa: BLE001
        zt_ths_error = str(exc)
        payload["errors"].append(f"ths finance pool: {exc}")
    if zt_ths_rows:
        # 同花顺涨停池不带行业/成交额/换手/流通市值：
        # 行业用同花顺 90 类反查，成交额用行情快照，流通市值用竞价快照，
        # 换手率 = 成交额 ÷ 流通市值 × 100；同花顺取不到的再用东财同代码行兜底。
        # 只补字段，不改名单口径；取不到留空，不补 0。
        em_by_code = {str(r.get("c") or r.get("code") or ""): r for r in zt_em_rows}
        try:
            snaps = ths_finance.fetch_snapshot([r.get("c") for r in zt_ths_rows])
        except Exception as exc:  # noqa: BLE001
            snaps = {}
            payload["errors"].append(f"ths snapshot: {exc}")
        try:
            industries = ths_finance.fetch_industries([r.get("c") for r in zt_ths_rows])
        except Exception as exc:  # noqa: BLE001
            industries = {}
            payload["errors"].append(f"ths industries: {exc}")
        missing_sector = [
            str(r.get("c") or "")
            for r in zt_ths_rows
            if str(r.get("c") or "") and not industries.get(str(r.get("c") or ""))
        ]
        if missing_sector:
            try:
                fb = ths_finance.lookup_industries_from_members(missing_sector)
            except Exception as exc:  # noqa: BLE001
                fb = {}
                payload["errors"].append(f"ths industries fallback: {exc}")
            for code, name in fb.items():
                industries.setdefault(code, name)
            payload["ths_industry_fallback"] = {
                "requested": len(missing_sector),
                "filled": len(fb),
                "still_missing": len([c for c in missing_sector if not industries.get(c)]),
            }
        try:
            float_mvs = ths_finance.fetch_float_market_cap([r.get("c") for r in zt_ths_rows])
        except Exception as exc:  # noqa: BLE001
            float_mvs = {}
            payload["errors"].append(f"ths float_mv: {exc}")
        for r in zt_ths_rows:
            code = str(r.get("c") or "")
            snap = snaps.get(code) or {}
            em = em_by_code.get(code) or {}
            amount = snap.get("turnover")
            if amount not in (None, ""):
                r["amount"] = amount
            sector = industries.get(code)
            if sector:
                r["sector"] = sector
            try:
                cap = float(float_mvs.get(code) or 0)
            except (TypeError, ValueError):
                cap = 0.0
            if cap > 0:
                r["float_mv"] = cap
            try:
                amount_num = float(amount) if amount not in (None, "") else 0.0
            except (TypeError, ValueError):
                amount_num = 0.0
            if cap > 0 and amount_num > 0:
                r["turnover"] = round(amount_num / cap * 100, 2)
            elif r.get("turnover") in (None, "") and em.get("hs") not in (None, ""):
                r["turnover"] = em.get("hs")
            if r.get("float_mv") in (None, "") and em.get("ltsz") not in (None, ""):
                r["float_mv"] = em.get("ltsz")
            if r.get("last_seal") in (None, "") and em.get("lbt") not in (None, ""):
                r["last_seal"] = em.get("lbt")
        try:
            _break_rows = ths_finance.fetch_limit_break_pool(date)
        except Exception as exc:  # noqa: BLE001
            _break_rows = None
            payload["errors"].append(f"ths limit-break-pool: {exc}")
        try:
            _down_rows = ths_finance.fetch_limit_down_pool(date)
        except Exception as exc:  # noqa: BLE001
            _down_rows = None
            payload["errors"].append(f"ths limit-down-pool: {exc}")
        if _break_rows is not None and _down_rows is not None:
            payload["ths_kpi"] = ths_finance.kpi_from_pools(zt_ths_rows, _break_rows, _down_rows)
        else:
            payload["errors"].append("ths kpi: 炸板池/跌停池缺失，六项不齐，转东财兜底")
        payload["em_zt"] = zt_ths_rows
        payload["zt_source"] = "ths_finance"
    elif zt_em_rows:
        payload["em_zt"] = zt_em_rows
        payload["zt_source"] = "eastmoney"
    else:
        payload["em_zt"] = []
        payload["zt_source"] = ""
    if zt_ths_rows or zt_em_rows:
        cmp = zt_pool.compare_rows(zt_ths_rows, zt_em_rows)
        cmp["primary_source"] = payload["zt_source"]
        cmp["fallback_source"] = "eastmoney" if zt_em_rows else ""
        cmp["fallback_used"] = payload["zt_source"] == "eastmoney"
        if zt_ths_error:
            cmp["primary_error"] = zt_ths_error
        payload["zt_compare"] = cmp
    # 涨停池里的票大多不在面板／龙虎榜上，第一次 attach_concepts 没覆盖到；
    # 补抓一次，题材归位才有概念标签可用。抓不到的票留空，不影响别的块。
    if payload.get("em_zt") and not args.no_fetch_concepts:
        try:
            more = attach_concepts(payload, fetch_missing=True, save=args.save_concepts)
            payload["concepts"].update(more)
        except Exception as exc:  # noqa: BLE001
            payload["errors"].append(f"concepts(zt): {exc}")
    # 监管异动带的是早盘页当天那一份；日期对不上就整块丢掉，宁可少一块，
    # 也不要把上一交易日的异常波动名单当成今天的印出来。
    regulatory = payload.get("regulatory") or {}
    if regulatory and regulatory.get("snapshot") != date:
        payload["errors"].append(
            f"regulatory: snapshot {regulatory.get('snapshot') or '(none)'} != {date};"
            " block skipped"
        )
        payload["regulatory"] = {}

    # 2026-12-27 A3：宽度六项以同花顺 Financial-API 池 + kpi_from_pools 为主源
    # （_breadth_source=ths_finance）；limit-up-statistics 与公开 dataapi 池只做对账；
    # 同花顺全失败时东财 kpi 才末位兜底并保留源标 eastmoney。
    kpi_block = payload.get("kpi") or {}
    if payload.get("ths_kpi"):
        for field, value in (payload["ths_kpi"] or {}).items():
            if value is not None:
                kpi_block[field] = value
        kpi_block.setdefault("date", date)
        kpi_block["_breadth_source"] = "ths_finance"
        payload["kpi"] = kpi_block
        try:
            stats = ths_finance.fetch_limit_up_statistics(date)
            if stats:
                rec = ths_finance.reconcile_kpi(payload["ths_kpi"], stats)
                payload["ths_kpi_reconcile"] = rec
                if not rec.get("consistent"):
                    detail = "; ".join(
                        f"{f}: kpi={rec[f].get('kpi')} statistics={rec[f].get('statistics')}"
                        for f in rec.get("diff_fields") or []
                        if isinstance(rec.get(f), dict)
                    )
                    payload["errors"].append(
                        "ths kpi reconcile diff: " + ",".join(rec.get("diff_fields") or [])
                        + (f" ({detail})" if detail else "")
                    )
        except Exception as exc:  # noqa: BLE001 - 对账失败不改主值
            payload["errors"].append(f"ths limit-up-statistics: {exc}")
        try:
            pub_zt = ths_finance.fetch_public_pool("zt", date)
            pub_zb = ths_finance.fetch_public_pool("zb", date)
            payload["ths_kpi_public_reconcile"] = {
                "limit_up": {"financial": payload["ths_kpi"].get("limit_up"), "public": len(pub_zt)},
                "zhaban": {"financial": payload["ths_kpi"].get("zhaban"), "public": len(pub_zb)},
                "source": "ths public dataapi",
            }
        except Exception as exc:  # noqa: BLE001
            payload["errors"].append(f"ths public pool reconcile: {exc}")
    else:
        try:
            em_kpi = eastmoney.kpi(date)
        except Exception as exc:  # noqa: BLE001 - a missing block, not a failed brief
            payload["errors"].append(f"eastmoney kpi: {exc}")
            em_kpi = {}
        if em_kpi:
            for field in ("limit_up", "limit_down", "zhaban", "seal_rate_pct", "lianban", "max_board"):
                if em_kpi.get(field) is not None:
                    kpi_block[field] = em_kpi[field]
            kpi_block.setdefault("date", date)
            kpi_block["_breadth_source"] = "eastmoney"
            payload["kpi"] = kpi_block

    # 「较昨日」那一行原来是源站卡片原文，六个数字换成东财之后它就与今日值对不上：
    # 11-27 印连板 24，同一行写「+15（昨 14）」，14+15=29。这里按东财把上一交易日
    # 的六个数字取回来，交给页面的 _panel_fix 重算。取不到就清空 sub、整行不印——
    # 宁可不印，不印对不上的。
    try:
        prev_date = _prev_trade_date(payload, date)
        em_prev = eastmoney.kpi(prev_date) if prev_date else {}
        frozen = _frozen_kpi(prev_date) if prev_date else {}
        payload["breadth_prev"] = {**(em_prev or {}), **frozen}
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"eastmoney kpi(prev): {exc}")
        payload["breadth_prev"] = {}

    # 2026-12-30：龙虎榜东财当日榜为主源（有席位买入占比与买卖前五明细），
    # 同花顺 Financial-API 不足 10 只时兜底，站点 lhb.html 最末。
    site_lhb = payload.get("lhb") or {}
    lhb_doc, lhb_src = _resolve_lhb(date, payload.get("errors"), site_lhb)
    lhb_changed = bool(lhb_src)
    if lhb_changed:
        payload["lhb_site"] = site_lhb
        payload["lhb"] = lhb_doc
        payload["lhb_source"] = lhb_src
    if lhb_changed:
        try:
            payload["concepts"] = attach_concepts(
                payload,
                fetch_missing=not args.no_fetch_concepts,
                save=args.save_concepts,
            )
        except Exception as exc:  # noqa: BLE001
            payload["errors"].append(f"concepts(lhb): {exc}")

    # 2026-12-27 C3：连板网 flows 缺失时改用同花顺凭证板块主力净额 Top5（只取当日），
    # 不再降东财、不拿资金净额顶替；凭证失败该块不出并写 errors。
    _resolve_ths_flows(payload)

    _attach_board_flow(payload, date)

    # 第三方复盘不再走 MCP：它要等站点 21:30 标 final 才给正文，而正文其实
    # 收盘后就写在当日页面上，上面 parse_day_review 已经按内容取过一遍了。
    # 两块页面都到齐了才能对账：个股净额表在 extra.flows，龙虎榜在 payload.lhb。
    _reconcile_flow_pct(payload)
    # 当日主线矩阵与板块资金落盘：明天判「连续几天净流出」「这条线是延续还是退潮」
    # 全靠它，缺一天就断一天，所以排在所有资金源补齐之后、出报之前。
    _save_market_history(payload, date)
    _save_zt_pool(payload, date)
    # 隔日回验（内部观察）：昨日早报筛下的题材，今天在涨停池里有没有放大。
    # 只落盘 data/theme_next_day 供内部回验，不进入读者版晚报页面。
    # 依赖刚写好的当日涨停池；失败只告警，不挡晚报。
    # --dump-model-input 是预演，不额外落盘这一份。
    if not args.dump_model_input:
        try:
            _theme_next_day(payload, date)
        except Exception as exc:  # noqa: BLE001
            payload.setdefault("errors", []).append(f"theme_next_day: {exc}")
            print(f"source failed: theme_next_day: {exc}", file=sys.stderr)

    # 2027-01-03：后排成员破位（is_laggard_broken）每日落盘，只观察，不进模型/页面/推送。
    # 当日 K 线还没到就不写（宁可不落，不拿旧数据充数）；失败只记错，不挡晚报。
    if not args.dump_model_input:
        try:
            _laggard = laggard_broken.save_day(date)
            if _laggard is None:
                print("  laggard_broken: 60日线缓存未覆盖当日，跳过落盘", file=sys.stderr)
            else:
                print(
                    f"  laggard_broken: 题材 {_laggard['themes_total']}，"
                    f"{_laggard['state_counts']}"
                )
        except Exception as exc:  # noqa: BLE001
            payload.setdefault("errors", []).append(f"laggard_broken: {exc}")
            print(f"source failed: laggard_broken: {exc}", file=sys.stderr)
    # 题材与新闻共振：盘面侧算连续强度，新闻侧回查候选池。
    # 独立成块，不占主线、活跃、补涨任何块的名额。取不到就少一块，不挡整份。
    try:
        # 同义表：自举（成员几乎完全重合）+ 显式（半导体/芯片 这类成员不重合的）。
        _alias_raw = theme_alias.combined_mapping(
            theme_alias.build_from_members(
                theme_alias.load_members(Path("data/concept_cache.json"))
            )
        )
        # concept_cache 已入库（2026-12-07 从 .gitignore 移除），CI 上应当读得到。
        # 读不到就是数据没带上，必须显式告警：自举归零后只剩显式表，
        # 共振的别名匹配基本等于没开，不能让它静默退化。
        _manual_n = len(theme_alias.MANUAL)
        if len(_alias_raw) <= _manual_n:
            print(
                f"  ::warning::resonance: 同义表仅 {len(_alias_raw)} 个题材名"
                f"（= 显式表 {_manual_n} 个），自举为空，检查 data/concept_cache.json"
            )
        # 2027-01-03：同义表与别名表同口径（theme_alias.normalize_mapping）——
        # 键必须是当前索引里的题材名，值不能是另一题材的正名，否则新闻提
        # 「汽车零部件」会被算成「汽车」的共振证据。索引读不到就不做这一步。
        _alias_index = theme_alias.load_index_names(Path("data/theme_index.json.gz.b64"))
        _alias = (
            theme_alias.normalize_mapping(_alias_raw, _alias_index)
            if _alias_index
            else _alias_raw
        )
        if not _alias_index:
            print("  ::warning::resonance: 题材索引读不到，同义表未做对齐去重")
        print(
            f"  resonance: 同义表 {len(_alias)} 个题材名"
            f"（对齐去重前 {len(_alias_raw)}）"
        )
        _overheat = _overheat_map(payload)
        _streaks = theme_streak.compute_streaks(
            theme_streak.load_history(HISTORY_DIR),
            members_doc=ths_members.load_members(),
            theme_map=ths_members.load_theme_map(),
            limit_up_pools=ths_members.load_limit_up_pools(),
            dedupe_map=ths_members.load_dedupe(),
            concept_merge=ths_members.load_concept_merge(),
            # 筹码质量（换手/封单/首封/开板/连板）只并列呈现，不参与判定
            limit_up_rows=ths_members.load_limit_up_rows(),
        )
        # 共振判定交给模型：代码只给盘面数字和召回后的标题，判不判、算不算由模型说。
        # 与早报的新闻评级是两套判断，这里不读也不写它的分数。
        # 模型不可用（没 key、超时、输出不合结构）就回落旧规则，整块照常出。
        _judge = None
        if not args.no_llm:
            try:
                _judge = resonance_judge.judge_resonance(
                    _streaks,
                    resonance.load_pool(Path("data/news_pool")),
                    date=_payload_date(payload),
                    conf=_load_ai_conf(Path(args.config)),
                    alias_map=_alias,
                    out_dir=Path("data/resonance_judge"),
                )
            except Exception as exc:  # noqa: BLE001 - 判定失败不该挡页面
                print(f"  resonance judge failed: {exc}", file=sys.stderr)
        payload["resonance"] = resonance.build_resonance(
            _streaks,
            Path("data/news_pool"),
            alias_map=_alias,
            overheat=_overheat,
            judge=_judge,
        )
        # 2026-12-18 审计 P2-21：英文源的相关新闻标题译成中文并括注原文。
        if not args.no_llm:
            try:
                n_zh = translate_foreign_news(payload, _load_ai_conf(Path(args.config)))
                if n_zh:
                    print(f"resonance: 英文标题译中文 {n_zh} 条", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001 - 翻译失败不挡页面
                print(f"resonance translate failed: {exc}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        payload.setdefault("errors", []).append(f"resonance: {exc}")

    _drop_account_tags(payload)
    # 今日早报的落盘与今日盘面对齐：交给模型写进归因，也供页面固定段使用。
    try:
        payload["morning_today"] = _morning_today(payload, date)
    except Exception as exc:  # noqa: BLE001 - 缺早报档案不该挡晚报
        payload.setdefault("errors", []).append(f"morning_today: {exc}")
        print(f"source failed: morning_today: {exc}", file=sys.stderr)

    for err in payload["errors"]:
        print(f"source failed: {err}", file=sys.stderr)

    if args.dump_model_input:
        print(json.dumps(build_model_input(payload), ensure_ascii=False, indent=2))
        return 0

    summary: Dict[str, Any] = {}
    trace_input: Dict[str, Any] = {}
    if not args.no_llm:
        summary = llm_read(
            payload,
            _load_ai_conf(Path(args.config)),
            page_base=args.base_url,
            out_input=trace_input,
        )

    page_url = f"{args.base_url.rstrip('/')}/{date}.html"
    # 页面要把「题材 → 逐只成员」写进 next-day-brief JSON 块给早报读。theme_watch
    # 只在 build_model_input 里算过一次，--no-llm 时根本不会算，所以这里落一份。
    if not payload.get("theme_watch"):
        payload["theme_watch"] = _theme_watch(payload)
    _fix_base_rate_stance(payload, summary)
    _drop_regulatory_focus(payload, summary)
    _drop_st_and_chasing_focus(payload, summary)
    _fill_focus_position(payload, summary)
    _unify_from_high(payload)
    _mark_theme_overflow(payload, summary)
    _drop_nonmember_focus(payload, summary)
    _ensure_top_mainline(payload, summary)
    _prune_focus_signal_names(payload, summary)
    _check_focus_contract(summary)
    _sanitize_focus_notes(payload, summary)
    _check_turnover_wording(payload, summary)
    _check_repeat_reasons(_payload_date(payload), summary)
    # 外溢票已移出原题材、信号补回的成员也已入池，此时再计「涨停（池未收录）」，
    # 只加到该股仍所属的题材家数上。
    _mark_missing_limit_ups(payload, summary)
    _normalize_board_tags(payload, summary)
    _sig_fixed = _ensure_focus_signal_subject(summary)
    if _sig_fixed:
        print(f"focus: signal 缺主语兜底补 {_sig_fixed} 处")
    # 信号点到的同题材龙头可能刚补回票池，再补一次位置；已有字段不覆盖。
    _fill_focus_position(payload, summary)
    _attach_fund_note(payload, summary)
    _save_verify_rows(payload, summary)
    _validate_headline(payload, summary, trace_input)
    # 输入用没用的核对底稿：整份输入、块级覆盖、外部因子命中。只存事实。
    _save_ai_trace(payload, summary, trace_input)
    _save_headline(date, summary)
    # 判断台账：先把上一交易日的三类回填（拿今天的涨停池与主线追踪去判它中没中），
    # 再落今天这一份。台账坏了只记一条 error，不挡出报——它是事后统计，不是产物。
    try:
        focus_ledger.verify(payload, date)
        focus_ledger.record(payload, date, summary)
        # 市值分档自动闭环：分档统计落盘，模型读统计决定下一交易日的排序权重。
        try:
            market_cap_loop.run_day(
                date,
                conf=_load_ai_conf(Path(args.config)) if not args.no_llm else None,
                use_model=not args.no_llm,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"source failed: market_cap_loop: {exc}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        payload.setdefault("errors", []).append(f"ledger: {exc}")
        # 上面那段统一打印在 ledger 之前，这里追加的永远看不到。
        # 台账静默失败过三个交易日（12-04 起），必须当场吐出来。
        print(f"source failed: ledger: {exc}", file=sys.stderr)
    # 昨日推荐兑现块：台账回填刚写完，立刻读出来交给页面。
    # 读不到（前一天没跑晚报、或今天没回填）就整块不印，日志里留一行。
    try:
        payload["prior_result"] = _prior_result(payload, date)
    except Exception as exc:  # noqa: BLE001
        payload.setdefault("errors", []).append(f"prior_result: {exc}")
        print(f"source failed: prior_result: {exc}", file=sys.stderr)
    if not args.no_llm and payload.get("prior_result"):
        try:
            prior_review.review_prior_result(
                payload,
                payload["prior_result"],
                conf=_load_ai_conf(Path(args.config)),
                out_dir=Path("data/prior_review"),
            )
        except Exception as exc:  # noqa: BLE001
            payload.setdefault("errors", []).append(f"prior_review: {exc}")
            print(f"prior review failed: {exc}", file=sys.stderr)
    # 今日人气榜：同花顺 + 东方财富两源自建，不依赖连板网（它那份要登录）。
    # 放在模型调用之后、渲染之前——它不进模型输入，取不到就少一块，不挡整份。
    try:
        payload["renqi"] = collect_renqi(date)
    except Exception as exc:  # noqa: BLE001
        payload.setdefault("errors", []).append(f"renqi: {exc}")
        payload["renqi"] = {}
    # 同一只票在全篇只能有一个当日涨跌幅：人气榜取数晚于主力净额表，
    # 所以统一放在人气榜之后、页面渲染之前。
    _unify_close_pct(payload)
    # 明日风险要在页面渲染之前定稿：页面比 Markdown 先渲染，两个产物读同一份
    # 校验过的文本，才不会一个印了、一个没印。
    payload["risk_text"] = _risk_text(payload, summary)
    html = render_html(payload, summary, page_url)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    day_path = out_dir / f"{date}.html"
    day_path.write_text(html, encoding="utf-8")
    # index.html is the same bytes rather than a redirect: WeChat opens the
    # link in a webview where an extra hop is one more thing to fail.
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    # len(html) 是字符数，不是文件大小：11-27 页面 56,421 B，日志写成 46,180 B。
    print(f"page: {day_path} ({len(html.encode('utf-8'))} B)")

    # 2026-12-24：次日早报关联个股要读「昨日/5日主力净额」，此前只写了读取端，
    # 没有任何落盘，导致 70/70 全空。盘后落一份全市场个股资金流。
    # 2026-12-29 夜：改两批 3000×2、单批独立重试，失败/部分失败写 errors 并留痕。
    try:
        _stock_flow_post_market(date, payload)
    except Exception as _exc:  # noqa: BLE001 - 不阻断出报
        print(f"stock_flow: WARNING 落盘失败 {type(_exc).__name__}: {_exc}")
    # 2026-12-31：盘后落一份概念/行业板块主力净额，供次日早报自算前日/前5日主力净额。
    try:
        _board_flow_post_market(date, payload)
    except Exception as _exc:  # noqa: BLE001 - 不阻断出报
        print(f"board_flow: WARNING 落盘失败 {type(_exc).__name__}: {_exc}")

    if args.no_push:
        print("push skipped (--no-push)")
        return 0

    hook = os.environ.get("HORIZON_WEBHOOK_URL", "").strip()
    if not hook:
        print("HORIZON_WEBHOOK_URL not set; push skipped", file=sys.stderr)
        return 0
    day = matrix.get("day") or {}
    # 总龙头 lives in the same 每日主线 block; when that block is a session
    # behind, the name belongs to the previous day and must not go out as today's.
    lead = "" if day.get("stale") else " ".join(
        x for x in [day.get("leader") or "", day.get("leader_badge") or ""] if x
    )
    top = [l for l in matrix.get("lines") or [] if l.get("today", 0) > 0][:3]
    headline = "、".join(f"{l['line']}{l['today']}" for l in top) or "无涨停线"
    # 与页面 header 同一串文字：微信标题和正文标题下的引导语对得上。
    #
    # 但 Server酱 的 title 只收 32 个字符，超出部分直接砍掉：完整写法
    # 「Kenny's Horizon 2026-11-20 盘后洞察晚报」是 33 个字符，被砍掉的正好是
    # 「晚报」的「报」。日期改写成「11月20日」省 4 个字符，落在 29，产品名
    # 一个字不动，也不会因为哪天改了文案又悄悄超限——超了就在日志里喊一声。
    stamp = _stamp(date)
    title = f"Kenny's Horizon {stamp} 盘后洞察晚报"
    if len(title) > 32:
        print(f"warning: title {len(title)} chars > 32, Server酱 will cut it", file=sys.stderr)
    note = (
        f"（{kpi.get('emotion_phase') or ''} 涨停{kpi.get('limit_up')} 跌停{kpi.get('limit_down')}"
        f" 封板率{kpi.get('seal_rate_pct')}%"
        + (f"｜主线 {headline}" if top else "")
        + (f"｜总龙头 {lead}" if lead else "")
        + "）"
    )
    # 研判与数字板块在同一次拼接里排序：顺序写死在 data_markdown 里，推文和
    # 页面才不会各排一套。
    desp = data_markdown(
        payload, _focus_markdown(summary, payload), read=summary, note=note
    )

    # 反哺硬前置：落盘三档题材与当日被引新闻，供次日早报定向核验（C1/C6）
    dump_focus_themes(date, summary, payload)
    # dissent 空着不报错、也不占版面，事后只能靠日志判断是「模型认为一致」
    # 还是「模型根本没拿到那份复盘」。两个长度一起打，一眼能分清。
    _lb = payload.get("lianban") or {}
    _dis = _dissent_view(summary.get("dissent"))
    print(
        f"read: third_party={len(_lb.get('ai_review') or '')} chars, "
        f"dissent_checks={len(_dis['checks'])} summary={len(_dis['summary'])} chars"
    )
    print(
        f"push: title={len(title)} chars / {len(title.encode('utf-8'))} bytes, "
        f"desp={len(desp)} chars"
    )
    ok = push_webhook(hook, title, desp, short=_card_short(summary, note))
    print(f"push: {'ok' if ok else 'failed'}")
    # The build step carries continue-on-error so a dead push cannot block the
    # page, and that tolerance also left every push failure invisible: the page
    # shipped, WeChat got nothing, and the run still went green. The marker is
    # what the workflow's last step reads to colour that run red — after the
    # page is already published, because the page is the deliverable.
    if not ok:
        try:
            Path(".push-failed").write_text(
                f"{date} {datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8"
            )
        except OSError as exc:  # noqa: BLE001 - a marker must not mask the real error
            print(f"push marker not written: {exc}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
