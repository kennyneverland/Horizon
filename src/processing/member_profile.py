"""Main-business profiles for theme members, used by the re-rank pass.

lianban ranks a theme's members by three-month relative strength, so a theme's
leading names can be companies whose business has nothing to do with the theme:
景观设计 sitting in 算力租赁, 有线电视 in 国产芯片. A bare name gives the model
nothing to judge that on, so the re-rank pass is handed each member's main
business line.

Source is Eastmoney's F10 business breakdown: the latest report period's
revenue split by product. One GET per stock, cached for the run, and a failed
lookup leaves the name unannotated rather than dropping it.
"""

import asyncio
import atexit
import base64
import gzip
import json
import logging
import os
import re
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

PROFILE_URL = (
    "https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code={code}"
)
THS_URL = (
    "https://basic.10jqka.com.cn/fuyao/f10_stock_index/concept/v1/"
    "theme_key_points?subject={subject}"
)
# 2027-01-02 B1：同花顺 F10 经营分析「主营构成（按产品）」接口（页面 operate.html 的异步数据源）。
THS_OPERATE_URL = (
    "https://basic.10jqka.com.cn/basicapi/operate/index/v1/product_index_query/"
)
# 同花顺市场号：沪市 17，深市 33。
THS_MARKET = {"6": "17", "0": "33", "3": "33"}
FETCH_TIMEOUT = 8.0
FETCH_CONCURRENCY = 3
# How many of a theme's members to annotate. Set to the full list the model
# sees: a name alone cannot tell 景观设计 from 算力租赁, and a partially
# annotated list would bias the pick toward whichever names carry a profile.
ANNOTATE_LIMIT = 120
# Only products above this revenue share are worth naming.
MIN_RATIO = 0.10
MAX_ITEMS = 3

# One digest re-fetches the same names across themes, and the same themes
# recur day after day: on 2026-11-20 a single run asked for roughly 550
# profiles in seven batches, most of them repeats of the previous run's
# themes. The F10 endpoint rate-limits, so every lookup that succeeded is
# kept on disk in four shards and reused until the quarterly report moves.
CACHE_DIR = Path("data/member_profiles")
CACHE_SHARDS = 4
# Main-business mix follows the quarterly report, so a month is the longest a
# profile can be trusted; the weekly refresh tops up whatever expires.
CACHE_TTL_DAYS = 30
# A lookup that came back empty is recorded for a day only: caching it for a
# month would keep the name unannotated long after the endpoint recovered.
EMPTY_TTL_DAYS = 1

_CODE_RE = re.compile(r"(\d{6})")
_MAIN_BIZ_RE = re.compile(
    r"[^。；]{0,60}(?:主要从事|核心业务为|主营业务为|专注于)[^。；]{0,140}。"
)
# F10 lines that carry no business information; a company reporting only
# "销售商品99.9%" tells the re-rank nothing, so the THS fallback is used.
_USELESS = ("销售商品", "其他", "主营业务", "商品销售")


def stock_code(member: str) -> Optional[str]:
    """Pull the six-digit code out of a member string, or None."""
    match = _CODE_RE.search(str(member or ""))
    return match.group(1) if match else None


def market_code(code: str) -> str:
    """Eastmoney's market prefix: SH for 6xx, SZ for 0xx/3xx, BJ otherwise."""
    if code.startswith("6"):
        return "SH" + code
    if code.startswith(("0", "3")):
        return "SZ" + code
    return "BJ" + code


def parse_profile(payload: Dict[str, object]) -> str:
    """Turn an F10 payload into '云计算66.8%、通信设备33.0%' or ''.

    Both breakdowns are read and the richer one wins. Product level is not
    reliably finer: on 2026-11-19, of the names whose payload carried both,
    84% reported a single product line that was itself an industry bucket
    ("电子行业100.0%", "软件与信息技术服务业100.0%"), while their industry
    breakdown named 服务器类收入92.5% or AIDC业务53.3%. A single coarse line
    also reads as full revenue concentration, which is how 许继电气
    ("电气机械及器材制造业100.0%") scored 1.00 and outranked every real
    data-centre name in the shortlist. Ties go to the industry breakdown for
    the same reason.
    """
    rows = payload.get("zygcfx") or []
    if not isinstance(rows, list) or not rows:
        return ""
    dated = [row for row in rows if isinstance(row, dict) and row.get("REPORT_DATE")]
    if not dated:
        return ""
    latest = max(str(row["REPORT_DATE"])[:10] for row in dated)
    breakdowns: Dict[str, str] = {}
    for op_type in ("1", "2"):
        picked = [
            row
            for row in dated
            if str(row.get("REPORT_DATE"))[:10] == latest
            and str(row.get("MAINOP_TYPE")) == op_type
        ]
        if not picked:
            continue
        picked.sort(key=lambda row: -float(row.get("MBI_RATIO") or 0))
        parts = []
        for row in picked:
            ratio = float(row.get("MBI_RATIO") or 0)
            name = str(row.get("ITEM_NAME") or "").strip()
            if not name or ratio < MIN_RATIO:
                continue
            parts.append(f"{name}{ratio * 100:.1f}%")
            if len(parts) >= MAX_ITEMS:
                break
        if parts and not (
            len(parts) == 1 and any(word in parts[0] for word in _USELESS)
        ):
            breakdowns[op_type] = "、".join(parts)
    if not breakdowns:
        return ""
    return max(
        breakdowns.items(), key=lambda item: (len(item[1].split("、")), item[0] == "2")
    )[1]


def parse_ths(payload: Dict[str, object]) -> str:
    """Pull the main-business sentence out of THS theme key points.

    Used only when the F10 breakdown says nothing useful. The key points are
    prose about what the company does, so a sentence anchored on 主要从事 /
    主营业务为 is the closest thing to a business line.
    """
    items = payload.get("data") or []
    if not isinstance(items, list):
        return ""
    text = " ".join(
        str(item.get("content") or "") for item in items if isinstance(item, dict)
    )
    match = _MAIN_BIZ_RE.search(text)
    if match:
        return match.group(0).strip()[:120]
    for item in items:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content") or "").strip()
        if len(content) >= 20:
            return content[:120]
    return ""


def parse_ths_operate(payload: Dict[str, object]) -> str:
    """同花顺 F10 经营分析-主营构成（按产品）→ '光通信收发模块98.9%、其他1.0%'。

    2027-01-02 B1：与东财 parse_profile 同口径，取最新报告期、按产品收入占比
    从高到低、只留占比 >= MIN_RATIO 的前 MAX_ITEMS 项；取不到返回空串。
    """
    if not isinstance(payload, dict) or payload.get("status_code") not in (0, None):
        return ""
    product = next(
        (
            x
            for x in (payload.get("data") or [])
            if isinstance(x, dict) and x.get("analysis_type") == "product"
        ),
        None,
    )
    if not product:
        return ""
    periods = product.get("time_operate_index_item_list") or []
    if not isinstance(periods, list) or not periods:
        return ""
    latest = max(periods, key=lambda x: str((x or {}).get("time") or ""))
    rows = []
    for item in (latest or {}).get("product_index_item_list") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("product_name") or "").strip()
        ratio = 0.0
        for a in item.get("index_analysis_list") or []:
            if isinstance(a, dict) and a.get("index_id") == "income":
                try:
                    ratio = float(a.get("account") or 0)
                except (TypeError, ValueError):
                    ratio = 0.0
                break
        if name and ratio >= MIN_RATIO:
            rows.append((name, ratio))
    rows.sort(key=lambda x: -x[1])
    return "、".join(f"{name}{ratio * 100:.1f}%" for name, ratio in rows[:MAX_ITEMS])


class ProfileCache:
    """Sharded on-disk store: code -> profile, with the date it was fetched.

    A missing shard is a cold cache, not an error, so reads stay silent; a
    write failure is logged once, because a read-only checkout still has to
    produce a digest. Set ``HORIZON_MEMBER_PROFILE_CACHE=0`` to bypass the
    disk layer entirely.
    """

    def __init__(
        self,
        directory: Optional[Path | str] = None,
        *,
        shards: int = CACHE_SHARDS,
        ttl_days: int = CACHE_TTL_DAYS,
    ) -> None:
        self.directory = Path(directory) if directory else CACHE_DIR
        self.shards = max(int(shards), 1)
        self.ttl_days = ttl_days
        self.enabled = os.environ.get(
            "HORIZON_MEMBER_PROFILE_CACHE", "1"
        ).strip().lower() not in ("0", "false", "no", "off")
        self._items: Dict[int, Dict[str, Dict[str, str]]] = {}
        self._dirty: set[int] = set()
        self._write_failed = False
        # The digest is a one-shot CLI run, so the process exiting is the one
        # moment every caller agrees the lookups are over. Hooking it here
        # keeps the write out of the enrichment path: no caller has to know
        # the cache exists for it to be persisted.
        atexit.register(self.flush)

    def _shard_of(self, code: str) -> int:
        digits = "".join(ch for ch in str(code) if ch.isdigit())
        return int(digits or 0) % self.shards

    def _path(self, shard: int) -> Path:
        return self.directory / f"p{shard}.json.gz.b64"

    def _load(self, shard: int) -> Dict[str, Dict[str, str]]:
        if shard in self._items:
            return self._items[shard]
        items: Dict[str, Dict[str, str]] = {}
        if self.enabled:
            path = self._path(shard)
            try:
                raw = base64.b64decode(path.read_text(encoding="ascii"))
                payload = json.loads(gzip.decompress(raw).decode("utf-8"))
                if isinstance(payload, dict) and isinstance(payload.get("items"), dict):
                    items = payload["items"]
            except FileNotFoundError:
                pass
            except Exception as exc:  # noqa: BLE001 - a bad shard must not stop a digest
                logger.warning("Member profile shard %s unreadable: %s", path, exc)
        self._items[shard] = items
        return items

    def get(self, code: str) -> Optional[str]:
        """Cached profile, "" when the lookup was known to come back empty.

        ``None`` means a miss: never fetched, or older than the TTL. The two
        are kept apart because an empty result is a fact worth remembering
        for a day, while an expired one has to be asked again.
        """
        if not self.enabled:
            return None
        entry = self._load(self._shard_of(code)).get(str(code))
        if not isinstance(entry, dict):
            return None
        try:
            stamp = date.fromisoformat(str(entry.get("t") or ""))
        except ValueError:
            return None
        age = (date.today() - stamp).days
        profile = str(entry.get("p") or "")
        limit = self.ttl_days if profile else EMPTY_TTL_DAYS
        if age < 0 or age > limit:
            return None
        return profile

    def put(self, code: str, name: str, profile: str, source: str) -> None:
        """Record one lookup, successful or not, for the next run."""
        if not self.enabled:
            return
        shard = self._shard_of(code)
        self._load(shard)[str(code)] = {
            "n": str(name or ""),
            "p": str(profile or ""),
            "g": segment_of(profile),
            "s": str(source or ""),
            "t": date.today().isoformat(),
        }
        self._dirty.add(shard)

    def flush(self) -> int:
        """Write the shards this run touched; returns how many were written."""
        if not self.enabled or not self._dirty:
            return 0
        written = 0
        for shard in sorted(self._dirty):
            path = self._path(shard)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                payload = {"v": 1, "items": self._items.get(shard) or {}}
                blob = gzip.compress(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
                )
                path.write_text(base64.b64encode(blob).decode("ascii"), encoding="ascii")
                written += 1
            except Exception as exc:  # noqa: BLE001 - read-only checkout
                if not self._write_failed:
                    logger.warning("Member profile cache not written (%s): %s", path, exc)
                    self._write_failed = True
        self._dirty.clear()
        if written:
            logger.warning("Member profile cache: %d shard(s) written", written)
        return written


class MemberProfiles:
    """Main-business strings for theme members, cached by stock code.

    Keyed by code rather than by the member string: the same company appears
    under several themes and the label around its ticker is not always
    spelled the same way, which is how one run ended up fetching the same
    names again in a later batch.
    """

    def __init__(
        self,
        *,
        timeout: float = FETCH_TIMEOUT,
        concurrency: int = FETCH_CONCURRENCY,
        cache: Optional[ProfileCache] = None,
    ):
        self.timeout = timeout
        self.concurrency = max(concurrency, 1)
        self.cache = cache if cache is not None else ProfileCache()
        self._cache: Dict[str, str] = {}
        self._names: Dict[str, str] = {}

    def _fetch(self, code: str) -> Tuple[str, str]:
        """2027-01-02 B1：同花顺主营构成（按产品）主源；失败回落东财 F10；再回落同花顺 key points。"""
        try:
            profile = self._fetch_ths_operate(code)
        except Exception as exc:  # noqa: BLE001 - 主源失败按既有兜底链走
            logger.warning("THS operate profile failed for %s: %s", code, exc)
            profile = ""
        if profile:
            return profile, "ths_operate"
        profile = self._fetch_f10(code)
        if profile:
            return profile, "f10"
        return self._fetch_ths(code), "ths"

    def _fetch_ths_operate(self, code: str) -> str:
        """同花顺 F10 经营分析-主营构成（按产品）。"""
        market = THS_MARKET.get(code[:1])
        if not market:
            return ""
        query = urllib.parse.urlencode(
            {
                "code": code,
                "market": market,
                "type": "stock",
                "timeField": "date",
                "analysisTypes": "product",
                "sortIndex": "income",
                "currency": "CNY",
                "account": "1",
                "yoy": "1",
                "level": "1",
                "child": "1",
                "expands": "product_introduction",
                "locale": "zh_CN",
            }
        )
        request = urllib.request.Request(
            f"{THS_OPERATE_URL}?{query}",
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
                ),
                "Referer": f"https://basic.10jqka.com.cn/{code}/operate.html",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
        return parse_ths_operate(payload)

    def _fetch_f10(self, code: str) -> str:
        request = urllib.request.Request(
            PROFILE_URL.format(code=market_code(code)),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
                ),
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            body = response.read()
            # The endpoint gzips some responses regardless of what was asked
            # for, so the header is the only reliable signal.
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
        payload = json.loads(body.decode("utf-8", "replace"))
        # Under load it answers {"status": -1, "message": "股票代码不合法"} for
        # codes that are perfectly valid; treat it as a transient failure so the
        # caller retries instead of caching an empty profile.
        if isinstance(payload, dict) and payload.get("status") == -1:
            raise ValueError(str(payload.get("message") or "rejected"))
        return parse_profile(payload)

    def _fetch_ths(self, code: str) -> str:
        """THS theme key points, for names the F10 breakdown does not describe."""
        market = THS_MARKET.get(code[:1])
        if not market:
            return ""
        request = urllib.request.Request(
            THS_URL.format(subject=f"{market}-{code}"),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
                ),
                "Referer": f"https://basic.10jqka.com.cn/{code}/concept.html",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
        if isinstance(payload, dict) and payload.get("status_code") not in (0, None):
            raise ValueError("theme key points rejected")
        return parse_ths(payload)

    async def annotate(self, members: List[str]) -> Dict[str, str]:
        """Map member string -> '主营构成', for the ones that could be fetched."""
        targets = [m for m in members[:ANNOTATE_LIMIT] if stock_code(m)]
        missing: List[str] = []
        # One batch can name the same company twice under different labels
        # (the theme page and the heat list spell it differently); the code,
        # not the label, decides whether a lookup is still needed.
        queued: set[str] = set()
        for member in targets:
            code = stock_code(member) or ""
            if not code:
                continue
            self._names[code] = member
            if code in self._cache or code in queued:
                continue
            queued.add(code)
            # The disk layer answers most of the repeat asks: the same theme
            # returns on later days, and its members do not change.
            cached = self.cache.get(code)
            if cached is not None:
                self._cache[code] = cached
                continue
            missing.append(member)
        semaphore = asyncio.Semaphore(self.concurrency)

        async def run(member: str) -> None:
            code = stock_code(member)
            if not code:
                return
            async with semaphore:
                profile, source = "", ""
                # The endpoint intermittently answers with an empty body under
                # load (three of twenty on a first pass, all of them fine on a
                # retry), so a single attempt would silently thin the list.
                for attempt in range(3):
                    try:
                        profile, source = await asyncio.to_thread(self._fetch, code)
                        break
                    except Exception as exc:  # noqa: BLE001 - name still works alone
                        if attempt == 2:
                            logger.warning("Profile fetch failed for %s: %s", code, exc)
                        else:
                            await asyncio.sleep(0.4 * (attempt + 1))
                self._cache[code] = profile
                # An empty answer is recorded too: it is a fact with a short
                # life, and re-asking every run is what the limiter punishes.
                self.cache.put(code, self._names.get(code, member), profile, source)

        if missing:
            await asyncio.gather(*(run(member) for member in missing))
            hits = sum(1 for member in missing if self._cache.get(stock_code(member) or ""))
            # 旧文案「25/25 fetched for 100 requested」被读成「只取到 25%」，
            # 2026-12-10 的评估据此判成取数上限配置问题。实际那 100 只里 75 只
            # 走缓存、25 只新抓且全部命中，一只都没少。文案自己把三段说清楚。
            cached_hits = len(targets) - len(missing)
            logger.warning(
                "Member profiles: %d/%d ready (%d cached, %d fetched, %d failed)",
                cached_hits + hits,
                len(targets),
                cached_hits,
                hits,
                len(missing) - hits,
            )
        return {
            member: self._cache[code]
            for member in targets
            if (code := stock_code(member)) and self._cache.get(code)
        }

    def flush(self) -> int:
        """Persist what this run fetched, so the next run starts warm."""
        return self.cache.flush()


# Business segments, in the order a theme's value chain usually reads. The
# re-rank pass uses these to keep five names from landing in one segment: five
# chip designers move together and give the reader one bet, not five.
SEGMENTS = (
    ("设计", ("芯片设计", "IC设计", "集成电路设计", "设计服务", "IP授权", "EDA",
              "GPU", "CPU", "SoC", "MCU", "存储芯片", "模拟芯片", "射频", "处理器")),
    ("制造", ("晶圆", "代工", "半导体设备", "半导体专用设备", "光刻", "刻蚀", "薄膜",
              "硅片", "电子特气", "光刻胶", "抛光", "制造")),
    ("封测", ("封装", "测试", "封测", "Chiplet", "先进封装")),
    ("整机", ("服务器", "整机", "模组", "光模块", "交换机", "路由器", "终端设备")),
    ("材料", ("材料", "化学品", "靶材", "基板", "覆铜板", "PCB", "印制电路", "铜箔")),
    # 批发 and 运营 alone read as 批发金融业务 (a bank) and 运营商网络 (a
    # carrier), which put 平安银行 in 分销 and 中兴通讯 in 租赁 and let the
    # segment cap replace the right names for the wrong reason.
    ("分销", ("分销", "代理", "贸易", "供应链", "批发贸易", "商品批发")),
    ("租赁", ("租赁", "IDC", "数据中心", "机柜", "运营服务", "运营管理")),
    ("服务", ("软件", "系统集成", "解决方案", "运维", "云服务", "信息技术服务")),
)
# How many members the model sees. The page order is a three-month strength
# ranking, so its tail is rarely picked: on 2026-11-19 the median pick sat at
# position 31 of 120, which made most of the window dead weight.
SHORTLIST_LIMIT = 25
# One segment may supply at most this many of the five names.
MAX_PER_SEGMENT = 2

_RATIO_RE = re.compile(r"(\d+(?:\.\d+)?)%")


# 主营画像只有「其他XX%」时的强度。必须低于任何具名业务：0.10 是「说不清
# 做什么」的标记，不是一家公司的营收占比。
RESIDUAL_ONLY_STRENGTH = 0.10

def business_strength(profile: str) -> float:
    """Largest revenue share of a *named* business, or 0.5 for prose ones.

    A prose profile from the THS fallback names the business but carries no
    share; treating it as zero would push those names to the back of the
    shortlist for lack of a number rather than for lack of fit.

    其他 is the residual bucket. Its share says the company is concentrated in
    something, not that the theme's business is what it does: a profile of
    「IDC租赁35.0%、其他65.0%」 must not outrank 「芯片设计61.0%」.
    """
    if not profile:
        return 0.0
    ratios = []
    for item in profile.split("、"):
        match = _RATIO_RE.search(item)
        if not match:
            continue
        label = item[: match.start()].strip()
        if label.startswith("其他") or label.startswith("其它"):
            continue
        ratios.append(float(match.group(1)))
    if ratios:
        return max(ratios) / 100.0
    # 只剩「其他」的画像：主营里没有任何一项能说出是什么生意。旧代码在这里
    # 回退到「账上最大的那个比例」，于是「其他90.0%」拿到 0.90，排到了
    # 「芯片设计61.0%」前面——2026-11-30 早报「金融」题材里出现九阳股份、
    # 欣兴新材这种与题材无关的票，一半原因在这。残差不是业务，给它一个
    # 低于任何具名业务的下限分，让它留在候补尾部，而不是被当成主营最纯的一家。
    return RESIDUAL_ONLY_STRENGTH


def segment_of(profile: str) -> str:
    """Which link of the value chain the business sits in, or ''."""
    text = profile or ""
    for segment, words in SEGMENTS:
        if any(word in text for word in words):
            return segment
    return ""


# 主营占比低于此，说明这只票不是靠主营待在这个题材里，而是靠资金与情绪。
# 只用来标注，绝不用来剔除：A 股炒的是预期，主营不沾边但资金真在里面的票
# 正是早报要看见的东西（docs/TODO_2026-12-10.md 的 P0-3/P0-4 裁决）。
# 0.30 是首轮取值，跑一周看误伤率再定，不当作行业标准。
FUNDS_CARRIED_STRENGTH = 0.30

CARRY_BUSINESS = "主营"
CARRY_FUNDS = "资金"


def carry_mark(profile: str) -> str:
    """这只票在题材里靠主营还是靠资金承载，读不出画像时返回空串。

    空画像不能算「资金」：画像是取不到，不是主营小。把「取不到」写成
    「靠资金」，等于拿缺数据造判断——2026-12-10 那批 K 线 501 失败被误标
    「10 日数据不足」是同一个错。
    """
    if not (profile or "").strip():
        return ""
    if business_strength(profile) < FUNDS_CARRIED_STRENGTH:
        return CARRY_FUNDS
    return CARRY_BUSINESS


def carry_marks(members: List[str], profiles: Dict[str, str]) -> Dict[str, str]:
    """逐只标，返回 ``{name: 主营/资金}``；读不出画像的不进这个字典。

    纯标注：不改 ``members`` 的顺序，也不参与入选。
    """
    marks: Dict[str, str] = {}
    for member in members:
        mark = carry_mark(profiles.get(member, ""))
        if mark:
            marks[member] = mark
    return marks


def rank_candidates(
    members: List[str], profiles: Dict[str, str], limit: int = SHORTLIST_LIMIT
) -> List[str]:
    """Shortlist before the model: biggest business first, page order breaks ties.

    Members whose main business is a large share of revenue are the ones a
    theme story can actually move; names sitting in the theme for liquidity
    stay in the tail. Nothing is dropped from the member list itself, only from
    what this pass shows the model.
    """
    scored = []
    for index, member in enumerate(members):
        strength = business_strength(profiles.get(member, ""))
        scored.append((-strength, index, member))
    scored.sort()
    return [member for _, _, member in scored[:limit]]


def diversify(
    picks: List[str],
    profiles: Dict[str, str],
    limit: int = 5,
    max_per_segment: int = MAX_PER_SEGMENT,
    pool: Optional[List[str]] = None,
    label: str = "",
) -> List[str]:
    """Cap how many picks share one value-chain segment.

    Five names from one segment rise and fall together, which is one bet with
    five tickers. Capping a list of five can only re-order it, so the cap is
    inert without alternates: the first version deferred the surplus and then
    filled the line with it again, five in and the same five out.

    The alternates are the theme's other annotated members, strongest business
    first. That is the order the shortlist is built in, so the replacements are
    the names the model could have picked, not arbitrary page-order tail.
    """
    if len(picks) <= 1:
        return picks[:limit]
    if pool is None:
        # sorted() is stable, so equal strengths keep the page order.
        alternates = sorted(
            (name for name in profiles if name not in picks),
            key=lambda name: -business_strength(profiles.get(name, "")),
        )
    else:
        alternates = [name for name in pool if name not in picks]
    segment_by_name = {
        name: segment_of(profiles.get(name, "")) for name in list(picks) + alternates
    }
    known = {segment for segment in segment_by_name.values() if segment}
    if len(known) <= 1:
        # The theme's own members sit in one link of the chain, so there is
        # nothing to diversify into and the model's order stands.
        logger.warning("Rank diversity: single-segment, fallback")
        return picks[:limit]
    kept: List[str] = []
    counts: Dict[str, int] = {}
    deferred: List[str] = []
    # 主营读不出环节的名字不先占位。它们进 kept 的话会立刻把 5 个名额填满，
    # ``ordered`` 里那些带环节的候补一个都补不进来——2026-11-30 的
    # 「Rank diversity: none | 替换 0 只 | 主营min 0.39」就是这么来的：
    # 模型挑的 5 只主营画像全是空的或对不上环节，diversity 整段等于没跑。
    # 先挂起，等带环节的候补排完再回填，行数不变，只是顺序换了人。
    unknown: List[str] = []
    for pick in picks:
        segment = segment_by_name.get(pick, "")
        if not segment:
            unknown.append(pick)
            continue
        if counts.get(segment, 0) >= max_per_segment:
            deferred.append(pick)
            continue
        kept.append(pick)
        counts[segment] = counts.get(segment, 0) + 1
    # Alternates with a known segment first: a name whose business line could
    # not be read cannot be shown to help the mix, so it only fills after them.
    ordered = [name for name in alternates if segment_by_name.get(name)]
    ordered += [name for name in alternates if not segment_by_name.get(name)]
    for pick in ordered + deferred + unknown:
        if len(kept) >= limit:
            break
        if pick in kept:
            continue
        segment = segment_by_name.get(pick, "")
        if segment and counts.get(segment, 0) >= max_per_segment:
            continue
        kept.append(pick)
        if segment:
            counts[segment] = counts.get(segment, 0) + 1
    # A short line is worse than a repeated segment: fill from whatever is
    # left rather than returning four names.
    for pick in list(picks) + ordered + deferred + unknown:
        if len(kept) >= limit:
            break
        if pick not in kept:
            kept.append(pick)
    final = kept[:limit]
    # What the cap actually did, and the weakest business fit that survived.
    # Both numbers are needed to read the run: 替换 0 means this pass did
    # nothing and any improvement came from the shortlist alone.
    tally: Dict[str, int] = {}
    for name in final:
        segment = segment_by_name.get(name, "")
        if segment:
            tally[segment] = tally.get(segment, 0) + 1
    logger.warning(
        "Rank diversity%s: %s | 替换 %d 只 | 主营min %.2f",
        f" {label}" if label else "",
        "/".join(f"{segment}{count}" for segment, count in sorted(tally.items()))
        or "none",
        sum(1 for name in final if name not in picks),
        min(
            (business_strength(profiles.get(name, "")) for name in final),
            default=0.0,
        ),
    )
    return final


def render_listing(members: List[str], profiles: Dict[str, str], limit: int) -> str:
    """The candidate list handed to the re-rank model, with business attached."""
    parts = []
    for member in members[:limit]:
        profile = profiles.get(member)
        parts.append(f"{member}｜{profile}" if profile else str(member))
    return "；".join(parts)