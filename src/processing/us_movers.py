"""美股异动：按交易所分取的市值池，加一张能改的映射表。

这块原来完全由连板网早盘页决定：它挑哪六只、归到哪个题材，我们就印哪六只。
2026-12-08 它改版丢了映射里的热度，就是一个现成的教训——别人的黑盒，
它一改我们就只能干看着。

池子按与 A 股的联动强度分三块，去重合并：

- **纳斯达克市值前 200**（含纳斯达克 100 全部——纳指 100 市值都足够大，
  必在前 200 内）；
- **纽交所市值前 100**；
- **手工精选池**（CURATED）：费城半导体里市值不够进前 200 的中小票、
  半导体 ETF、几只热门中概。这些市值进不了自动池，但对 A 股映射意义大。

为什么不取全市场：2026-12-08 实测市值前 300 里 NYSE 218 只、NASDAQ 66 只、
AMEX 16 只。按只数 NASDAQ 只占 22%，但按市值占 48.7%——因为大科技都在
纳斯达克，单只体量顶纽交所一堆。半导体、算力、中概这些对 A 股映射最强的票
基本都在纳斯达克，平均到“300 只里随便取”就被稀释了。分交易所定配额，
才能把纳斯达克的权重补回来。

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

# 分交易所的市值配额。2026-12-08 用户拍定：只取与 A 股联动明显的部分，
# 不追全市场。
NASDAQ_SIZE = 200
NYSE_SIZE = 100
# 每页固定 20 条（num 参数无效，实测传 100 也只回 20）。凑够 200+100 大约
# 需要翻到市值前 820，即 41 页；留余量到 60 页。
PAGE_SIZE = 20
MAX_PAGES = 80
# CI 的出口 IP 会被新浪抛空页，也会将单页拖到 10 秒。空页不等于到尾，得重试。
RETRIES = 3
RETRY_BACKOFF = 2.0
PAGE_SPACING = 0.4
# 代码表多久重建一次。市值排名不会天天大改，一周足够，也避开天天翻 40 多页。
UNIVERSE_TTL_DAYS = 7

CST = timezone(timedelta(hours=8))

# 指数/债券/商品 ETF 不进池子。
#
# 2026-12-08 发现：按市值（其实是 AUM）取前 200，QQQ、VXUS、ITOT、IEMG、
# BNDX、GOVT、TQQQ、IBIT、SOXX、SCHD、VGT 这些 ETF 全都混在里面，
# 占掉了真公司的名额。ETF 是一篮子，它跌 3% 只说明整个板块或整个市场在动，
# 落到 A 股题材上没有指向性；唯一有用的是半导体 ETF，那两只在 CURATED 里单列。
#
# 接口的 category 字段靠不住（QQQ 被标成“股权”），只能按代码 + 名称双保险。
# 代码名单是 2026-12-08 实测市值前 820 里出现的全部 ETF，名称规则抓“ETF”字样
# 兵为新增。没列到的 ETF 漏进来也不致命：它们波动小，很少能过 3% 门槛。
INDEX_ETF_CODES: frozenset = frozenset({
    "qqq", "qqqm", "spym", "iefa", "vxus", "iemg", "itot", "ixus",
    "bndx", "vcsh", "vong", "vonv", "jepq", "govt", "soxx", "ibit",
    "vug", "vgt", "schd", "acwi", "acwx", "emxc", "tqqq", "vymi",
    "vtip", "igsb", "igib", "usig", "rdvy", "cibr", "vmbs", "dgrw", "vtwo",
})


def is_index_etf(code: str, name: str = "") -> bool:
    """指数/债券 ETF 判定。名称里的 “ETF” 字样是兵为新增的保险。

    杠杆 ETF（SOXL/SOXS）在 CURATED 里单列渲染，不能被这里当成
    指数 ETF 踢掉——它们名字也带 “ETF”，但那是单列的标记，不是要剔除的理由。
    """
    if code in ETF_CODES:
        return False
    if code in INDEX_ETF_CODES:
        return True
    return "ETF" in (name or "").upper()


# 外盘重要 ETF：不参与个股排序（2026-12-08 用户拍定），也不设涨跌幅门槛
# （2026-12-11 用户拍定「三组分列三行，不受涨跌幅限制，始终出现」）。
#
# 三组各一行：
# - 半导体三倍（SOXL/SOXS）：A 股半导体板块情绪的现成参照；
# - 富时中国50三倍（YINN/YANG）：标的是在港上市的 50 只中资股，不是 A 股；
# - 沪深300（CHAU 2 倍做多 / CHAD 1 倍做空）：唯一贴 A 股宽基的一对，
#   但杠杆不对称（2 倍 vs 1 倍），名称里保留倍数，不让读者当成对称的一对。
#
# 组内顺序就是声明顺序，不按当天涨跌重排：位置每天一样，才好和昨天比。
ETF_GROUPS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("半导体三倍", ("soxl", "soxs")),
    ("富时中国50三倍", ("yinn", "yang")),
    ("沪深300", ("chau", "chad")),
)
ETF_CODES: frozenset = frozenset(code for _title, codes in ETF_GROUPS for code in codes)
ETF_GROUP_OF: Dict[str, str] = {code: title for title, codes in ETF_GROUPS for code in codes}
ETF_ORDER: Dict[str, Tuple[int, int]] = {
    code: (gi, ci)
    for gi, (_title, codes) in enumerate(ETF_GROUPS)
    for ci, code in enumerate(codes)
}

# 手工精选池：市值不够大、但对 A 股映射意义大的票。
# 费城半导体里进不了纳斯达克前 200 的中小票、半导体 ETF、几只热门中概。
CURATED: Tuple[str, ...] = (
    # 费半里的中小市值成分（大市值的那几只自动池已经覆盖）
    "on", "mrvl", "nxpi", "adi", "qrvo", "swks", "ter", "mksi", "slab",
    "amkr", "onto", "crus", "cohu", "acls", "diod", "form", "klic",
    # 半导体链补充
    "sndk", "wdc", "stx", "arm", "crdo", "alab", "anet", "fn", "cohr",
    # 半导体 ETF（A 股半导体板块情绪的现成参照）
    "soxl", "soxs",
    # 中国方向杠杆（YINN/YANG/CHAU/CHAD）：YINN、YANG 标的是富时中国50（在港
    # 上市的 50 只中资股），不是富时中国A50；CHAU/CHAD 标的是沪深300，
    # 分别 2 倍做多、1 倍做空。
    # 2026-12-11 用户要求进「外盘重要ETF」块，名称按新浪原文印，
    # 不改成「A50」这种会误导标的的简称。
    "yinn", "yang", "chau", "chad",
    # 算力硬件
    "vrt", "smci", "dell",
    # 核电与新能源车
    "oklo", "smr", "rivn",
    # 热门中概（纽交所与纳斯达克都有，市值不够大的几只在这里兼底）
    "baba", "pdd", "jd", "ntes", "bidu", "tcom", "nio", "xpev", "li",
    "bili", "iq", "tme", "yumc", "zm", "futu", "tigr",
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
        # 键统一小写：池子、`_LINE_RE`、map 三处任一大写，都会静默变成无映射。
        # 小写化在这里做一次，下游 `rank_movers` 只需对查询侧小写化。
        return {str(k).lower(): [str(x) for x in (v or [])] for k, v in raw.items()}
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
    """旧格式（只有 codes）当过期处理，让它按新口径重建。

    ``names`` 键缺失也算旧格式：2026-12-08 那份缓存有 codes 没有 names，
    于是 ``load_names()`` 一直是空表，注入的检索词全成了股票代码（``MU``、
    ``COIN``），拿去英文源搜召回极差。只判日期的话要等 TTL 七天才会重建，
    这七天就白跑。注意判的是「键在不在」，不是「表空不空」：源站真不给
    name 时不该每天翻 46 页重建一次。
    """
    if not doc or not doc.get("nasdaq") or not doc.get("nyse"):
        return False
    if "names" not in doc:
        return False
    try:
        built = datetime.strptime(str(doc.get("built_at") or ""), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    age = (datetime.now(CST).date() - built).days
    return 0 <= age <= UNIVERSE_TTL_DAYS


def _write_universe(
    nasdaq: List[str], nyse: List[str], pages: int, names: Optional[Dict[str, str]] = None
) -> None:
    try:
        UNIVERSE_PATH.parent.mkdir(parents=True, exist_ok=True)
        UNIVERSE_PATH.write_text(
            json.dumps(
                {
                    "built_at": datetime.now(CST).strftime("%Y-%m-%d"),
                    "source": "sina us stock list, sorted by market cap",
                    "nasdaq": nasdaq,
                    "nyse": nyse,
                    # 英文名单独存一份：异动要拿它去 Google News 搜，
                    # 中文名（闪迪）搜不出英文报道。
                    "names": names or {},
                    "pages_scanned": pages,
                    "count": len(nasdaq) + len(nyse),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001 - 缓存写不了就用内存里的
        logger.warning("US movers universe not saved (%s): %s", UNIVERSE_PATH, exc)


async def _fetch_universe(
    client: httpx.AsyncClient,
) -> Tuple[List[str], List[str], int, Dict[str, str]]:
    """市值降序翻页，按交易所分别收到配额为止。返回 (纳斯达克, 纽交所, 翻了几页)。

    2026-12-08 在 CI 里翻到第 9 页就停了，结果是纳斯达克只收到 37/200。原因有两层：
    一是那页返回了空 data（新浪在 CI 的出口 IP 上会这样），二是
    `if not rows: break` 当时**没有任何日志**，于是一个中途的空页看起来像“已经到尾”。

    现在每页最多试 RETRIES 次，空页和异常都算失败；真正放弃时必须留下日志，
    不允许再有“静默停在第 9 页”这种事。
    """
    nasdaq: List[str] = []
    nyse: List[str] = []
    names: Dict[str, str] = {}
    seen = set()
    pages = 0
    for page in range(1, MAX_PAGES + 1):
        rows: Optional[List[Dict[str, Any]]] = None
        for attempt in range(1, RETRIES + 1):
            try:
                response = await client.get(LIST_URL.format(page=page), headers=HEADERS)
                response.raise_for_status()
                match = re.search(r"x\((.*)\);?\s*$", response.text, re.S)
                if not match:
                    logger.warning("US movers universe page %d: unexpected payload", page)
                    rows = None
                else:
                    rows = json.loads(match.group(1)).get("data") or []
                    if rows:
                        break
                    logger.warning(
                        "US movers universe page %d empty (attempt %d/%d)",
                        page, attempt, RETRIES,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "US movers universe page %d failed (attempt %d/%d): %s",
                    page, attempt, RETRIES, exc,
                )
                rows = None
            if attempt < RETRIES:
                await asyncio.sleep(RETRY_BACKOFF * attempt)
        if not rows:
            # 这里必须有声音：它是“池子没抓全”的唯一证据。
            logger.warning(
                "US movers universe stopped at page %d after %d attempts; "
                "nasdaq %d/%d, nyse %d/%d",
                page, RETRIES, len(nasdaq), NASDAQ_SIZE, len(nyse), NYSE_SIZE,
            )
            break
        pages = page
        for row in rows:
            code = str(row.get("symbol") or "").strip().lower()
            market = str(row.get("market") or "").strip().upper()
            if not code or code in seen:
                continue
            if is_index_etf(code, str(row.get("name") or "")):
                continue
            name = str(row.get("name") or "").strip()
            if market == "NASDAQ" and len(nasdaq) < NASDAQ_SIZE:
                nasdaq.append(code)
                seen.add(code)
                if name:
                    names[code] = name
            elif market == "NYSE" and len(nyse) < NYSE_SIZE:
                nyse.append(code)
                seen.add(code)
                if name:
                    names[code] = name
        if len(nasdaq) >= NASDAQ_SIZE and len(nyse) >= NYSE_SIZE:
            break
        await asyncio.sleep(PAGE_SPACING)
    if len(nasdaq) < NASDAQ_SIZE or len(nyse) < NYSE_SIZE:
        logger.warning(
            "US movers universe short: nasdaq %d/%d, nyse %d/%d after %d pages",
            len(nasdaq), NASDAQ_SIZE, len(nyse), NYSE_SIZE, pages,
        )
    return nasdaq, nyse, pages, names


async def rebuild_universe(
    client: httpx.AsyncClient,
) -> Tuple[List[str], List[str], int, Dict[str, str]]:
    """强制重建市值池并写缓存，不看 TTL。供定时任务调用。

    与 `load_universe()` 的区别只在于不读缓存、不管新不新；拉取和写盘的逻辑是同一份，
    不另写一份。没凑够配额时由调用方决定要不要写，这里只返回结果。
    """
    return await _fetch_universe(client)


async def load_universe(client: httpx.AsyncClient) -> List[str]:
    """纳斯达克配额 ∪ 纽交所配额 ∪ 手工池，去重。自动部分优先用缓存。"""
    doc = _read_universe()
    if _universe_fresh(doc):
        auto = [str(c) for c in (doc.get("nasdaq") or [])] + [str(c) for c in (doc.get("nyse") or [])]
    else:
        nasdaq, nyse, pages, names = await _fetch_universe(client)
        auto = list(nasdaq) + list(nyse)
        if auto:
            _write_universe(nasdaq, nyse, pages, names)
        elif doc and (doc.get("nasdaq") or doc.get("nyse")):
            # 重建失败但有旧表：用旧的，总比只剩手工池强
            logger.warning("US movers universe rebuild failed; reusing the cached list")
            auto = [str(c) for c in (doc.get("nasdaq") or [])] + [str(c) for c in (doc.get("nyse") or [])]
        else:
            logger.warning("US movers universe empty; falling back to the curated list only")
    merged: List[str] = []
    seen = set()
    for code in auto + list(CURATED):
        if code and code not in seen:
            seen.add(code)
            merged.append(code)
    return merged


# 公司名里的法定后缀。拿去 Google News 搜时这些词只添噪：
# “SanDisk Corp” 不如 “SanDisk”，“Tesla Inc” 不如 “Tesla”。
_NAME_SUFFIX = re.compile(
    r"\s+(Inc|Corp|Corporation|Ltd|Limited|PLC|plc|Co|Company|Holdings?|Group|"
    r"S\.A\.|N\.V\.|AG|SE|Trust|Class [A-Z]|American Depositary Shares)\.?.*$",
    re.I,
)


# 异动驱动新闻的时间窗与取舍（2026-12-08 用户拍定）。
# 定义只这一处，main.py 从这里导入——两份常量迟早会漂移。
#
# 24 小时覆盖美股盘后、盘前、盘中三个时段；盘后财报对应北京 05:00-06:00，
# 那是「开盘前 3 小时」会漏掉的一段。
MOVER_WINDOW_HOURS = 24
# 同一只票最多留 2 条，按发布时间升序取最早的——最早那条最接近驱动源头。
# 不是「最相关」：相关度没有可比的尺子，时间有。
MOVER_MAX_PER_QUERY = 2


def filter_mover_items(items, mover_queries, *, window_hours=MOVER_WINDOW_HOURS,
                       max_per_query=MOVER_MAX_PER_QUERY, now=None):
    """异动条目过时间窗口，同一查询最多留 max_per_query 条（最早优先）。

    返回 (kept, stats)。stats 按 query 记 recalled / in_window / kept 三个数，
    命中率就是这三个数的比例，不另外算。

    为什么在这里筛而不在 query 里限时间：Google News 的时间语法粗糙，
    而且一旦写进 query，同一只票就没法区分“召回了多少”与“过窗口后剩多少”，
    命中率就没法量。。放在这里筛，两个数都能落盘。

    不是异动 query 回来的条目原样放行，不动其他板块。
    """
    if not mover_queries:
        return list(items), {}
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=window_hours)
    kept = []
    buckets = {}
    stats = {}
    for item in items:
        query = (item.metadata or {}).get("gn_query")
        if query not in mover_queries:
            kept.append(item)
            continue
        row = stats.setdefault(query, {"recalled": 0, "in_window": 0, "kept": 0})
        row["recalled"] += 1
        stamp = item.published_at
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if stamp < cutoff:
            continue
        row["in_window"] += 1
        buckets.setdefault(query, []).append((stamp, item))
    for query, pairs in buckets.items():
        # 升序：最早那条最接近驱动源头，后面都是解读。
        pairs.sort(key=lambda pair: pair[0])
        for _stamp, item in pairs[:max_per_query]:
            kept.append(item)
            stats[query]["kept"] += 1
    return kept, stats


def clean_company_name(name: str) -> str:
    """把 "SanDisk Corp" 洗成 "SanDisk"。空字串原样返回。"""
    text = str(name or "").strip()
    if not text:
        return ""
    return _NAME_SUFFIX.sub("", text).strip(" ,.")


def load_names() -> Dict[str, str]:
    """从池子缓存读出英文公司名（代码 → 名）。

    读不到就返回空表，不编一个名字出来。没名字时异动就用代码搜。
    """
    doc = _read_universe() or {}
    raw = doc.get("names") or {}
    return {str(k): str(v) for k, v in raw.items() if v}


def rank_movers(rows: Dict[str, Dict[str, Any]], mapping: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """个股取前 TOP_N，杠杆 ETF 单列排最后。纯函数，方便单测。

    返回的每一项带 ``kind``：``stock`` 或 ``etf``。调用方据此分两行印。
    """
    stocks: List[Tuple[str, Dict[str, Any]]] = []
    etfs: List[Tuple[str, Dict[str, Any]]] = []
    for code, row in rows.items():
        try:
            pct = float(row.get("pct") or 0.0)
        except (TypeError, ValueError):
            continue
        key = str(code).lower()
        # ETF 是固定参照，不设涨跌幅门槛（2026-12-11 用户拍定）：它们每天都该在，
        # 动 1% 也是当天的事实。个股仍按 MIN_ABS_PCT 筛异动。
        if key not in ETF_CODES and abs(pct) < MIN_ABS_PCT:
            continue
        (etfs if key in ETF_CODES else stocks).append((code, row))
    stocks.sort(key=lambda item: abs(float(item[1]["pct"])), reverse=True)
    # ETF 不按涨跌重排：位置每天固定（做多在前、做空在后），读者不用重新认左右。
    etfs.sort(key=lambda item: ETF_ORDER.get(str(item[0]).lower(), (99, 99)))

    out: List[Dict[str, Any]] = []
    for kind, bucket, limit in (("stock", stocks, TOP_N), ("etf", etfs, None)):
        for code, row in bucket[:limit]:
            out.append(
                {
                    "us": str(row.get("name") or code),
                    "code": code,
                    "pct": float(row["pct"]),
                    "kind": kind,
                    # 分组只对 ETF 有意义：渲染层据此把三组拆成三行。
                    "group": ETF_GROUP_OF.get(str(code).lower(), "") if kind == "etf" else "",
                    "themes": [{"name": name, "rank": 0} for name in mapping.get(str(code).lower(), [])],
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
    # 门槛只对个股生效（ETF 是固定参照，免门槛），所以分开报数：
    # 只写「N 条过门槛」会把免门槛进来的 ETF 也算进去，事后看不出是哪条路径。
    logger.warning(
        "US movers: %d quoted, %d out (%d stocks gated at %.1f%%, %d ETFs ungated)",
        len(rows),
        len(movers),
        sum(1 for m in movers if m["kind"] == "stock"),
        MIN_ABS_PCT,
        sum(1 for m in movers if m["kind"] == "etf"),
    )
    if movers:
        missing = [m["us"] for m in movers if m["kind"] == "stock" and not m["themes"]]
        if missing:
            logger.warning("US movers without a theme: %s", "、".join(missing))
        logger.warning(
            "US movers split: %d stocks, %d leveraged ETFs (kept out of the ranking)",
            sum(1 for m in movers if m["kind"] == "stock"),
            sum(1 for m in movers if m["kind"] == "etf"),
        )
    return movers or None
