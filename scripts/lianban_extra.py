#!/usr/bin/env python3
"""The blocks lianban only renders, and the one thing it publishes for agents.

主线强度、主力资金动向、盘面较前值与外盘参考 exist only in the DOM of today.html —
there is no JSON for any of them — so they are read from a real browser. The
day's review (KPI, themes, and lianban's own write-up) is on the public MCP
endpoint, which is the site's stated machine route and needs no key.

Both halves are optional by construction: a browser that will not start, or an
MCP call that fails, costs its own section and nothing else.

    python scripts/lianban_extra.py --date 2026-11-19
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path
import time
import urllib.request
from datetime import date as _date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

# 仓库根置顶，供 src.processing 解析（直接 `python scripts/lianban_extra.py` 时脚本目录不是仓库根）。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.processing import turnover as turnover_source  # noqa: E402

try:  # httpx 由 workflow 装上；缺失时退回 urllib，不让整篇因为一个可选块崩掉
    import httpx
except ImportError:  # pragma: no cover - 只在依赖没装时走到
    httpx = None

TODAY_URL = "https://lianban.net/today.html"
LIVE_WB_URL = "https://lianban.net/live/wb.json"
LIVE_RNG_URL = "https://lianban.net/live/wbrng.json"
MARKET_URL = "https://lianban.net/market.html"
QX_URL = "https://lianban.net/qingxu.html"
MCP_URL = "https://lianban.net/mcp"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)

# #s-strength: <div class="stc"><div class="t"><span class="nm">芯片</span>
#   <span class="cg mono dn">-2.0%</span></div><div class="bar"><i style="width:100%"></i></div></div>
_STC_RE = re.compile(
    r'<div class="stc">.*?<span class="nm">(.*?)</span>.*?<span class="cg[^"]*">(.*?)</span>.*?'
    r'<div class="bar"><i style="width:(\d+)%"></i></div>',
    re.S,
)
# #zjf: <div class="zc"><div class="zh">板块流入</div>
#   <div class="zr"><b>融资融券</b><i class="up">+0.14%</i><em class="up">+44.34亿</em></div>...
_ZC_RE = re.compile(r'<div class="zc">(.*?)</div></div>', re.S)
# 外盘参考: <div class="ov-group"><span class="ov-label">亚太</span><div class="ov-items">
#   <details class="ov-item"><summary class="ov-main"><span class="ov-name" title="恒生指数">
#   <span aria-hidden="true">恒指</span>...</span><b class="ov-pct dn">-1.95%</b>
_OV_GROUP_RE = re.compile(
    r'<div class="ov-group"><span class="ov-label">(.*?)</span><div class="ov-items">(.*?)</div></div>',
    re.S,
)
_OV_ITEM_RE = re.compile(
    r'<span class="ov-name"[^>]*>.*?<span aria-hidden="true">(.*?)</span>.*?'
    r'<b class="ov-pct (up|dn)">(.*?)</b>',
    re.S,
)
# 盘面格子: <div class="c"><div class="l">涨停</div><div class="v mono">23</div>
#   <div class="ly">较前值 -18</div></div>   （“上涨/下跌”那格多一个 kpi-ad 类）
_PANEL_RE = re.compile(
    r'<div class="c(?: [^"]*)?"><div class="l"[^>]*>(.*?)</div>'
    r'<div class="v[^"]*"[^>]*>(.*?)</div>(?:<div class="ly"[^>]*>(.*?)</div>)?</div>',
    re.S,
)
# 分类指数条: <div class="idxc"><div class="n">上证</div><div class="v dn mono">-0.28%</div></div>
_IDXC_RE = re.compile(
    r'<div class="idxc"><div class="n">(.*?)</div><div class="v (up|dn)[^"]*">(.*?)</div></div>',
    re.S,
)
# 明日推演: 四个 .fst 格子 + 一段历史阶段分布
_FST_RE = re.compile(r'<div class="fst"><b>(.*?)</b><span>(.*?)</span></div>', re.S)
_FC_BASIS_RE = re.compile(r'<b>[^<]*明日推演</b><small>(.*?)</small>', re.S)
_FC_DIST_RE = re.compile(r'<span class="hl"[^>]*>(.*?)</span>', re.S)
# market.html 把 60 个交易日的宽度序列整段嵌在页面里，不需要浏览器
_MK_DATA_RE = re.compile(
    r'<script type="application/json" class="mk-data">(.*?)</script>', re.S
)
_ZH_RE = re.compile(r'<div class="zh">(.*?)</div>')
# 情绪页的表格全部服务端渲染，一次 GET 拿全。表头是唯一稳定的定位依据：按序号
# 取的话，站点往中间插一张表就整体错位，而且错得看不出来。
_TABLE_RE = re.compile(r"<table[^>]*>(.*?)</table>", re.S)
_TR_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL_RE = re.compile(r"<t([hd])[^>]*>(.*?)</t\1>", re.S)
# 题材健康度：<h4>最健康题材（…）</h4><div class="items">
#   <span class="item">银行 <b style="color:var(--up)">71.0%</b> <i>上升期 · 42只</i></span>…
_H4_ITEMS_RE = re.compile(r'<h4>(.*?)</h4>\s*<div class="items">(.*?)</div>', re.S)
_THEME_ITEM_RE = re.compile(
    r'<span class="item">(.*?)<b[^>]*>(.*?)</b>\s*<i>(.*?)</i></span>', re.S
)
# 当日主线卡: <div class="zxc"><div class="r1"><b>光刻机（胶）</b>
#   <span class="n mono zxn" data-m="zxm0" ...>涨停11家 ▾</span>
#   <span class="ld" data-stk="603030" data-nm="全筑股份">龙头 全筑股份<i class="mono">3连板</i></span>
#   </div><div class="rs">英伟达宣布…</div></div>
_ZXC_RE = re.compile(
    r'<div class="zxc"><div class="r1"><b>(.*?)</b>(.*?)</div><div class="rs">(.*?)</div>', re.S
)
# 逐只明细（点开「涨停11家 ▾」才显示的那块）:
#   <div id="zxm0" style="display:none"><div class="zmnote">…</div>
#   <div class="zmg"><i class="zmt">芯片 · 11家</i><div class="zms">
#   <span class="wc" data-stk="603030" data-nm="全筑股份"><b>全筑股份</b>
#   <em class="mono md">3连板</em><i class="wsub">光刻机</i></span>…</div></div></div>
_ZXM_RE = re.compile(
    r'<div id="(zxm\d+)"[^>]*>(.*?)(?=<div id="zxm|</div></div><div class="zmfoot"|$)', re.S
)
_ZMT_RE = re.compile(r'<i class="zmt">(.*?)</i>', re.S)
_ZMS_RE = re.compile(r'<div class="zms">(.*)', re.S)
_WC_RE = re.compile(
    r'<span class="wc" data-stk="(\d{6})" data-nm="([^"]*)">(.*?)</span>', re.S
)
# 板块行是 <div class="zr">，个股行多两个属性：<div class="zr" data-stk="688981"
# data-nm="中芯国际">。只匹配无属性写法会把个股流入/流出整块丢掉。
# 块末行的 </div> 会被切块边界吞掉，所以结束标签写成可选。
_ZR_RE = re.compile(
    r'<div class="zr"[^>]*><b>(.*?)</b><i class="[^"]*">(.*?)</i><em class="[^"]*">(.*?)</em>(?:</div>)?',
    re.S,
)


def _clean(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", raw)).strip()


def _prev_value(value: str, delta: str) -> str:
    """今日值 − 变化量 = 昨日值，单位只从今日值取。

    面板的 value 是 "28"、"5板"、"80%"，delta 是 "+5"、"+1板"、"+31.1点"：
    封板率的变化单位是「点」而今日值是「%」，所以单位不能跟着 delta 走。
    """
    vm = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    dm = re.search(r"[-+]?\d+(?:\.\d+)?", str(delta or ""))
    if not vm or not dm:
        return ""
    prev = float(vm.group(0)) - float(dm.group(0))
    unit = re.sub(r"[-+]?\d+(?:\.\d+)?", "", str(value)).strip()
    # 浮点减法会把 69.1 - 6.1 算成 62.99999999999999，int() 截断就印成「昨 62%」。
    # 整数档要四舍五入，不许截断。
    num = str(round(prev)) if abs(prev - round(prev)) < 1e-9 else f"{prev:.1f}"
    return f"{num}{unit}"


def pct_text(value: Any) -> str:
    """涨跌幅统一成一位小数；零附近不印「-0.0%」。

    板块涨跌幅算出来常常是 -0.04 这种，按 :+.1f 印就是「-0.0%」，读者会当成
    跌了。绝对值不到 0.05 一律写 0.0%，不带符号。
    """
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value or "")
    if abs(num) < 0.05:
        return "0.0%"
    return f"{num:+.1f}%"


def high_position(raw: Any, *, long: bool = True) -> str:
    """60 日高点位置：正值是突破，负值是距离。

    旧文案「新高 +6.8%」把一个动词写成了名词加数字，读者会读成「距新高还差 6.8%」，
    正好与事实相反。正值改写「高于前高 +6.8%」。

    「+0.0%」不是「高 0%」，是今天收在 60 日最高价上，写成「创 60 日新高」。
    ``long=False`` 给表格单元格用，列头已交代口径，格子里不留「距高点」前缀。
    """
    text = str(raw if raw is not None else "").strip()
    if not text:
        return ""
    sign = text[0] if text[0] in "+-" else ""
    try:
        num = float(text.rstrip("%"))
    except ValueError:
        num = None
    if num is not None:
        # 2026-12-18 审计 P2-14：距高点 ≥ -0.05%（含四舍五入后的 -0.0%）一律写「创 60 日新高」，
        # 全页不再出现「-0.0%」。
        if -0.05 <= num < 0.05:
            return "创 60 日新高"
        if sign == "+" or num > 0:
            return f"高于前高 {text}"
    return f"距高点 {text}" if long else text


def render(timeout_ms: int = 60000) -> str:
    """Load today.html in Chromium and return the settled DOM.

    Images, fonts and media are aborted: the two blocks are text, and on a
    runner the difference between a four-second load and a twenty-second one
    is the difference between a job that finishes and one that does not.
    """
    from playwright.sync_api import sync_playwright  # imported late: optional

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 1400, "height": 1200}, locale="zh-CN"
        )
        page = context.new_page()
        page.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ("image", "media", "font")
            else route.continue_(),
        )
        page.goto(TODAY_URL, wait_until="domcontentloaded", timeout=timeout_ms)
        # The page fills the two blocks after the fingerprint check clears.
        page.wait_for_selector("#s-strength .stc", timeout=timeout_ms)
        page.wait_for_selector("#zjf .zr", timeout=timeout_ms)
        html = page.content()
        browser.close()
    return html


DAY_URL = "https://lianban.net/days/{date}.html"

# 连板网的「今日信号面」：一条一个 .sgr，左边是彩色标签，右边是说明。说明在
# 页面里就已经被截断（以 … 结尾），抓下来就是读者看到的长度，没有更长的版本可取。
# 这块不是当日信号——站点按自己的指标对一段行情给结构判断，不定期更新。抓取只
# 负责取原文；哪天该不该出，由 post_market.py 的 _select_signals 决定。
_SIG_RE = re.compile(
    r'<div class="sgr">\s*<i class="wchip[^"]*">(.*?)</i>\s*<em>(.*?)</em>',
    re.S,
)

# ``.sgr`` 的 <em> 是列表里的省略版（结尾固定带「…」），全文在同页折叠的
# ``.topwarn`` 浮层里：<b> 是标题、<span> 是完整正文。默认 display:none，
# 但 page.content() 照样带出来，正则能读到。
_SIG_FULL_RE = re.compile(
    r'<div[^>]*class="topwarn[^"]*"[^>]*>\s*<b>(.*?)</b>\s*<span>(.*?)</span>',
    re.S,
)


def render_day(date: str, timeout_ms: int = 60000) -> str:
    """Load ``/days/<date>.html`` and return the settled DOM.

    The signals block (the site titles it 「今日信号面」) exists in no JSON feed
    — not in opendata, not in the MCP payload — and the page builds it after its
    fingerprint check, so a plain HTTP fetch returns the 6 KB shell with the
    block absent. Chromium is the only route to it.
    """
    from playwright.sync_api import sync_playwright  # imported late: optional

    url = DAY_URL.format(date=date)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 1400, "height": 1200}, locale="zh-CN"
        )
        page = context.new_page()
        page.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ("image", "media", "font")
            else route.continue_(),
        )
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        # state="attached"：这一块在页面上是折叠的（元素存在但不可见），
        # 等 visible 会一直等到超时。
        page.wait_for_selector(".aisig .sgr", state="attached", timeout=timeout_ms)
        html = page.content()
        browser.close()
    return html


def parse_signals(page: str) -> List[Dict[str, str]]:
    """``[{chip, text}]`` — the signal rows in the order the page prints them.

    ``chip`` keeps its emoji: it is the colour coding the site uses (🔴 risk /
    🔵 setup / ❄️ defence) and the only thing separating the three rows at a
    glance.
    """
    out: List[Dict[str, str]] = []
    # 先取折叠浮层里的全文；取不到再退回列表里的省略版，至少不丢这一块。
    for chip, text in _SIG_FULL_RE.findall(page):
        name, body = _clean(chip), _clean(text)
        if name and body:
            out.append({"chip": name, "text": body})
    if out:
        return out
    for chip, text in _SIG_RE.findall(page):
        name, body = _clean(chip), _clean(text)
        if name and body:
            out.append({"chip": name, "text": body})
    return out


def parse_strength(page: str) -> List[Dict[str, Any]]:
    """``[{name, pct, bar}]`` — bar is the relative width the site draws, 0-100."""
    out = []
    for name, pct, bar in _STC_RE.findall(page):
        out.append({"name": _clean(name), "pct": _clean(pct), "bar": int(bar)})
    return out


def parse_flows(page: str) -> Dict[str, List[Dict[str, str]]]:
    """``{"板块流入": [{name, pct, amount}], ...}`` in the order the page prints.

    页面 #zjf 下有四个块：板块流入、板块流出、个股流入、个股流出，每块八行。
    四组都取，顺序照页面，不在这里截断。
    """
    start = page.find('id="zjf"')
    if start < 0:
        return {}
    block = page[start : start + 12000]
    # 按标题切段，而不是按 <div class="zc">…</div></div> 匹配：后者会把每块最后
    # 一行的 </div> 当成块结束符，末行永远读不到（实测每组 8 行只出 7 行）。
    heads = [
        (m.start(), _clean(m.group(1)))
        for m in re.finditer(r'<div class="zh">(.*?)</div>', block)
    ]
    out: Dict[str, List[Dict[str, str]]] = {}
    for idx, (pos, label) in enumerate(heads):
        if idx + 1 < len(heads):
            end = heads[idx + 1][0]
        else:
            tail = block[pos:]
            m = re.search(r"</div></div>", tail)
            end = pos + (m.end() if m else len(tail))
        seg = block[pos:end]
        rows = [
            {"name": _clean(n), "pct": _clean(p), "amount": _clean(a)}
            for n, p, a in _ZR_RE.findall(seg)
        ]
        if rows and label:
            out[label] = rows
    return out


def _live_json(url: str, timeout: float = 20.0) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Referer": "https://lianban.net/live.html",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return json.loads(body.decode("utf-8", "replace"))


def fetch_board_flow(timeout: float = 20.0) -> Dict[str, Any]:
    """连板网 live.html 的行业/概念资金全量表。

    页面自己读 /live/wb.json（当日行业/概念、涨幅、主力净额、成交额、领涨股、涨停数、
    尾盘Δ）和 /live/wbrng.json（近 3/5/10 日的前值累计）。这里直接读同一对公开 JSON，
    不启动浏览器、不逐板块请求；近 N 日按页面的 rngv 口径计算：今日净额 + 前 N-1 日累计。
    """
    wb = _live_json(LIVE_WB_URL, timeout=timeout)
    if not isinstance(wb, dict) or not wb.get("d"):
        raise ValueError("live wb.json missing date")
    try:
        rng_doc = _live_json(LIVE_RNG_URL, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 少了多日字段，当日表仍可用
        rng_doc = {}
        rng_error = f"{type(exc).__name__}: {exc}"
    else:
        rng_error = ""
    rng = rng_doc if isinstance(rng_doc, dict) else {}

    def _num(value: Any) -> Optional[float]:
        return float(value) if isinstance(value, (int, float)) else None

    def _row(raw: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(raw, (list, tuple)) or len(raw) < 4:
            return None
        code = str(raw[0] or "")
        name = str(raw[1] or "")
        if not code or not name:
            return None
        net = _num(raw[3])

        def _rngv(n: int) -> Optional[float]:
            if not rng or str(n) not in rng:
                return None
            bucket = rng.get(str(n))
            if not isinstance(bucket, dict) or code not in bucket:
                # wbrng 只给有前值的板块；缺基数不是 0，按 null 处理（2026-12-16 修正：
                # 原按页面 rngv 把缺基数当 0，62 行缺至少一档、28 行出现 net==3日==5日==10日）
                return None
            try:
                base = float(bucket.get(code))
            except (TypeError, ValueError):
                return None
            return round(net + base, 2) if net is not None else None

        return {
            "id": code,
            "name": name,
            "pct": _num(raw[2]),
            "net": net,
            "turnover": _num(raw[4]) if len(raw) > 4 else None,
            "leader": str(raw[5] or "") if len(raw) > 5 else "",
            "leader_code": str(raw[6] or "") if len(raw) > 6 else "",
            "leader_pct": None,
            "limit_up": raw[8] if len(raw) > 8 else None,
            "tail_delta": _num(raw[9]) if len(raw) > 9 else None,
            "net_3d": _rngv(3),
            "net_5d": _rngv(5),
            "net_10d": _rngv(10),
        }

    sec = wb.get("sec") or {}
    industry = [r for r in (_row(x) for x in (sec.get("ind") or [])) if r]
    concept = [r for r in (_row(x) for x in (sec.get("cpt") or [])) if r]
    all_rows = industry + concept
    missing: List[str] = []
    if not rng:
        missing.extend(["net_3d", "net_5d", "net_10d"])
    if not any(r.get("tail_delta") is not None for r in all_rows):
        missing.append("tail_delta")
    if not any(r.get("limit_up") is not None for r in all_rows):
        missing.append("limit_up")
    t = str(wb.get("t") or "")
    now = datetime.now(timezone(timedelta(hours=8)))
    return {
        "source": "lianban",
        "fallback_level": 0,
        "date": str(wb.get("d") or ""),
        "as_of": f"{wb.get('d')} {t}".strip(),
        "captured_at": now.strftime("%Y-%m-%d %H:%M"),
        "status": "closed" if t >= "15:00" else "intraday",
        "rngn": wb.get("rngn") or [],
        "industry": industry,
        "concept": concept,
        "missing_fields": missing,
        "rng_error": rng_error,
    }


_EM_ULIST = "https://push2.eastmoney.com/api/qt/ulist.np/get"
_EM_KLINE = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
# 东财 ulist：f3 是涨跌幅×100，f12 是代码（不含市场号）
_EM_ASIA = (("恒指", "100.HSI"), ("恒科", "124.HSTECH"), ("日经", "100.N225"), ("韩国", "100.KS11"))
# 重跑历史那天走 K 线，台湾也一起取；东财若没有 100.TWII 就只是少这一个指数，
# 因为 K 线是逐个代码请求，不会连坐其他四个。
_EM_ASIA_HIST = _EM_ASIA + (("台湾加权", "100.TWII"),)
# 台交所周报端点：o 开盘、y 昨收、z 最新（收盘后即收盘价）。东财的实时端在部分
# 网络环境取不到台湾，所以实时这条路以台交所为准。
_TWSE = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
_SINA_HQ = "https://hq.sinajs.cn/list="
_SINA_US = (("道指", "gb_dji"), ("标普", "gb_inx"), ("纳综", "gb_ixic"))
# 新浪国际指数实时：代码 →（涨跌幅字段下标，日期字段下标）。
# 2026-12-16 东财断连时雅虎也 429，亚太四个市场靠这一路补全。
_SINA_ASIA = {
    "恒指": ("rt_hkHSI", 8, 17),
    "恒科": ("rt_hkHSTECH", 8, 17),
    "日经": ("b_NKY", 3, 6),
    "韩国": ("b_KOSPI", 3, 6),
}
# hf_ 是外盘期货连续：0 最新、6 报价时间（北京时间）、7 昨收，涨跌幅自己算。
# 道指期与另外两只同口径；2026-11-25 之前没接，外盘那一行因此缺了道指的期货面。
_SINA_FUT = (("纳指期", "hf_NQ"), ("标普期", "hf_ES"), ("道指期", "hf_YM"))
# 台交所那一路偶尔整段不回（2026-11-20、11-25 各掉过一次），多问一次比少一格便宜。
TWSE_ATTEMPTS = 2
TWSE_RETRY_SECONDS = 3.0


def _overseas_get(url: str, headers: Optional[Dict[str, str]] = None, timeout: float = 20.0) -> str:
    """东财会掐掉 urllib 的默认指纹（RemoteDisconnected），httpx 才放行。

    workflow 里装了 httpx；万一环境里没有，退回 urllib 尽力取一次。取不到由
    调用方按「宁缺不错」处理，不让整篇因为一个可选块崩掉。
    """
    hdrs = headers or {"User-Agent": UA}
    if httpx is not None:
        # follow_redirects：2026-12-10 push2 把亚太四个指数整体 302 到 push2delay，
        # 不跟就直接空手回来，亚太只剩台湾一格。
        last_exc = None
        for _attempt in range(2):
            try:
                with httpx.Client(
                    timeout=timeout, headers=hdrs, follow_redirects=True
                ) as client:
                    resp = client.get(url)
                    resp.raise_for_status()
                    return resp.text
            except Exception as exc:  # noqa: BLE001 - 5xx 先重试一次再降级
                last_exc = exc
        raise last_exc
    request = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
    except OSError as exc:  # HTTPError/URLError 都是 OSError 子类
        # 同 path 换域即可，参数一个不用改；只跟一次，避免环回。
        code = getattr(exc, "code", None)
        loc = ""
        headers_obj = getattr(exc, "headers", None)
        if headers_obj is not None:
            loc = headers_obj.get("Location") or ""
        if code not in (301, 302, 303, 307, 308) or not loc:
            raise
        if loc.startswith("//"):
            loc = "https:" + loc
        elif loc.startswith("/"):
            loc = "https://push2.eastmoney.com" + loc
        with urllib.request.urlopen(
            urllib.request.Request(loc, headers=hdrs), timeout=timeout
        ) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def _pct(value: float) -> str:
    return f"{value:+.2f}%"


def _twse_asia() -> Optional[Dict[str, Any]]:
    """台湾加权当日的涨跌幅。

    台交所只回裸 UA：请求带上别站的 Referer 会被判无效、返回空 body，所以这里
    不能复用东财或新浪的请求头。盘中 z 是最新成交，收盘后就是收盘价；集合竞价
    前 z 可能还是 ``-``，那就不给这一项，宁缺不错。

    这个端点偶尔整段不回（2026-11-20、11-25 各掉过一次），取不到就再问一次：
    它没有限流，多问一次的成本远低于整格消失。
    """
    for attempt in range(1, TWSE_ATTEMPTS + 1):
        try:
            raw = _overseas_get(
                f"{_TWSE}?ex_ch=tse_t00.tw&json=1&delay=0",
                headers={"User-Agent": UA},
            )
        except Exception as exc:  # noqa: BLE001 - 少一个指数不该拖垮整块
            print(
                f"overseas(twse) failed ({attempt}/{TWSE_ATTEMPTS}): {exc}",
                file=sys.stderr,
            )
            if attempt < TWSE_ATTEMPTS:
                time.sleep(TWSE_RETRY_SECONDS)
            continue
        try:
            payload = json.loads(raw.strip())
        except Exception as exc:  # noqa: BLE001 - 回了一坨非 JSON，值得再问一次
            print(
                f"overseas(twse) bad body ({attempt}/{TWSE_ATTEMPTS}): {exc}",
                file=sys.stderr,
            )
            if attempt < TWSE_ATTEMPTS:
                time.sleep(TWSE_RETRY_SECONDS)
            continue
        row = ((payload.get("msgArray") or [{}])[0]) or {}
        try:
            prev = float(str(row.get("y") or "").strip())
            last = float(str(row.get("z") or "").strip())
        except ValueError:
            # 集合竞价前 z 是 "-"：那不是网络失败，再问也是空，直接放弃这一格。
            return None
        if prev <= 0 or last <= 0:
            return None
        value = (last / prev - 1) * 100
        return {"name": "台湾加权", "pct": _pct(value), "up": value >= 0}
    return None


def _em_single_pct(secid: str) -> Optional[float]:
    """单只指数的涨跌幅，批量接口少回一行时的补取。

    走的是同一个 ulist 端点、同一个 ``f3`` 字段，只是把 ``secids`` 收成一个——
    不换 ``stock/get``：那条路没在跑这套脚本的机器上验证过，换接口等于再引入一个
    未知数，而 ulist 这一路 2026-11-25 是通的（批量回了恒指、恒科、日经三行）。
    ``f3`` 是 "-" 就认这一格没有，不拿别的字段硬凑——宁缺不错。
    """
    for attempt in (1, 2):
        try:
            raw = _overseas_get(
                f"{_EM_ULIST}?fields=f2,f3,f12,f13,f14&secids={secid}",
                headers={"User-Agent": UA},
            )
            diff = (json.loads(raw).get("data") or {}).get("diff") or []
            if not diff:
                return None
            value = diff[0].get("f3")
            if value in (None, "-", ""):
                return None
            return float(value) / 100
        except Exception as exc:  # noqa: BLE001 - 少一个指数不该拖垮整块
            print(f"overseas({secid}) failed ({attempt}/2): {exc}", file=sys.stderr)
            if attempt == 1:
                time.sleep(0.5)
    return None


def _asia_on(date: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """按目标日期取亚太五个指数（含台湾加权）的收盘涨跌幅。

    重跑历史日期时实时接口对不上：那天早收盘了，ulist 返回的 f3 是空的，整组
    被过滤掉，页面上就只剩美股。这里改走 K 线，beg=end=当天，只取 f51（日期）
    与 f59（涨跌幅）。拿不到那天的就跳过，宁缺不错。

    返回 ``(items, missing)``：``missing`` 是没拿到 K 线的市场。

    **它不是休市的证据**。休市与否由早报判（报价日期），结论落在
    ``data/asia_closed/<日期>.json``，调用方读它。
    """
    day = date.replace("-", "")
    items: List[Dict[str, Any]] = []
    missing: List[str] = []
    for name, secid in _EM_ASIA_HIST:
        query = urlencode(
            {
                "secid": secid,
                "klt": 101,
                "fqt": 1,
                "beg": day,
                "end": day,
                "fields1": "f1,f2,f3",
                "fields2": "f51,f59",
            }
        )
        try:
            raw = _overseas_get(
                f"{_EM_KLINE}?{query}",
                headers={"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"},
            )
            klines = (json.loads(raw).get("data") or {}).get("klines") or []
        except Exception as exc:  # noqa: BLE001 - 少一个指数不该拖垮整块
            print(f"overseas({name}@{date}) failed: {exc}", file=sys.stderr)
            missing.append(name)
            continue
        if not klines:
            missing.append(name)
            continue
        parts = str(klines[-1]).split(",")
        if len(parts) < 2:
            missing.append(name)
            continue
        if not parts[0].startswith(date):
            missing.append(name)
            continue
        try:
            value = float(parts[1])
        except ValueError:
            missing.append(name)
            continue
        items.append({"name": name, "pct": _pct(value), "up": value >= 0})
    return items, missing


def _sina_pct(code: str, pct_idx: int, date_idx: int) -> Optional[float]:
    """新浪国际指数实时涨跌幅（%）；报价日期不是今天就不要（休市日不报旧值）。"""
    req = urllib.request.Request(
        _SINA_HQ + code,
        headers={"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        body = resp.read().decode("gbk", "replace")
    match = re.search(r'hq_str_' + re.escape(code) + r'="([^"]*)"', body)
    if not match or not match.group(1):
        return None
    parts = match.group(1).split(",")
    if len(parts) <= max(pct_idx, date_idx):
        return None
    day = parts[date_idx].strip().replace("/", "-")
    if day != datetime.now().strftime("%Y-%m-%d"):
        return None
    return float(parts[pct_idx])


def _asia_kline_live(missing: List[str]) -> List[Dict[str, Any]]:
    """实时出报兜底 1：东财 ulist 断连时改走东财 push2his K 线（不同域名）。

    只认当天日期那一根，拿不到那天的跳过。2026-12-16 push2 ulist 批量与
    逐只补取都断连，push2his 这一路当天可取全五个市场。
    """
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        rows, _ = _asia_on(today)
    except Exception as exc:  # noqa: BLE001
        print(f"overseas(kline fallback) failed: {exc}", file=sys.stderr)
        return []
    want = set(missing)
    return [x for x in rows if x["name"] in want]


def _asia_sina(missing: List[str]) -> List[Dict[str, Any]]:
    """实时出报兜底 2：亚太四个市场改走新浪国际指数实时（日期不是今天的不取）。"""
    items: List[Dict[str, Any]] = []
    for name in missing:
        cfg = _SINA_ASIA.get(name)
        if not cfg:
            continue
        code, pct_idx, date_idx = cfg
        try:
            pct = _sina_pct(code, pct_idx, date_idx)
        except Exception as exc:  # noqa: BLE001
            print(f"overseas(sina {code}) failed: {exc}", file=sys.stderr)
            continue
        if pct is None:
            continue
        items.append({"name": name, "pct": _pct(pct), "up": pct >= 0})
    if items:
        print(
            "overseas(asia): 新浪补上 " + "、".join(x["name"] for x in items),
            file=sys.stderr,
        )
    return items


# 雅虎财经的亚太指数代码：东财整条断掉时的第三级兜底。GitHub Actions 是海外
# 出口，东财与新浪的 CDN 会断（2026-12-03 五个市场全断），雅虎通常能通。
_YAHOO_ASIA = {
    "恒指": "^HSI",
    # 恒科没有可用的雅虎代码（^HSTECH 返回 404），不配——宁可缺一格。
    "日经": "^N225",
    "韩国": "^KS11",
    "台湾加权": "^TWII",
}


def _yahoo_pct(symbol: str) -> Optional[float]:
    """雅虎 chart 接口：用现价与前收算涨跌幅，与东财的指数涨跌幅同口径。"""
    doc = None
    last_exc: Optional[Exception] = None
    for host in ("query1", "query2"):
        url = (
            f"https://{host}.finance.yahoo.com/v8/finance/chart/"
            + symbol
            + "?interval=1d&range=5d"
        )
        req = urllib.request.Request(
            url, headers={"User-Agent": UA, "Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                doc = json.loads(resp.read().decode("utf-8", "replace"))
            break
        except Exception as exc:  # noqa: BLE001 - query1 限流就换 query2
            last_exc = exc
    if doc is None:
        raise last_exc or RuntimeError("yahoo empty")
    result = ((doc.get("chart") or {}).get("result") or [{}])[0] or {}
    meta = result.get("meta") or {}
    # chartPreviousClose 在 range=5d 里是窗口前一天的收盘（韩国算出来 +17%），
    # 只能拿序列里最后两根收盘价算当日涨跌。
    quote_row = ((result.get("indicators") or {}).get("quote") or [{}])[0] or {}
    closes = [c for c in (quote_row.get("close") or []) if c is not None]
    if len(closes) >= 2 and closes[-2]:
        return (float(closes[-1]) / float(closes[-2]) - 1.0) * 100.0
    price = meta.get("regularMarketPrice")
    prev = meta.get("previousClose")
    if price is None or not prev:
        return None
    return (float(price) / float(prev) - 1.0) * 100.0


def _asia_yahoo(missing: List[str]) -> List[Dict[str, Any]]:
    """东财取不到的亚太市场改用雅虎补；补不到的仍旧缺失。"""
    items: List[Dict[str, Any]] = []
    for name in missing:
        symbol = _YAHOO_ASIA.get(name)
        if not symbol:
            continue
        try:
            pct = _yahoo_pct(symbol)
        except Exception as exc:  # noqa: BLE001 - 补不上就少一格
            print(f"overseas(yahoo {symbol}) failed: {exc}", file=sys.stderr)
            continue
        if pct is None:
            continue
        items.append({"name": name, "pct": _pct(pct), "up": pct >= 0})
    if items:
        print(
            "overseas(asia): 东财缺 "
            + "、".join(missing)
            + "，雅虎补上 "
            + "、".join(x["name"] for x in items),
            file=sys.stderr,
        )
    return items


def fetch_overseas(date: str = "") -> List[Dict[str, Any]]:
    """外盘参考：亚太走东财（台湾走台交所），前夜美股与期指走新浪 hq。

    原先是解析连板网当天页面的 DOM，但连板网报价更新滞后，
    晚报 21:40 出稿时可能还是下午的旧值；页面一改版整块还会直接丢失。东财与新浪
    都是稳定接口，也不占连板网的浏览配额。取不到就返回空，宁缺不错。

    传了 date（重跑历史某天）就按那天的收盘取亚太——实时接口在休市日拿不到
    数值；没传就取实时。美股与期指没有按日期的历史接口，始终是跑的时候的最新值。
    """
    groups: List[Dict[str, Any]] = []

    if date:
        try:
            items, missing = _asia_on(date)
            note = ""
            if missing:
                filled = _asia_yahoo(missing)
                if filled:
                    items = items + filled
                    got = {x["name"] for x in filled}
                    missing = [n for n in missing if n not in got]
            # 休市与否不在这里判：晚报手上只有 K 线，缺一格分不清是休市
            # 还是接口断了。判断在早报——它 09:30 拿到的是各市场的
            # 报价日期，那是凭据，结论落在 data/asia_closed/<日期>.json。
            #
            # 读不到（早报没跑、早报自己失败）就一个字不说。
            shut = _closed_from_morning(date)
            if shut:
                note = "、".join(
                    x for x in (
                        _asia_closed_line(n, date)
                        for n in missing
                        if _market_of(n) in shut
                    ) if x
                )
                missing = [n for n in missing if _market_of(n) not in shut]
            if missing:
                print(
                    f"overseas(asia) {date}: {'、'.join(missing)} missing (fetch"
                    " failed, not a holiday); not printed as closed",
                    file=sys.stderr,
                )
            if items:
                group: Dict[str, Any] = {"label": "亚太", "items": items}
                if note:
                    group["note"] = note
                groups.append(group)
            elif note:
                # 一个数都没有，但有休市凭据：整组只剩一句原因。
                groups.append({"label": "亚太", "items": [], "note": note})
        except Exception as exc:  # noqa: BLE001 - 少一块也不该拖垮整篇
            print(f"overseas(asia) failed: {exc}", file=sys.stderr)
        return groups + _us_overseas(date)

    items: List[Dict[str, Any]] = []
    by_code: Dict[str, Dict[str, Any]] = {}
    try:
        secids = ",".join(code for _, code in _EM_ASIA)
        raw = _overseas_get(f"{_EM_ULIST}?fields=f2,f3,f12,f13,f14&secids={secids}")
        diff = (json.loads(raw).get("data") or {}).get("diff") or []
        by_code = {str(row.get("f12")): row for row in diff}
    except Exception as exc:  # noqa: BLE001 - 整批断了就逐只补，别让亚太整块消失
        print(f"overseas(asia) failed: {exc}", file=sys.stderr)
    for name, code in _EM_ASIA:
        row = by_code.get(code.split(".", 1)[1])
        value: Optional[float] = None
        if row and row.get("f3") not in (None, "-", ""):
            try:
                value = float(row["f3"]) / 100
            except (TypeError, ValueError):
                value = None
        if value is None:
            # 批量偶尔少回一行：2026-11-25 韩国 KOSPI -6.16% 就这样整格丢掉了。
            value = _em_single_pct(code)
        if value is None:
            continue
        items.append({"name": name, "pct": _pct(value), "up": value >= 0})
    # 台湾单独取：东财这一路断了，台交所那一路照样该给出这一格。
    taiwan = _twse_asia()
    if taiwan:
        items.append(taiwan)
    # 实时出报这条路上东财断连时的兜底：2026-12-16 东财批量与逐只补取都掉线，
    # 雅虎只在重跑历史那条分支接过，实时只剩台交所的台湾一格；这里补上同一套。
    missing = [name for name, _ in _EM_ASIA if name not in {x["name"] for x in items}]
    if missing:
        filled = _asia_kline_live(missing)
        items.extend(filled)
        got = {x["name"] for x in filled}
        missing = [n for n in missing if n not in got]
    if missing:
        filled = _asia_sina(missing)
        items.extend(filled)
        got = {x["name"] for x in filled}
        missing = [n for n in missing if n not in got]
    if missing:
        items.extend(_asia_yahoo(missing))
    order = [n for n, _ in _EM_ASIA] + ["台湾加权"]
    items.sort(
        key=lambda x: order.index(x["name"]) if x["name"] in order else len(order)
    )
    if items:
        groups.append({"label": "亚太", "items": items})

    return groups + _us_overseas(date)


def _closed_from_morning(date: str) -> set:
    """早报落下的休市市场代码集合；没有就返回空集。

    ``data/asia_closed/<日期>.json`` 由 ``src.processing.asia_open._save_closed``
    写：早报 09:30 拿到的是各市场的报价日期，停在昨天就是没开市，那是凭据。

    晚报手上只有 K 线，K 线缺失分不清休市与接口断了。同一件事不该有两套
    判断，所以判在早报、晚报只读。

    读不到、读坏了都返回空集——那表示「不知道」，晚报就什么都不说。
    空列表是有效结果，表示当天五个市场都开市——那时缺数就只能是
    取数失败。
    """
    try:
        path = Path("data") / "asia_closed" / f"{date}.json"
        if not path.exists():
            return set()
        doc = json.loads(path.read_text(encoding="utf-8"))
        return {str(x).upper() for x in (doc.get("closed") or [])}
    except Exception:  # noqa: BLE001 - 旁证读不到不影响取数
        return set()


def _market_of(name: str) -> str:
    """「韩国」「台湾加权」→ ``KR`` / ``TW``；认不出返回空串。"""
    try:
        from src.processing import market_calendar as cal

        return cal.market_of(name)
    except Exception:  # noqa: BLE001 - 单独跑本模块时没有 src 包
        return ""

def _asia_closed_line(name: str, date: str) -> str:
    """「日经 因勤劳感谢日休市」；查不到原因时「日经 今日休市」。

    只在调用方已经确认这天休市时才调——凭据来自早报的报价日期，
    落在 ``data/asia_closed/<日期>.json``，不是这里判的。所以这里不再分「有无凭据」。

    日历表与早报共用一份（``src.processing.market_calendar``）。表里没有
    这天（韩国 KR、台湾 TW 目前都是空表）就只说「今日休市」，不编节日名。
    """
    try:
        from src.processing import market_calendar as cal

        return cal.closed_line(name, date)
    except Exception:  # noqa: BLE001 - 拿不到表就只说休市
        return f"{name} 今日休市"


# 昨夜美股休市时，前一交易日的涨跌对今晚的读者没有增量信息：那是隔了一个
# 假期的旧值，印出来还得让读者自己换算日期。只报原因、不报数——与早报
# overnight_closed 同一条口径。节假日表在早报那边按规则算，不维护年表。
try:  # 单独跑本模块时没有 src 包，退回原行为（照常打印数据）
    from src.processing.overnight import _us_holiday as _us_holiday_table
except Exception as _exc:  # noqa: BLE001
    # 不静默：拿不到节假日表就等于这条判断没生效，日志里要能看见。
    print(f"overseas: holiday table unavailable: {_exc}", file=sys.stderr)
    _us_holiday_table = None  # type: ignore[assignment]


def _expected_us_close(today: str = "") -> str:
    """晚报出稿时，最近一次美股收盘应落在哪个北京日期。

    美东一个交易日收盘在次日凌晨 05:00（北京），所以周二到周六的晚报看到的
    就是当天早上那次收盘；周一没有新的收盘，最近一次落在上周六早上。
    """
    try:
        day = (
            datetime.strptime(today[:10], "%Y-%m-%d").date()
            if today
            else datetime.now().date()
        )
    except (ValueError, TypeError):
        return ""
    weekday = day.weekday()  # 0=周一
    back = 2 if weekday == 0 else (1 if weekday == 6 else 0)
    return (day - timedelta(days=back)).strftime("%Y-%m-%d")


def _us_holiday_note(
    today: str = "", quote_date: str = "", now: Optional[_date] = None
) -> str:
    """昨夜美股没开市时返回一行原因，否则空串。

    判据是**报价日期**，不是日历：新浪 gb_ 的 [3] 是报价时间（北京），正常
    交易日里它应当等于 _expected_us_close()。对不上就说明前一交易日没有收盘。
    这样两种情形都不会误判——晚报在美股开盘后（22:30 之后）跑时报价就是当天
    实时值，日期对得上，照常打印；而临时休市（国葬、飓风）不在节假日表里，
    也照样能判出来，只是说「休市」不给原因，不编一个。
    """
    expected = _expected_us_close(today)
    if not expected or not quote_date or quote_date == expected:
        return ""
    # 重跑历史某天时，报价仍是跑的那一刻的值，日期必然对不上——那不是休市，
    # 只是新浪没有按日期的历史接口。只有「就是今天」才下休市结论。
    try:
        day = (
            datetime.strptime(today[:10], "%Y-%m-%d").date()
            if today
            else datetime.now().date()
        )
    except (ValueError, TypeError):
        return ""
    if day != (now or datetime.now().date()):
        return ""
    # 措辞跟着「该看哪一天」走：周二到周六看昨夜，周一看上一交易日（上周五）——
    # 周日的夜里本来就不开市，说「昨夜休市」是句废话。
    weekday = day.weekday()
    ref = day - timedelta(days=3 if weekday == 0 else 1)
    prefix = "美股上一交易日" if weekday == 0 else "昨夜美股"
    reason = ""
    if _us_holiday_table is not None:
        try:
            reason = str((_us_holiday_table(ref) or {}).get("zh") or "").strip()
        except Exception:  # noqa: BLE001 - 查表失败就只说休市
            reason = ""
    return f"{prefix}因{reason}休市" if reason else f"{prefix}休市"


def _us_overseas(today: str = "") -> List[Dict[str, Any]]:
    """前夜美股与今日期指：新浪 hq 的实时值。

    昨夜休市（感恩节这类）时不印那三个旧数，只给一行原因：隔了一个假期的
    涨跌对今晚没有增量信息，读者也不该自己去做日期换算。

    这两组时点差一整个交易日：道指／标普／纳综是上一交易日的收盘，期指是出稿
    那一刻的实时盘。所以拆成两组返回，期指那组连报价时间一起写进标签
    （「今日期指目前涨跌（18:30）」）——混在一行，读者会把今天的期指跌幅当成
    隔夜美股。新浪没有按日期查历史的接口，重跑历史某天时这两组仍是当下值。
    """
    try:
        codes = [c for _, c in _SINA_US] + [c for _, c in _SINA_FUT]
        raw = _overseas_get(
            _SINA_HQ + ",".join(codes),
            headers={"Referer": "https://finance.sina.com.cn", "User-Agent": UA},
        )
        rows = dict(re.findall(r'var hq_str_(\w+)="([^"]*)";', raw))
        cash: List[Dict[str, Any]] = []
        # [3] 是报价时间（北京时间）；取最新那一只的日期，用来判断昨夜有没有收盘。
        quote_date = ""
        for name, code in _SINA_US:
            parts = (rows.get(code) or "").split(",")
            if len(parts) < 3 or not parts[2]:
                continue
            value = float(parts[2])
            cash.append({"name": name, "pct": _pct(value), "up": value >= 0})
            when = parts[3] if len(parts) > 3 else ""
            if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", when or ""):
                quote_date = max(quote_date, when[:10])
        fut: List[Dict[str, Any]] = []
        stamp = ""
        for name, code in _SINA_FUT:
            parts = (rows.get(code) or "").split(",")
            if len(parts) < 8:
                continue
            try:
                last, prev = float(parts[0]), float(parts[7])
            except ValueError:
                continue
            if prev <= 0:
                continue
            value = (last / prev - 1) * 100
            fut.append({"name": name, "pct": _pct(value), "up": value >= 0})
            # 6 是报价时间（北京时间 HH:MM:SS）；三只取最新的那一只写进标签。
            shown = parts[6] if len(parts) > 6 else ""
            if re.fullmatch(r"\d{2}:\d{2}:\d{2}", shown or ""):
                stamp = max(stamp, shown)
        groups: List[Dict[str, Any]] = []
        note = _us_holiday_note(today, quote_date)
        if note:
            groups.append({"label": "美股", "items": [], "note": note})
        elif cash:
            groups.append({"label": "美股", "items": cash})
        if fut:
            # 标签直接写成最终显示名并带上报价时间：post_market 那边的推送渲染只
            # 认得「亚太／美股」两个短名，其余原样输出，所以时点必须在这里写死。
            shown = f"今日期指目前涨跌（{stamp[:5]}）" if stamp else "今日期指目前涨跌"
            groups.append({"label": shown, "items": fut})
        return groups
    except Exception as exc:  # noqa: BLE001
        print(f"overseas(us) failed: {exc}", file=sys.stderr)
    return []


def parse_panel(page: str) -> List[Dict[str, str]]:
    """``[{label, value, sub}]`` for the KPI strip, in page order.

    The value is de-spaced ("3 板" -> "3板") because the page breaks the unit
    into its own <small>, and a phone wants the number and its unit together.
    """
    out = []
    for label, value, sub in _PANEL_RE.findall(page):
        label = _clean(label)
        if not label or label in {"速览"}:
            continue
        out.append(
            {
                "label": label,
                "value": re.sub(r"\s+", "", _clean(value)),
                "sub": _clean(sub),
            }
        )
    return out


_TENCENT_INDEX_URL = (
    "https://qt.gtimg.cn/q=sh000001,sz399001,sz399006,sh000688,sh000016,bj899050"
)


def fetch_indices_fallback() -> List[Dict[str, Any]]:
    """六个分类指数的当日涨跌，直接问腾讯行情。

    源站 today.html 的 ``.idxc`` 格子偶尔整块缺失（2026-12-02 一个都没解析到），
    盘面块就只剩涨停家数——正文那句「指数全面普涨」读者无法核对，还可能和自己
    写的「上证50 微跌」打架。这里按代码逐个取收盘涨跌，返回与 ``parse_indices``
    同一结构；哪只取不到就少哪只，不拿别的指数顶替。
    """
    try:
        req = urllib.request.Request(_TENCENT_INDEX_URL, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode("gbk", "replace")
    except Exception as exc:  # noqa: BLE001 - 缺一块，不是整份晚报失败
        print(f"indices: 行情接口失败: {exc}", file=sys.stderr)
        return []
    out: List[Dict[str, Any]] = []
    for line in raw.split(";"):
        if "=" not in line:
            continue
        parts = line.split("=", 1)[1].strip().strip('"').split("~")
        # [1] 名称 [3] 现价 [32] 涨跌幅（百分数，不带 %）
        if len(parts) < 33:
            continue
        name, pct = parts[1].strip(), parts[32].strip()
        if not name or not pct:
            continue
        try:
            value = float(pct)
        except ValueError:
            continue
        out.append({"name": name, "pct": f"{value:+.2f}%", "up": value >= 0})
    return out


def parse_indices(page: str) -> List[Dict[str, Any]]:
    """``[{name, pct, up}]`` — the six index chips in the header.

    These are the only numbers on the site that say how the *indices* moved, and
    the spread between them is the point: a day where 科创50 rises while 创业板
    falls is a different market from one where everything falls together.
    """
    return [
        {"name": _clean(name), "pct": _clean(pct), "up": cls == "up"}
        for name, cls, pct in _IDXC_RE.findall(page)
    ]


def parse_forecast(page: str) -> Dict[str, Any]:
    """The site's own next-day base rate: same phase, historically, what followed.

    Kept as a separate block rather than folded into the numbers: it is a
    frequency, not a prediction, and the model is asked to argue with it.
    """
    basis = _FC_BASIS_RE.search(page)
    items = [
        {"value": _clean(v), "label": _clean(l)} for v, l in _FST_RE.findall(page)
    ]
    dist = _FC_DIST_RE.search(page)
    if not items and not basis:
        return {}
    out: Dict[str, Any] = {"basis": _clean(basis.group(1)) if basis else ""}
    for item in items:
        label = item["label"]
        if "上涨占比" in label:
            out["up_share_next_day"] = item["value"]
        elif "均值" in label and "上证" in label:
            out["mean_next_day"] = item["value"]
        elif "最常见次日阶段" in label:
            out["common_next_phase"] = item["value"]
        elif "温差" in label:
            out["mean_degree_change"] = item["value"]
    if dist:
        out["next_phase_distribution"] = _clean(dist.group(1))
    return out


def _rank_window(values: List[float], x: float, limit: int = 250) -> Dict[str, Any]:
    """分位 + 实际取到的窗口长度；实现见 ``src.processing.turnover``。"""
    return turnover_source.rank_window(values, x, limit=limit)


def _pct_rank(values: List[float], x: float) -> Optional[float]:
    """Where today sits inside the window, 0-100. Higher = higher value."""
    return turnover_source.pct_rank(values, x)


def parse_themes(page: str) -> List[Dict[str, Any]]:
    """Each of the day's mainlines with the names that actually hit the limit.

    The card row (``.zxc``) carries the theme, its limit-up count, the driver and
    the leader. Some cards also link a hidden detail panel (``#zxmN``) that lists
    every stock behind the count, with its board height and the site's own
    sub-theme tag — that panel is the only place a theme and its stocks appear
    together, so it is what lets the brief name a theme's names instead of
    guessing them from a sector label.

    A card without a panel is not an error: the site only expands themes whose
    count is a merge of sub-themes. ``exact`` says which case this is, and the
    caller keeps the difference visible rather than filling the gap.
    """
    panels: Dict[str, Dict[str, Any]] = {}
    for pid, body in _ZXM_RE.findall(page):
        head = _ZMT_RE.search(body)
        label = _clean(head.group(1)) if head else ""
        group = label.split("·")[0].strip() if label else ""
        zms = _ZMS_RE.search(body)
        members = []
        if zms:
            for code, name, inner in _WC_RE.findall(zms.group(1)):
                board = re.search(r'<em class="[^"]*">(.*?)</em>', inner)
                sub = re.search(r'<i class="wsub">(.*?)</i>', inner)
                members.append(
                    {
                        "code": code,
                        "name": _clean(name),
                        "board": _clean(board.group(1)) if board else "",
                        "sub": _clean(sub.group(1)) if sub else "",
                    }
                )
        panels[pid] = {"group": group, "members": members}

    out = []
    for theme, mid, driver in _ZXC_RE.findall(page):
        theme = _clean(theme)
        if not theme:
            continue
        count = re.search(r"涨停(\d+)家", _clean(mid))
        link = re.search(r'data-m="(zxm\d+)"', mid)
        leader = re.search(r'data-stk="(\d{6})"\s+data-nm="([^"]+)"', mid)
        badge = re.search(r'<i class="mono">(.*?)</i>', mid)
        panel = panels.get(link.group(1)) if link else None
        out.append(
            {
                "theme": theme,
                "limit_up": int(count.group(1)) if count else None,
                "driver": _clean(driver),
                "leader": (
                    {"code": leader.group(1), "name": _clean(leader.group(2))} if leader else None
                ),
                "leader_board": _clean(badge.group(1)) if badge else "",
                "group": (panel or {}).get("group", ""),
                "exact": bool(panel and panel["members"]),
                "members": (panel or {}).get("members", []),
            }
        )
    return out


def _tables(page: str) -> List[List[List[str]]]:
    """把页面里的每张表拆成「行 × 单元格」，第一行是表头。"""
    out: List[List[List[str]]] = []
    for body in _TABLE_RE.findall(page):
        rows: List[List[str]] = []
        for tr in _TR_RE.findall(body):
            cells = [_clean(m.group(2)) for m in _CELL_RE.finditer(tr)]
            if cells:
                rows.append(cells)
        if len(rows) >= 2:
            out.append(rows)
    return out


def parse_emotion(page: str) -> Dict[str, Any]:
    """情绪页的三张历史表：连板晋级率、阶段持续天数、阶段转移矩阵。

    这三块都是站点按固定样本期算好的基准率（晋级率 2020-01-03 起 1663 个交易日，
    情绪库 2022-08-26 起 1018 个），不随当日行情变，所以只解析、不加工、不推算。

    同景矩阵故意不取：它的档位取决于「连续第几天」，而那个数字站点是按渲染出来
    的柱数算的——2026-11-25 报「连续第 6 天」，可 11-23 是高潮期 100°（自家晚报
    存档可查），真实是第 1 天。档位一错，结论会从「大概率修复」翻成「大概率继续
    冰点」，所以这一整块不进晚报，等连续天数能自己算准了再说。
    """
    out: Dict[str, Any] = {}
    for rows in _tables(page):
        head = rows[0]
        first = head[0]
        if first.startswith("晋级路径"):
            out["relay_promotion"] = [
                {"path": r[0], "samples": r[1], "rate": r[2]}
                for r in rows[1:]
                if len(r) >= 3
            ]
        elif first.startswith("信号日阶段"):
            out["relay_by_phase"] = [
                {"phase": r[0], "next_1to2": r[1], "next_2to3": r[2]}
                for r in rows[1:]
                if len(r) >= 3
            ]
        elif "平均持续" in head:
            out["phase_duration"] = [
                {"phase": r[0], "spells": r[1], "mean": r[2], "longest": r[3], "share": r[4]}
                for r in rows[1:]
                if len(r) >= 5
            ]
        elif first.startswith("今日"):
            out["phase_transition"] = {
                "next_phases": head[1:],
                "rows": [
                    {"from": r[0], "freq": r[1:]} for r in rows[1:] if len(r) >= 2
                ],
            }
    return out


def _narrow_transition(transition: Dict[str, Any], phase: str) -> Dict[str, Any]:
    """把 6×6 的转移矩阵收成当日那一行。

    整张表进提示词，模型得自己从六行里挑一行；挑错的代价是整段趋势展望的基准率
    全错，而它本来就有当日阶段，没必要留这个口子。``phase`` 取自当日 KPI 的
    「情绪周期」格，与矩阵行名同为「冰点期」这种写法。

    对不上（阶段为空、或站点改了行名）就原样返回整张表：宁可多给六行，也不能
    因为一次改名就把这块整个丢掉。
    """
    rows = transition.get("rows") or []
    phases = transition.get("next_phases") or []
    if not phase or not rows or not phases:
        return transition
    hit = next((r for r in rows if str(r.get("from") or "").strip() == phase), None)
    if not hit:
        return transition
    return {
        "phase": phase,
        "next": dict(zip(phases, hit.get("freq") or [])),
    }


def emotion_stats(timeout: float = 30.0) -> Dict[str, Any]:
    """情绪页的基准率。取不到就抛，由 collect_extra 单独降级——不影响当日数据。"""
    request = urllib.request.Request(
        QX_URL, headers={"User-Agent": UA, "Accept-Encoding": "gzip"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return parse_emotion(body.decode("utf-8", "replace"))


def _theme_health(page: str) -> Dict[str, Any]:
    """题材级的上升期占比：最健康与最弱各六条。

    这是「趋势底座」，不是「当日脉冲」——主线强度看的是板块今天涨多少，这里看
    的是板块成员还有多少站在长期均线上方。两套分类体系不同（这里用申万三级），
    不能和主线强度并排排名，只作独立佐证。

    字段写成 ``uptrend_share`` 而不是 ``pct``：``71.0%`` 放在 ``pct`` 里会被模型
    读成涨跌幅，而它是「成员中处于上升期的比例」。同一块里再放一句 ``_what``，
    是因为提示词里没有这段说明（那段在 post_market.py，太大不适合频繁覆盖），
    数据自己带着口径，模型才不会拿它跟主线强度比大小。
    """
    out: Dict[str, Any] = {
        "_what": (
            "题材级趋势底座：该题材成员中处于上升期（价格在长期均线上方且均线上行）"
            "的比例，只收成员≥8 的题材。这是趋势结构，不是涨跌幅——与「主线强度」"
            "（板块当日涨跌幅）不是同一套口径，两者不可并排排名，只能互为佐证。"
            "分类用申万三级，与本站题材索引不同源。"
        )
    }
    for title, body in _H4_ITEMS_RE.findall(page):
        title = _clean(title)
        key = "strong" if "最健康" in title else ("weak" if "最弱" in title else "")
        if not key:
            continue
        rows = []
        for n, pct, note in _THEME_ITEM_RE.findall(body):
            note = _clean(note)
            # 原注是「上升期 · 42只」，成员数单独成字段，别和比例挤在一个串里。
            members = note.split("·")[-1].strip() if "·" in note else ""
            rows.append(
                {
                    "name": _clean(n),
                    "uptrend_share": _clean(pct),
                    "members": members,
                }
            )
        out[key] = rows
    return out


def market_breadth(timeout: float = 30.0) -> Dict[str, Any]:
    """Sixty sessions of breadth, so today's numbers arrive with a distribution.

    ``up_ratio`` alone is a fact; ``up_ratio`` at the 2nd percentile of sixty
    sessions is a signal. That difference is the whole reason this block exists.
    """
    request = urllib.request.Request(
        MARKET_URL, headers={"User-Agent": UA, "Accept-Encoding": "gzip"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    page = body.decode("utf-8", "replace")
    hit = _MK_DATA_RE.search(page)
    if not hit:
        raise ValueError("market.html carries no mk-data block")
    rows = (json.loads(hit.group(1)) or {}).get("rows") or []
    if not rows:
        raise ValueError("mk-data block is empty")

    today = rows[-1]
    def series(key: str) -> List[float]:
        return [r.get(key) for r in rows if isinstance(r.get(key), (int, float))]

    amt = today.get("amt")
    amt20 = today.get("amt_ma20")
    recent = []
    for row in rows[-5:]:
        recent.append(
            {
                "date": str(row.get("date") or "")[5:],
                "up_ratio_pct": row.get("up_ratio"),
                "turnover_yi": row.get("amt"),
                "above_ma20_pct": row.get("above_ma20"),
                "new_low": row.get("nl"),
            }
        )
    r250_amt = _rank_window(series("amt"), amt)
    r250_ma20 = _rank_window(series("amt_ma20"), amt20)
    return {
        "window_sessions": len(rows),
        "today": {
            "up_ratio_pct": today.get("up_ratio"),
            "turnover_yi": amt,
            "turnover_ma20_yi": amt20,
            "turnover_vs_ma20_pct": round((amt / amt20 - 1) * 100, 1) if amt and amt20 else None,
            # 倍数：模型判「放量」要拿 1 做分界，百分比容易被当成倍数读错。
            "turnover_vs_ma20_x": round(amt / amt20, 2) if amt and amt20 else None,
            "above_ma20_pct": today.get("above_ma20"),
            "above_ma50_pct": today.get("above_ma50"),
            "above_ma200_pct": today.get("above_ma200"),
            "new_high_63": today.get("nh"),
            "new_low_63": today.get("nl"),
            "new_high_250": today.get("nh250"),
            "new_low_250": today.get("nl250"),
            "stage2_pct": today.get("stage2"),
            "stage4_pct": today.get("stage4"),
        },
        # 0-100. For 新低 与 stage4（下跌阶段占比），越高越差——prompt 里说明。
        "pct_rank_60d": {
            "up_ratio": _pct_rank(series("up_ratio"), today.get("up_ratio")),
            "turnover": _pct_rank(series("amt"), amt),
            "above_ma20": _pct_rank(series("above_ma20"), today.get("above_ma20")),
            "new_low_63": _pct_rank(series("nl"), today.get("nl")),
            "stage4": _pct_rank(series("stage4"), today.get("stage4")),
        },
        # 成交额长窗口分位。60 日分位只能说「近两个月偏冷」，说不了「近一年最冷」。
        # 页面行数不够 250 时只用实有行数，并在 window 里写明实际窗口，不把 200 天写成 250 天。
        "pct_rank_250d": {
            "turnover": r250_amt["pct"],
            "turnover_ma20": r250_ma20["pct"],
            "window": r250_amt["window"],
        },
        "recent5": recent,
        "themes_health": _theme_health(page),
    }


def collect_extra(timeout_ms: int = 60000, date: str = "") -> Dict[str, Any]:
    """Everything the pages carry that is not in a JSON feed.

    Two independent halves: market.html is static and parsed over plain HTTP;
    today.html needs a browser. Either can fail alone — the caller degrades one
    section, not the whole brief.
    """
    out: Dict[str, Any] = {}
    try:
        out["breadth"] = market_breadth()
    except Exception as exc:  # noqa: BLE001
        out["breadth_error"] = f"{type(exc).__name__}: {exc}"
    # 成交额主源同花顺、东财兜底；两个都失败才保留连板网原值。先解析一次，
    # 盘面页渲染失败时 breadth 仍能拿到新口径。
    resolved_turnover = turnover_source.resolve_turnover_history(date=date)
    if out.get("breadth"):
        turnover_source.apply_breadth_turnover(out["breadth"], resolved_turnover)
    out["turnover"] = {
        "source": resolved_turnover.get("source") or "lianban",
        "date": (resolved_turnover.get("rows") or [{}])[-1].get("date") or "",
        "errors": resolved_turnover.get("errors") or [],
    }
    try:
        page = render(timeout_ms)
    except Exception as exc:  # noqa: BLE001 - the page degrades, the run does not
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    strength = parse_strength(page)
    flows = parse_flows(page)
    panel = parse_panel(page)
    turnover_source.apply_panel_turnover(panel, resolved_turnover)
    overseas = fetch_overseas(date)
    if not strength and not flows:
        out["error"] = "rendered page had neither block"
        return out
    forecast = parse_forecast(page)
    # 当日阶段就在盘面那格里，取出来给转移矩阵选行用；取不到就传空，函数会保留整表。
    phase = next(
        (x["value"] for x in panel if x["label"].replace(" ", "") == "情绪周期"), ""
    )
    try:
        # 晋级率、阶段持续、阶段转移与「次日推演」同属一类：都是站点按历史样本
        # 算好的基准率。并进同一块，post_market 那边 next_day_base_rate 原样透传，
        # 不必为多三个键去改那个 139KB 的文件。
        emotion = emotion_stats()
        if emotion.get("phase_transition"):
            emotion["phase_transition"] = _narrow_transition(
                emotion["phase_transition"], phase
            )
        forecast.update(emotion)
    except Exception as exc:  # noqa: BLE001 - 少一块基准率，当日数据照出
        out["emotion_error"] = f"{type(exc).__name__}: {exc}"
    # 源站的指数格子整块缺失时换行情接口：盘面块第一行就是指数，缺了它，
    # 正文里「普涨」「微跌」这类判断全成了无法核对的一句话。
    indices = parse_indices(page)
    if len(indices) < 3:
        fallback = fetch_indices_fallback()
        if fallback:
            print(
                f"indices: 源站只解析到 {len(indices)} 个，改用行情接口 {len(fallback)} 个",
                file=sys.stderr,
            )
            indices = fallback
    out.update(
        {
            "strength": strength,
            "flows": flows,
            "panel": panel,
            "overseas": overseas,
            "indices": indices,
            "forecast": forecast,
            "theme_members": parse_themes(page),
        }
    )
    return out


def _rpc(payload: Dict[str, Any], session: Optional[str] = None, timeout: float = 40.0):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(
        MCP_URL, data=json.dumps(payload).encode("utf-8"), headers=headers
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        sid = response.headers.get("Mcp-Session-Id") or session
        raw = response.read().decode("utf-8", "replace")
    if not raw.strip():
        return {}, sid
    if raw.startswith(("event:", "data:")):
        for line in raw.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                break
    return json.loads(raw), sid


# 判断「这份复盘是不是这一天的」，四层证据缺一不可。写在这里而不是调用处，
# 是因为 mcp_review 是唯一入口：页面、推送、模型输入三条路都从它拿数据。
_DAY_PAT = re.compile(r"/days/(\d{4}-\d{2}-\d{2})\.html")
_COUNT_PAT = {
    "adv": re.compile(r"上涨\s*(\d+)\s*家"),
    "dec": re.compile(r"下跌\s*(\d+)\s*家"),
    "limit_down": re.compile(r"跌停\s*(\d+)\s*家"),
}


def _check_day(body: Dict[str, Any], date: str, require_final: bool = True) -> Dict[str, Any]:
    """Verify that this review really belongs to ``date``.

    The date cannot be taken from the request: the endpoint answers with the
    latest session when ``date`` is omitted, and a date outside the anonymous
    window comes back as an empty object rather than an error. Either path can
    hand yesterday's write-up to a model that is asked to disagree with it, so
    every layer below has to agree with the requested day on its own.

    L1 ``kpi.date``      the session the server itself labels the numbers with
    L2 ``page``/``source``  the ``/days/YYYY-MM-DD.html`` the text came from
    L3 ``updated_at``    the write-up must have been produced that same day
    L4 ``status``        only ``final`` is settled; anything else may still move
    L5 the counts in the text against the same response's ``kpi``
    """
    kpi = body.get("kpi") or {}
    text = str(body.get("ai_review") or "")
    kpi_date = str(kpi.get("date") or "").strip()
    page = str(body.get("page") or "") or str(body.get("source") or "")
    updated = str(body.get("updated_at") or "").strip()
    status = str(body.get("status") or "").strip()
    link = _DAY_PAT.search(page)
    page_date = link.group(1) if link else ""

    reasons: List[str] = []
    if not kpi_date:
        reasons.append("kpi.date 为空")
    elif kpi_date != date:
        reasons.append(f"kpi.date={kpi_date}")
    if not page_date:
        reasons.append("page 无日期")
    elif page_date != date:
        reasons.append(f"page={page_date}")
    if not updated:
        reasons.append("updated_at 为空")
    elif not updated.startswith(date):
        reasons.append(f"updated_at={updated}")
    # 2026-12-15：晚报 18:30 跑时站点正文可能已出、final 标记要到 20:30/21:30。
    # 页面解析一直收非 final；MCP 兜底也按同一条判据，调用方可关掉 final 要求。
    if require_final and status != "final":
        reasons.append(f"status={status or '空'}")

    # 前四层看的是元数据，这一层看正文本身：把正文里自报的涨跌家数跟同一份
    # 响应的 kpi 对一遍。元数据被改成今天、正文却还是昨天的，只有这里能抓到。
    matched, conflicts = 0, []
    for key, pat in _COUNT_PAT.items():
        hit = pat.search(text)
        want = kpi.get(key)
        if not hit or want is None:
            continue
        matched += 1
        if int(hit.group(1)) != int(want):
            conflicts.append(f"{key} 正文{hit.group(1)}≠kpi{want}")
    reasons.extend(conflicts)

    return {
        "requested": date,
        "kpi_date": kpi_date,
        "page_date": page_date,
        "updated_at": updated,
        "status": status,
        "text_counts_matched": matched,
        "text_counts_conflict": bool(conflicts),
        "ok": not reasons,
        "reasons": reasons,
    }


def mcp_review(
    date: str, timeout: float = 45.0, require_final: bool = True
) -> Dict[str, Any]:
    """The day's review from lianban's own MCP endpoint — the sanctioned route.

    Returns the site's themes and its own written review, so the page can show a
    second opinion next to ours. Anonymous access covers the recent sessions
    only; an older date returns an error and costs the section.
    """
    try:
        _, sid = _rpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "horizon", "version": "0.1"},
                },
            },
            timeout=timeout,
        )
        try:
            _rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid, timeout)
        except Exception:  # noqa: BLE001 - the server answers 202 with no body
            pass
        doc, _ = _rpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "get_daily_review", "arguments": {"date": date}},
            },
            sid,
            timeout,
        )
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}

    content = (doc.get("result") or {}).get("content") or []
    if not content:
        return {"error": (doc.get("error") or {}).get("message") or "empty MCP result"}
    try:
        body = json.loads(content[0].get("text") or "{}")
    except ValueError:
        return {"error": "MCP returned non-JSON text"}
    review = {
        "status": body.get("status"),
        "status_label": body.get("status_label"),
        "updated_at": body.get("updated_at"),
        "themes": body.get("themes") or [],
        "ai_review": body.get("ai_review") or "",
        "page": body.get("page") or "",
    }
    check = _check_day(body, date, require_final=require_final)
    review["date_check"] = check
    review["date_verified"] = check["ok"]
    if not check["ok"]:
        # 校验不过就整块丢掉：模型拿不到这一天的复盘，就不会去跟错的日子对比；
        # 页面和推送也因为这个字段为空而不渲染那一段。原始长度留在 date_check 里，
        # 跑完看日志就知道是「没取到」还是「取到了但不是当天」。
        review["rejected"] = {
            "ai_review_chars": len(review["ai_review"]),
            "themes": len(review["themes"]),
        }
        review["ai_review"] = ""
        review["themes"] = []
    return review


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="lianban extras: strength, flows, MCP review")
    parser.add_argument("--date", default="")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if not args.no_browser:
        extra = collect_extra()
        print(json.dumps(extra, ensure_ascii=False)[:800])
    if args.date:
        print(json.dumps(mcp_review(args.date), ensure_ascii=False)[:800])
    return 0


# ---------------------------------------------------------------------------
# Rendering. Kept here so post_market.py stays about the page it already had:
# it asks for two blocks of HTML and places them.

EXTRA_CSS = """
.stg{display:grid;grid-template-columns:repeat(2,1fr);gap:9px 16px}
.st-h{display:flex;justify-content:space-between;align-items:baseline;gap:8px;font-size:14px}
.st-h span{color:#2b3440;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.st-h b{font-size:13px;font-weight:600;font-variant-numeric:tabular-nums}
.zjg{display:grid;grid-template-columns:repeat(2,1fr);gap:16px 18px}
.bfg{display:flex;flex-direction:column;gap:18px}
.bfl{display:grid;grid-template-columns:repeat(2,1fr);gap:10px 18px;align-items:start}
.zc .zh{font-size:12px;color:#8a94a6;margin-bottom:2px}
.zr{display:flex;align-items:baseline;gap:6px;padding:5px 0;border-bottom:1px solid #f4f6f8;font-size:13px}
.zn{flex:1;min-width:0;color:#2b3440;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.zr b{font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.bfc{min-width:0}
.bfc .zh{font-size:12px;color:#8a94a6;margin:2px 0 4px}
.bfh{font-size:15px;font-weight:700;color:#2b3440;margin:0 0 8px;padding-bottom:4px;border-bottom:1px solid #e6e9ef}
.bfc .bfzh{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.bfzh span:last-child{white-space:nowrap;font-weight:600;color:#667085}
.bfr{padding:6px 0;border-bottom:1px solid #f4f6f8}
.bfr .t{display:flex;align-items:baseline;gap:8px;font-size:13px}
.bfr .l{flex:1;min-width:0;display:flex;align-items:baseline;gap:8px;overflow:hidden}
.bfr .n{flex:0 1 auto;min-width:0;color:#2b3440;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bfr .bp,.bfr .bl{font-size:11.5px;color:#667085;white-space:nowrap;font-variant-numeric:tabular-nums}
.bfr .bp.up{color:#d14343}
.bfr .bp.down{color:#2e9e5b}
.bfr .bl{overflow:hidden;text-overflow:ellipsis}
.bfr .t b{flex:none;font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.bfr .s{font-size:11.5px;line-height:1.7;color:#98a2b3;font-variant-numeric:tabular-nums}
.zp{width:46px;text-align:right;font-size:11px;color:#98a2b3;font-variant-numeric:tabular-nums}
.quote{border-left:3px solid #d9dee7;padding:2px 0 2px 14px;color:#4c5866;font-size:15px}
.sgs{display:flex;flex-direction:column;gap:8px;margin:0 0 6px}
.sg{display:flex;flex-direction:column;gap:6px;align-items:flex-start;padding:10px 12px;background:#f7f8fa;border-radius:8px}
.sgc{flex:0 0 auto;font-size:12.5px;line-height:1.6;padding:1px 8px;border-radius:10px;background:#eceff3;color:#2b3440;white-space:nowrap}
.sgt{width:100%;font-size:13.5px;line-height:1.7;color:#4c5866}
.chg{font-size:12.5px;color:#8a94a6;margin:0 0 12px;line-height:1.9}
.chg b{font-weight:600}
.det{display:grid;grid-template-columns:repeat(2,1fr);gap:12px 16px}
.det .d span{display:block;font-size:12px;color:#8a94a6}
.det .d b{display:block;font-size:15.5px;color:#2b3440;font-weight:600;font-variant-numeric:tabular-nums}
.det .d i{display:block;font-style:normal;font-size:11.5px;color:#98a2b3}
.ovg{display:flex;flex-direction:column;gap:10px}
.ovr{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.ovl{width:100%;font-size:12px;color:#8a94a6}
.chip{display:inline-flex;align-items:baseline;gap:4px;padding:3px 8px;border:1px solid #e9ebec;border-radius:6px;font-size:12.5px}
.chip i{font-style:normal;color:#4c5866}
.chip b{font-weight:600;font-variant-numeric:tabular-nums}
.ovn{font-size:12.5px;color:#8a94a6}
@media (max-width:720px){.bfl{grid-template-columns:1fr}}
@media (max-width:360px){.zjg{grid-template-columns:1fr}}
"""


def _esc(value: Any) -> str:
    import html as _html

    return _html.escape(str(value if value is not None else ""))


def _pct_class(raw: str) -> str:
    text = str(raw or "").strip()
    return "up" if text.startswith("+") else ("down" if text.startswith("-") else "")


def _row_by_prefix(panel: Dict[str, Dict[str, Any]], prefix: str) -> Tuple[str, Dict[str, Any]]:
    """The row whose label starts with prefix, together with the label itself.

    The source site stamps the as-of date into the label (融资余额11-18). Matching
    the full label loses the row the day the date rolls over; matching the prefix
    keeps it, and returning the source label keeps the as-of date on the page.
    """
    if prefix in panel:
        return prefix, panel[prefix]
    for key, row in panel.items():
        if key.startswith(prefix):
            return key, row
    return "", {}


def _panel_html(payload: Dict[str, Any]) -> str:
    """The strip above the fold: what moved versus yesterday, and the breadth
    numbers the KPI grid has no room for."""
    panel = {
        x["label"].replace(" ", ""): x for x in ((payload.get("extra") or {}).get("panel") or [])
    }
    if not panel:
        return ""

    changes = []
    for label in ("涨停", "跌停", "连板", "最高板", "封板率"):
        row = panel.get(label)
        if not row or not row["sub"].startswith("较前值"):
            continue
        delta = row["sub"].replace("较前值", "").strip()
        prev = _prev_value(row["value"], delta)
        tail = f"（昨 {_esc(prev)}）" if prev else ""
        changes.append(f"{label} <b class='{_pct_class(delta)}'>{_esc(delta)}</b>{tail}")
    zb = panel.get("炸板")
    if zb and zb["sub"]:
        changes.append(f"炸板{_esc(zb['sub'])}")

    rows = []
    for prefix in ("昨涨停今表现", "情绪周期", "新高/新低63日", "两市成交", "融资余额"):
        label, row = _row_by_prefix(panel, prefix)
        if not row:
            continue
        rows.append(
            "<div class='d'>"
            f"<span>{_esc(label)}</span>"
            f"<b class='{_pct_class(row['value'])}'>{_esc(row['value'])}</b>"
            f"<i>{_esc(row['sub'])}</i></div>"
        )
    breadth = panel.get("上涨/下跌")
    if breadth:
        # 涨跌家数已经在上面那格里了，这里只补它带不动的两个比值。
        trin = re.search(r"TRIN\s*([0-9.]+)", breadth["sub"])
        red = re.search(r"红盘\s*([0-9]+%)", breadth["sub"])
        bits = [x for x in [red.group(1) if red else "", trin.group(1) if trin else ""] if x]
        if bits:
            rows.append(
                "<div class='d'><span>红盘 / TRIN</span>"
                f"<b>{_esc(' / '.join(bits))}</b><i>红盘占比 / 涨跌成交额比</i></div>"
            )

    html = ""
    if changes:
        html += f"<p class='chg'>较昨日：{' · '.join(changes)}</p>"
    if rows:
        html += f"<div class='det'>{''.join(rows)}</div>"
    return html


def _strength_sorted(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """主线强度：按涨跌幅从高到低排。

    这块有两条数据源：东财概念板块（strength_em）和连板网强度榜（strength），
    各自的原始顺序不同，统一在这里按涨跌幅重排，页面与推送才读同一份次序。
    不再画条长：排序已经表达了强弱，数字已经表达了幅度，条长只是把同一件事
    再编码一遍，读者还得先学一遍刻度才能读。
    """
    parsed: List[tuple] = []
    for r in rows or []:
        raw = str(r.get("pct") or "")
        raw = raw.replace("%", "").replace("+", "").replace("−", "-").strip()
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        parsed.append((value, r))
    if not parsed:
        return []
    parsed.sort(key=lambda p: -p[0])
    out: List[Dict[str, Any]] = []
    for value, row in parsed:
        item = dict(row)
        # 两条数据源的原始写法不同（-0.0% / -0.04%），统一在这里格式化一次，
        # 页面与推送读同一份字符串。
        item["pct"] = pct_text(value)
        out.append(item)
    return out


def _strength_hint(payload: Dict[str, Any], rows: List[Dict[str, Any]]) -> str:
    """主线强度表头：哪家的板块指数、覆盖多大、命中几条主线。

    同花顺全量与 block_top 是同一套概念指数，但覆盖范围差很多（全量 387 个
    vs 当日涨停家数前 20）。表头写死「前 20」会让读者以为表里只有前 20 个
    板块的数据；2026-12-02 换成全量后页面仍印旧文案，就是这一处没跟上。
    """
    meta = ((payload or {}).get("extra") or {}).get("strength_meta") or {}
    src = str(meta.get("src") or next((r.get("src") for r in rows if r.get("src") and r.get("src") != "行业"), ""))
    pool, total, hit = meta.get("pool"), meta.get("total"), meta.get("hit")
    if src == "同花顺全量":
        head = "同花顺概念板块指数" + (f"（全量 {pool} 个板块）" if pool else "（全量）")
    elif src == "同花顺":
        head = "同花顺概念板块指数（当日涨停家数前 20）"
    elif src == "东财":
        head = "东方财富概念板块指数（全市场概念板块）"
    else:
        head = "板块今日涨跌幅"
    bits = [head]
    if "涨跌幅" not in head:
        bits.append("数值为今日涨跌幅")
    if total and hit is not None:
        bits.append(f"{total} 条主线命中 {hit} 条")
    missing = [str(r.get("name") or "").strip() for r in ((payload or {}).get("extra") or {}).get("strength_missing") or [] if isinstance(r, dict) and r.get("name")]
    if missing:
        bits.append("缺：" + "、".join(missing) + "（无对应板块指数）")
    comps = [f"{r['name']} 取{r['composite']}等权平均" for r in rows if r.get("composite")]
    if comps:
        bits.append("；".join(comps))
    # 2026-12-18 审计 P2-17：点名哪几条用的是行业指数，读者才知道不是概念指数。
    ind = [str(r.get("name") or "") for r in rows if r.get("src") == "行业" and r.get("name")]
    if ind:
        bits.append("行业指数（非概念）：" + "、".join(ind))
    bits.append("从上到下由强到弱")
    return " · ".join(bits)


def _strength_html(payload: Dict[str, Any]) -> str:
    """主线强度：单独成块，跟在「主线追踪」后面，不掺进资金面板。"""
    # 东财那份由 post_market 算好后挂在 strength_em 上，页面与推送共用；没跑到
    # 那一步（单测、或接口没通）才回退连板网抓下来的强度榜。
    extra = payload.get("extra") or {}
    strength = extra.get("strength_em")
    if strength is None:
        strength = extra.get("strength") or []
    strength = _strength_sorted(strength)
    missing = [
        r for r in (extra.get("strength_missing") or [])
        if isinstance(r, dict) and r.get("name")
    ]
    if not strength and not missing:
        return ""
    chips = "".join(
        "<div class='st'>"
        f"<div class='st-h'><span>{_esc(x['name'])}</span>"
        f"<b class='{_pct_class(x['pct'])}'>{_esc(x['pct'])}</b></div>"
        "</div>"
        for x in strength
    )
    # 2026-12-17 审计 P1-15：映射缺失的主线不静默消失，表内显式留一行「—」。
    chips += "".join(
        "<div class='st'>"
        f"<div class='st-h'><span>{_esc(str(x.get('name') or ''))}</span>"
        "<b>—</b></div>"
        "</div>"
        for x in missing
    )
    # 板块指数有两家编制方，数字不可互换，表头得让读者知道看的是哪一家。
    hint = _strength_hint(payload, strength)
    return (
        f"<h2>主线强度</h2><p class='hint'>{hint}</p>"
        f"<div class='stg'>{chips}</div>"
    )


def _yi(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return "—"
    return f"{value:+.2f}亿"


def board_flow_rank(
    rows: List[Dict[str, Any]], all_rows: List[Dict[str, Any]], descending: bool, limit: int
) -> List[Dict[str, Any]]:
    """按近5日主力净额排序（全体都没有近5日数据时按当日净额）；缺近5日基数的行排末位。

    2026-12-16 口径：wbrng 只收录近 N 日窗口内上过榜的板块（3/5/10 日字典 233/358/559 个且逐级包含），
    新概念没有 5 日基数；原先缺 net_5d 回退当日 net 与 5 日口径混排，改为缺基数行不参与排序（排末位）。
    """
    has5 = any(isinstance(r.get("net_5d"), (int, float)) for r in all_rows)

    def key(r: Dict[str, Any]) -> float:
        v = r.get("net_5d") if has5 else r.get("net")
        if not isinstance(v, (int, float)):
            return -1e18 if descending else 1e18
        return v

    return sorted(rows, key=key, reverse=descending)[:limit]


_BOARD_FLOW_STYLE_EXACT = {
    "昨日涨停", "昨日连板", "昨日首板", "昨日触板", "昨日涨停_含一字", "昨日连板_含一字",
    "ST板块", "融资融券", "沪股通", "深股通", "沪深股通", "北向资金", "陆股通",
    "机构重仓", "基金重仓", "QFII重仓", "社保重仓", "预盈预增", "预亏预减",
    "业绩预增", "业绩预减", "次新股", "高送转", "送转", "破净股", "低价股", "高价股",
    "微盘股", "小盘股", "大盘股", "中盘股", "权重股", "题材股", "热门股", "最近多板",
    "昨日打二板以上表现", "昨日高振幅", "昨日高换手",
    # 2026-12-18 审计 P1-8：属性类五类全剔，含高股息100、央企50、破净。
    "高股息精选", "高股息100", "央企50", "央企改革", "中字头", "中特估", "红利指数",
}

# 属性类板块的前缀（同花顺每天可能换个尾缀：高股息100／高股息精选、央企50／央企改革）。
_BOARD_FLOW_STYLE_PREFIX = ("高股息", "央企", "国企改革", "红利", "破净", "昨日")


def board_flow_is_style(name: Any) -> bool:
    """只反映走势或资金属性的动态板块，不是产业概念，不上资金榜。"""
    nm = str(name or "").strip()
    if not nm:
        return False
    if nm in _BOARD_FLOW_STYLE_EXACT:
        return True
    if nm.startswith(_BOARD_FLOW_STYLE_PREFIX) or "含一字" in nm:
        return True
    return False


def board_flow_visible(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [r for r in rows if isinstance(r, dict) and not board_flow_is_style(r.get("name"))]


def board_flow_excluded(rows: List[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    for r in rows:
        if isinstance(r, dict) and board_flow_is_style(r.get("name")):
            nm = str(r.get("name") or "").strip()
            if nm and nm not in out:
                out.append(nm)
    return out


def _board_flow_html(payload: Dict[str, Any]) -> str:
    """资金流向近期趋势：行业/概念全量表里的近3/5/10日与尾盘Δ。"""
    bf = (payload.get("extra") or {}).get("board_flow") or {}
    if not isinstance(bf, dict):
        return ""
    industry = [r for r in (bf.get("industry") or []) if isinstance(r, dict)]
    raw_concept = [r for r in (bf.get("concept") or []) if isinstance(r, dict)]
    concept = board_flow_visible(raw_concept)
    excluded = board_flow_excluded(raw_concept)
    if not industry and not concept:
        return ""
    source = str(bf.get("source") or "")
    src = {"lianban": "第三方信源", "eastmoney": "东财", "ths": "同花顺"}.get(source, source or "第三方信源")
    status = str(bf.get("status") or "")
    all_rows = industry + concept
    has5 = any(isinstance(r.get("net_5d"), (int, float)) for r in all_rows)
    hint = f"{src}口径 · 行业/概念 · {'按近5日主力净额排序' if has5 else '按当日主力净额排序'}"
    if status == "intraday":
        hint += " · 盘中数据，非收盘"
    elif status == "closed":
        hint += " · 收盘定格"
    if has5 and any(not isinstance(r.get("net_5d"), (int, float)) for r in all_rows):
        hint += " · 缺近5日基数的板块未参与排序"
    if excluded:
        hint += f" · 已剔除走势/资金属性板块 {len(excluded)} 个（" + "、".join(excluded) + "）"
    # 2026-12-18 审计 P2-13：概念段 3 日净额全缺时写明原因（源站只给 5/10 日）。
    if concept and not any(isinstance(r.get("net_3d"), (int, float)) for r in concept):
        hint += " · 概念段源站仅提供 5/10 日净额，3 日缺"
    elif concept and any(not isinstance(r.get("net_3d"), (int, float)) for r in concept):
        hint += " · 表中「3日 —」为源站未提供该板块 3 日净额"

    def _rows(rows: List[Dict[str, Any]], descending: bool) -> List[Dict[str, Any]]:
        return board_flow_rank(rows, all_rows, descending, 5)

    def _row_html(r: Dict[str, Any]) -> str:
        name = _esc(r.get("name") or "")
        net = r.get("net")
        cls = "up" if isinstance(net, (int, float)) and net > 0 else ("down" if isinstance(net, (int, float)) and net < 0 else "")
        # 今日涨跌幅与领涨紧跟板块名（12-16 用户要求），不再埋到第二行小字里。
        head: List[str] = []
        if isinstance(r.get("pct"), (int, float)):
            pct_txt = f"{r['pct']:+.2f}%"
            head.append(f"<span class='bp {_pct_class(pct_txt)}'>今日涨跌幅：{pct_txt}</span>")
        # 2026-12-18 审计 P1-7：读者页同样把领涨股与板块净额分列两行，涨幅取不到写「—（取数失败）」。
        leader_line = ""
        leader = str(r.get("leader") or "").strip()
        if leader:
            leader_pct = r.get("leader_pct")
            pct_txt = f" {leader_pct:+.2f}%" if isinstance(leader_pct, (int, float)) else " —（取数失败）"
            leader_line = "<div class='s'><span class='bl'>领涨股：" + _esc(leader) + pct_txt + "</span></div>"
        bits: List[str] = []
        if any(isinstance(r.get(k), (int, float)) for k in ("net_3d", "net_5d", "net_10d")):
            bits.append("3日 " + _yi(r.get("net_3d")))
            bits.append("5日 " + _yi(r.get("net_5d")))
            bits.append("10日 " + _yi(r.get("net_10d")))
        # 2026-12-23 验收补：页面与文字版同口径，尾盘Δ 缺值显式标「—」，不整项省略。
        bits.append("尾盘Δ " + _yi(r.get("tail_delta")))
        if r.get("limit_up") is not None:
            bits.append(f"涨停 {_esc(r['limit_up'])}")
        return (
            "<div class='bfr'><div class='t'>"
            f"<span class='l'><span class='n'>{name}</span>{''.join(head)}</span>"
            f"<b class='{cls}'>{_yi(net)}</b></div>"
            + leader_line
            + (f"<div class='s'>{' · '.join(bits)}</div>" if bits else "")
            + "</div>"
        )

    cols = []
    for group, label, rows in (("行业板块", "行业", industry), ("概念题材", "概念", concept)):
        if not rows:
            continue
        sub = []
        for descending, title in ((True, "净流入前5"), (False, "净流出前5")):
            body = [
                f"<div class='zh bfzh'><span>{label} · {title}</span><span>板块主力净额</span></div>"
            ]
            body.extend(_row_html(r) for r in _rows(rows, descending))
            sub.append(f"<div class='bfc'>{''.join(body)}</div>")
        # 行业段、概念段上下分开（12-16 用户再修订）；段内净流入/净流出左右并排，窄屏自动上下。
        cols.append(
            f"<div class='bfs'><div class='bfh'>{group}</div>"
            f"<div class='bfl'>{''.join(sub)}</div></div>"
        )
    return (
        "<h2>资金流向近期趋势</h2>"
        f"<p class='hint'>{hint}</p><div class='bfg'>{''.join(cols)}</div>"
    )


def _flows_html(payload: Dict[str, Any]) -> str:
    """主力资金今日动向 + 资金流向近期趋势。"""
    flows = (payload.get("extra") or {}).get("flows") or {}
    old = ""
    if flows:
        cols = []
        for label, rows in flows.items():
            body = "".join(
                f"<div class='zr'><span class='zn'>{_esc(r['name'])}</span>"
                f"<b class='{_pct_class(r['amount'])}'>{_esc(r['amount'])}</b>"
                f"<span class='zp'>{_esc(r['pct'])}</span></div>"
                for r in rows
            )
            cols.append(f"<div class='zc'><div class='zh'>{_esc(label)}</div>{body}</div>")
        old = (
            "<h2>主力资金今日动向</h2><p class='hint'>板块与个股主力净额 · 收盘定格</p>"
            f"<div class='zjg'>{''.join(cols)}</div>"
        )
    return old + _board_flow_html(payload)


def _funds_html(payload: Dict[str, Any]) -> str:
    extra = payload.get("extra") or {}
    strength = extra.get("strength") or []
    flows = extra.get("flows") or {}
    out = [_panel_html(payload)]

    strength = _strength_sorted(strength)
    if strength:
        chips = "".join(
            "<div class='st'>"
            f"<div class='st-h'><span>{_esc(x['name'])}</span>"
            f"<b class='{_pct_class(x['pct'])}'>{_esc(x['pct'])}</b></div>"
            "</div>"
            for x in strength
        )
        out.append(
            f"<h2>主线强度</h2><p class='hint'>{_strength_hint(payload, strength)}</p>"
            f"<div class='stg'>{chips}</div>"
        )

    if flows:
        cols = []
        for label, rows in flows.items():
            body = "".join(
                f"<div class='zr'><span class='zn'>{_esc(r['name'])}</span>"
                f"<b class='{_pct_class(r['amount'])}'>{_esc(r['amount'])}</b>"
                f"<span class='zp'>{_esc(r['pct'])}</span></div>"
                for r in rows
            )
            cols.append(f"<div class='zc'><div class='zh'>{_esc(label)}</div>{body}</div>")
        out.append(
            "<h2>主力资金今日动向</h2><p class='hint'>板块与个股主力净额 · 收盘定格</p>"
            f"<div class='zjg'>{''.join(cols)}</div>"
        )
    out.append(_board_flow_html(payload))
    return "".join(out)


_BRAND_RE = re.compile(r"连板网|lianban\.net", re.IGNORECASE)


def _scrub(text: Any) -> str:
    """页面上不出现来源站名：抓来的正文与标签统一换成「第三方信源」。"""
    return _BRAND_RE.sub("第三方信源", str(text if text is not None else ""))


def _signals_html(payload: Dict[str, Any]) -> str:
    """最新大盘信号：连板网按自己的指标对一段行情给出的结构判断。

    它不是当日信号——站点不定期更新这块内容，改的是内容本身，不是每天按当日
    K 线重算。所以标题不写「今日」。哪天该不该出由 post_market.py 的
    _select_signals 决定：没更新的日子 payload 里这一项是空列表，这里返回空串。
    """
    rows = ((payload.get("extra") or {}).get("signals")) or []
    if not rows:
        return ""
    items = "".join(
        f"<div class='sg'><span class='sgc'>{_esc(_scrub(r.get('chip')))}</span>"
        f"<span class='sgt'>{_esc(_scrub(r.get('text')))}</span></div>"
        for r in rows
        if r.get("chip") and r.get("text")
    )
    if not items:
        return ""
    return (
        "<h2>最新大盘信号</h2>"
        f"<div class='sgs'>{items}</div>"
    )


def _review_html(payload: Dict[str, Any]) -> str:
    """复盘正文一块，信号面与外盘由 render_sections 单独给出。

    页面顺序是盘面 → 外盘 → 信号面 → 研判 → 第三方复盘 → 对比 → 明细数据，
    几块来自不同抓取，拼在一起就再也拆不开，所以这里只出正文，位置交给页面
    决定。标题与推文的「第三方复盘」统一叫法，不在这里另起一个名字。
    """
    doc = payload.get("lianban") or {}
    text = (doc.get("ai_review") or "").strip()
    if not text:
        return ""
    # 全文照登：复盘固定两段，砍掉第二段「重点游资」等于把席位分析整段丢掉。
    # 600 字上限只是防哪天原文突然变长，目前最长 520 字，等于不截。
    body = text.strip()
    if len(body) > 600:
        body = body[:600].rstrip() + "…"
    # .quote 没有 white-space，段落间的空行会被 HTML 折成空格，两段会连成一坨，
    # 所以换行要显式转成 <br>。
    body_html = _esc(body).replace("\n\n", "<br><br>").replace("\n", "<br>")
    return (
        "<h2>第三方复盘</h2>"
        f"<div class='quote'>{body_html}</div>"
    )


# 外盘三组的显示名与顺序。期指是出稿那一刻的实时盘，和「前夜美股」差一整个
# 交易日，所以单独一行放在最后，标签里必须带报价时间。
_OVERSEAS_ORDER = (
    ("亚太", "当日亚太"),
    ("美股", "前夜美股"),
    ("期指", "今日期指目前涨跌"),
)


# 提示行只列真的印得出来的时点：2026-12-03 亚太五个市场全断，标题还写着
# 「当日亚太」，下面一片空白。
_OVERSEAS_HINT = (
    ("亚太", "当日亚太"),
    ("美股", "前夜美股"),
    ("期指", "今日期指"),
)


def overseas_order(group: Dict[str, Any]) -> int:
    """排序用：亚太 → 前夜美股 → 今日期指，认不出的排最后。"""
    label = str(group.get("label") or "").split(" · ")[0]
    for i, (word, _) in enumerate(_OVERSEAS_ORDER):
        if word in label:
            return i
    return len(_OVERSEAS_ORDER)


def overseas_label(group: Dict[str, Any]) -> str:
    """显示名：只有「亚太／美股」两个短名需要翻成带时点的说法，其余原样返回。

    期指那组的标签在 _us_overseas 里就写成了「今日期指目前涨跌（18:30）」，
    这里不能再套一层，否则时间会被吃掉。
    """
    label = str(group.get("label") or "").split(" · ")[0]
    for word, shown in _OVERSEAS_ORDER:
        if label == word:
            return shown
    return label


def _overseas_html(payload: Dict[str, Any]) -> str:
    """隔夜美股与亚太：不解释今天，只交代明天开盘前的外部底色。"""
    groups = (payload.get("extra") or {}).get("overseas") or []
    if not groups:
        return ""
    # 读者先关心今天亚洲怎么走（当日），再看昨夜美股（前夜），最后才是此刻的期指；
    # 标签把时点写在脸上，免得把隔夜的跌幅当成今天亚太的。
    rows = []
    present: set = set()
    for group in sorted(groups, key=overseas_order):
        note = str(group.get("note") or "")
        if note and not group.get("items"):
            # 休市：只报原因，不印隔了一个假期的旧数。
            rows.append(
                f"<div class='ovr'><span class='ovl'>{_esc(overseas_label(group))}</span>"
                f"<span class='ovn'>{_esc(note)}</span></div>"
            )
            present.add(overseas_order(group))
            continue
        chips = "".join(
            f"<span class='chip'><i>{_esc(x['name'])}</i>"
            f"<b class='{'up' if x['up'] else 'down'}'>{_esc(x['pct'])}</b></span>"
            for x in group["items"]
        )
        # 有数也有休市说明：2026-11-28 起，亚太那一组可能一部分市场开了、
        # 一部分没开。说明跟在数字后面，不占掉这一组的位置。
        if note:
            chips += f"<span class='ovn'>{_esc(note)}</span>"
        rows.append(
            f"<div class='ovr'><span class='ovl'>{_esc(overseas_label(group))}</span>{chips}</div>"
        )
        present.add(overseas_order(group))
    if not rows:
        return ""
    hint = " · ".join(
        shown for i, (_, shown) in enumerate(_OVERSEAS_HINT) if i in present
    )
    return (
        f"<h2>外盘参考</h2><p class='hint'>{_esc(hint)}</p>"
        f"<div class='ovg'>{''.join(rows)}</div>"
    )


def render_sections(payload: Dict[str, Any]) -> Dict[str, str]:
    """``{"funds", "review", "signals", "overseas"}`` — empty when a source is missing."""
    try:
        panel = _panel_html(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"panel render failed: {exc}", file=sys.stderr)
        panel = ""
    try:
        strength = _strength_html(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"strength render failed: {exc}", file=sys.stderr)
        strength = ""
    try:
        flows = _flows_html(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"flows render failed: {exc}", file=sys.stderr)
        flows = ""
    try:
        review = _review_html(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"review render failed: {exc}", file=sys.stderr)
        review = ""
    try:
        signals = _signals_html(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"signals render failed: {exc}", file=sys.stderr)
        signals = ""
    try:
        overseas = _overseas_html(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"overseas render failed: {exc}", file=sys.stderr)
        overseas = ""
    return {
        "panel": panel,
        "strength": strength,
        "flows": flows,
        "review": review,
        "signals": signals,
        "overseas": overseas,
    }


if __name__ == "__main__":
    sys.exit(main())
