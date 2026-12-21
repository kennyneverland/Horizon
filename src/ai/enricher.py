"""Profile-driven content enrichment."""

import asyncio
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
)
from tenacity import retry, retry_if_exception_type, retry_if_not_exception_type, stop_after_attempt, wait_exponential

from .client import AIClient
from .errors import AIProviderUnavailableError
from .localization import normalize_language
from .theme_direction import ThemeDirectionJudge
from .theme_picker import ThemePicker
from .prompting.enrichment import (
    MAX_TOOL_REQUESTS,
    artifact_prompt,
    block_prompt,
    item_context,
    tool_planning_prompt,
    tool_results_text,
)
from .utils import gather_ai_tasks, parse_json_response
from ..models import ArtifactSource, ContentArtifact, ContentBlock, ContentItem
from ..processing.focus_history import FocusWindow
from ..processing import pick_rules
from ..processing import price_stage
from ..processing.ashare_themes import (
    NEGATIVE,
    NEUTRAL,
    POSITIVE,
    MemberFetcher,
    ThemeIndex,
    attach_themes,
    matching_text,
    pick_members,
)
from ..processing.mainline import format_state, load_state as load_mainline_state
from ..processing.member_profile import (
    CARRY_FUNDS,
    MemberProfiles,
    carry_marks,
    diversify,
    rank_candidates,
    render_listing,
)
from ..processing.profiles import LoadedProfile, ProfileBlock, ProfileRegistry
from ..processing.tools import ToolRegistry, ToolResult

logger = logging.getLogger(__name__)

# The page ranks members by three-month strength, not by fit. Every theme line
# is ranked against its own story; page order survives only as the fallback for
# a failed rank call.
MEMBER_LIMIT = 5
MEMBER_FLOOR = 3
# 同一只票在一份早报里最多出现在几条新闻的成员行里。每条新闻的成员是各自独立
# 排出来的，谁也不看别人已经点过谁：2026-11-30 早报里 工业富联、浪潮信息、
# 中电港 各出现 3 次，读者看到的是「怎么又是它」。超过这个数的换同题材里还没
# 上过场的名字，行数不变。
REPEAT_CAP = 2
MEMBER_RANK_PROMPT = """你是 A 股分析师。给定一条新闻、一个题材和该题材的成分股名单，选出与这条新闻关系最直接的 3–5 只股票。

规则：
- 只能从名单里逐字选择，不要新造名称。
- 按"新闻事件→该股票主营是否直接受影响"排序，越直接越靠前。
- 只做业务相关判断，不考虑股价涨跌、市值大小。
- 宁少勿滥：相关的不够就少选，最少 3 只，不要凑数。
- 部分股票后面用「｜」标注了主营构成（如「吉视传媒(601929)｜有线电视传输」）。优先据此判断业务相关性；未标注的按名称判断。
- 先选主营构成与题材直接对应的（主营受益），再考虑主营无关但成交活跃的（流动性承载）；后者最多 2 只。
- 名单顺序是页面给的：前 12 只是该题材近 3 个月相对强度 top12（按强度降序），第 13 只起是代码序、没有强弱含义。顺序只作参考，不要因为某只排前面就选它，也不要把代码序当成从强到弱。

输出格式：只输出 JSON。
{"picks": ["股票名", "股票名"]}"""

# A theme's members are not all beneficiaries: 首旅酒店 sits in 阿里概念
# because Alibaba holds a stake, not because hotel revenue moves with Alibaba
# Cloud; 华升股份 sits in 算力租赁 with textiles as its main business. On
# 2026-11-20 29% of the theme-stock pairs read like this.
#
# The gate is a blocklist, not an allowlist. A real equipment maker reports
# 「销售专用设备及备品备件」 or 「测试机、分选机」 — no industry noun at all —
# so any allowlist of tech words drops the names the reader wants. Naming the
# industries that cannot benefit costs nothing when the guess is wrong: the
# member simply stays in the list.
MIN_BUSINESS_MATCH = 2
# Two labels override the blocklist instead of joining it. 美的集团 books
# data-centre thermal under 「商业及工业解决方案」 while 「智能家居」 carries
# most of the revenue, and 歌华有线 books IDC under 「信息业务」 behind
# 「有线电视」. A hit on one of these means the profile does hold a business the
# story can move, so the member stays in even though another line matches.
BUSINESS_EXCEPTIONS = ("商业及工业解决方案", "信息业务")
OFF_TOPIC_BUSINESS = (
    # 消费与服务
    "酒店", "餐饮", "旅游", "文旅", "景区", "免税", "零售", "超市", "百货",
    "景观设计", "园林", "装饰", "工程咨询",
    "纺织", "服装", "鞋帽", "皮革", "家纺", "家居", "家具",
    "食品", "饮料", "白酒", "啤酒", "乳制品", "调味品", "农业", "养殖", "饲料",
    "家用电器", "生活电器", "厨电", "小家电", "空调", "冰箱", "洗衣机",
    # 医药医疗
    "医疗", "医药", "制药", "器械", "血糖", "呼吸治疗", "临床", "疫苗", "中药",
    # 传媒与文娱
    "传媒", "楼宇媒体", "广告", "影视", "有线电视", "出版", "游戏", "院线",
    # 金融地产
    "银行", "证券", "保险", "信托", "房地产", "地产", "物业",
    # 交运与周期
    "航空", "机场", "航运", "港口", "铁路", "公路", "物流", "快递",
    "钢铁", "煤炭", "有色", "水泥", "玻璃", "基础化工", "农药", "化肥", "造纸",
    # 传统制造
    "汽车零部件", "整车", "轮胎", "工程机械", "农机", "船舶",
    "仪表", "风机", "阀门", "锅炉", "变压器", "电线电缆",
    # 与算力无关的电子消费
    "红外", "电子价签", "耳机", "音响", "手机", "LED显示", "照明",
)


def _off_topic_business(profile: str) -> bool:
    """Whether a member's main business rules out any AI-theme read-through."""
    text = profile or ""
    if any(term in text for term in BUSINESS_EXCEPTIONS):
        return False
    return any(term in text for term in OFF_TOPIC_BUSINESS)


def _first_stock_mention(text: str, names: list[str]) -> str:
    """Return the earliest A-share name mentioned in text, or empty."""
    body = str(text or "")
    best: Optional[tuple[str, int]] = None
    for name in names:
        pos = body.find(name)
        if pos < 0:
            continue
        if best is None or pos < best[1] or (pos == best[1] and len(name) > len(best[0])):
            best = (name, pos)
    return best[0] if best else ""


def _drop_cross_topic_blocks(
    title: str,
    blocks: list[Any],
    sources: dict[str, ArtifactSource],
    names: list[str],
) -> tuple[list[Any], dict[str, ArtifactSource], list[tuple[str, str]]]:
    """Drop context blocks and source links whose main stock is not in the title.

    A multi-topic morning roundup can put a different company in the background
    and reference links (2026-12-15 央行稳市头条串入璞泰来隔膜项目). Match the
    first stock entity in each context block/source against the title; if it is
    not the title's subject, remove that block and its links. No stock entity,
    or a title match, keeps the block.
    """
    headline = str(title or "")
    dropped: list[tuple[str, str]] = []
    kept_blocks = []
    for block in blocks:
        block_id = str(getattr(block, "id", "") or "")
        content = str(getattr(block, "content", "") or "")
        first = _first_stock_mention(content, names) if block_id in ("background", "impact") else ""
        if first and first not in headline:
            dropped.append((block_id, first))
            continue
        kept_blocks.append(block)
    kept_sources: dict[str, ArtifactSource] = {}
    for sid, source in sources.items():
        text = f"{getattr(source, 'title', '') or ''} {getattr(source, 'url', '') or ''}"
        first = _first_stock_mention(text, names)
        if first and first not in headline:
            dropped.append((f"source:{sid}", first))
            continue
        kept_sources[sid] = source
    for block in kept_blocks:
        refs = list(getattr(block, "source_refs", []) or [])
        if refs:
            block.source_refs = [sid for sid in refs if sid in kept_sources]
    return kept_blocks, kept_sources, dropped


ModelT = TypeVar("ModelT", bound=BaseModel)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _looks_english(text: str) -> bool:
    """Whether a string carries clearly more Latin letters than CJK characters."""
    if not text:
        return False
    cjk = len(_CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return latin > cjk * 2


class ToolRequest(BaseModel):
    block_id: str
    tool: str
    arguments: dict[str, Any]
    purpose: str


class ToolPlan(BaseModel):
    tool_requests: list[ToolRequest] = Field(default_factory=list)


class GeneratedArtifact(BaseModel):
    title: str
    blocks: list[ContentBlock]

    @model_validator(mode="after")
    def validate_non_empty_content(self) -> "GeneratedArtifact":
        if not self.title.strip():
            raise ValueError("title must not be empty")
        for block in self.blocks:
            if not block.title.strip() or not block.content.strip():
                raise ValueError(f"block {block.id} must not be empty")
        return self


class GeneratedBlock(BaseModel):
    title: str = ""
    block: Optional[ContentBlock] = None

    @model_validator(mode="after")
    def validate_non_empty_block(self) -> "GeneratedBlock":
        if self.block and (
            not self.block.title.strip() or not self.block.content.strip()
        ):
            raise ValueError(f"block {self.block.id} must not be empty")
        return self


class GeneratedBlockWithHeader(GeneratedBlock):
    @field_validator("title")
    @classmethod
    def validate_non_empty_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value


@dataclass
class EnrichmentBatchResult:
    succeeded_ids: list[str] = field(default_factory=list)
    failures: dict[str, str] = field(default_factory=dict)

    @property
    def succeeded_count(self) -> int:
        return len(self.succeeded_ids)

    @property
    def failed_count(self) -> int:
        return len(self.failures)

    @property
    def failed_ids(self) -> list[str]:
        return list(self.failures)

    @property
    def status(self) -> str:
        if not self.failures:
            return "success"
        if self.succeeded_ids:
            return "partial_failure"
        return "failure"


class ContentEnricher:
    """Generate localized block artifacts with profile-scoped tools."""

    def __init__(
        self,
        ai_client: AIClient,
        profiles: ProfileRegistry,
        languages: list[str],
        console: Optional[Console] = None,
        tools: Optional[ToolRegistry] = None,
        *,
        concurrency: int = 1,
    ):
        self.client = ai_client
        self.profiles = profiles
        self.languages = languages
        self.console = console or Console(stderr=True)
        self.tools = tools or ToolRegistry()
        self.concurrency = max(concurrency, 1)
        self._theme_index: Optional[ThemeIndex] = None
        # One extra short call per item that matched themes, sharing the
        # enrichment concurrency so the run does not fan out any wider.
        self._direction_judge = ThemeDirectionJudge(
            ai_client, concurrency=self.concurrency
        )
        # Fallback for items the top-200 heat list does not name: one short
        # call per such item, so the run does not fan out any wider. The daily
        # mainline matrix rides along with it: which industry line each theme
        # belongs to, and how many limit-ups that line had at the last close.
        self._mainline = load_mainline_state()
        # 最近十个交易日晚报点过名的题材与个股。早报在开盘前跑，自己没有
        # 盘面；这条窗口回答的是「哪条线还在发酵」，而不是「哪条新闻最响」。
        self._focus = FocusWindow()
        # 早报取股第 4、5 步要看前一日收盘：由 _refresh_focus_stage 注入取数函数，
        # 测试里保持 None，整段排序与标注直接跳过。
        self._stage_lookup: Optional[Callable[[str], Optional[dict]]] = None
        self._stage_cache: dict[str, Optional[dict]] = {}
        # Main-business strings for the names the re-rank pass sees. A bare
        # name cannot tell 景观设计 from 算力租赁, which is why the page order
        # kept putting unrelated companies at the front of a theme.
        self._member_profiles = MemberProfiles()
        # 本 run 已经上过场的票：{名字: 出现次数}。跨条目、跨题材都要算，
        # 否则同一只票会在三条新闻里各点一次。
        self._used_tickers: dict[str, int] = {}
        # 正主识别要拿全市场名字表比标题，只读一次盘。
        self._name_codes: dict = {}
        self._theme_picker = ThemePicker(ai_client, mainline=self._mainline)
        self._validate_profile_tools()

    def _load_name_codes(self) -> dict:
        """名字 → 6 位代码。

        台账只记名字，不记代码；`data/theme_pool/pool.json` 里每个题材都带
        ``members[{name, code}]``，一周轮转下来能覆盖大部分 A 股，直接拿来当
        字典。找不到文件就返回空表——没有代码的票会被 ``apply_stage`` 记为
        miss、沿用台账旧值，不会因为缺一张表把票误删。
        """
        path = Path("data/theme_pool/pool.json")
        if not path.exists():
            logger.warning("Focus stage: 找不到 %s，只给名字里自带代码的票取数", path)
            return {}
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - 缺一张表不该挡早报
            logger.warning("Focus stage: 题材池读取失败 %s", exc)
            return {}
        out: dict = {}
        # 成员记录数要单独数：同一个名字会在多个题材下重复出现，len(out)
        # 是归并后的键数。两个数都写，读日志的人不会把键数当成池子大小。
        member_rows = 0
        for theme in (doc.get("themes") or {}).values():
            for member in theme.get("members") or []:
                name = str(member.get("name") or "").strip()
                code = str(member.get("code") or "").strip()
                if name and code:
                    member_rows += 1
                    out.setdefault(name, code)
                    out.setdefault(self._ticker_key(name), code)
        sc_path = Path("data/stock_codes.json")
        if sc_path.exists():
            try:
                rows = (json.loads(sc_path.read_text(encoding="utf-8")) or {}).get("rows") or {}
                for name, meta in rows.items():
                    code = str((meta or {}).get("code") or "").strip()
                    if name and code:
                        out.setdefault(name, code)
            except Exception:  # noqa: BLE001 - 补表失败不影响题材池字典
                pass
        logger.warning(
            "Focus stage: 题材池成员 %d 条 → 名字到代码字典 %d 个键",
            member_rows,
            len(out),
        )
        return out

    def _name_code_map(self) -> dict:
        """名字 → 代码，一次加载反复用。"""
        if not self._name_codes:
            self._name_codes = self._load_name_codes()
        return self._name_codes

    def _stock_names(self) -> list[str]:
        """A-share names from the theme pool, longest first."""
        if not hasattr(self, "_stock_name_list"):
            names = {
                str(name)
                for name in self._name_code_map().keys()
                if len(str(name)) >= 2
            }
            self._stock_name_list = sorted(names, key=len, reverse=True)
        return self._stock_name_list

    def _refresh_focus_stage(self) -> None:
        """早报侧：用前一交易日收盘刷新池内票的 60 日位置。

        晚报用当日收盘、早报用前一交易日收盘，两边都走 ``price_stage.stage()``，
        对同一根 K 线看到同一个收盘价，阈值才能共用。只给补涨／蓄势取数，
        主攻与活跃不筛位置（见 ``FocusWindow.needs_stage``）。

        取不到就沿用台账里的旧值，不因为一次网络失败把票误删。
        """

        codes = self._load_name_codes()
        from datetime import datetime, timedelta, timezone
        from ..processing.opening import _prev_trading_day

        today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d")
        prev_day = _prev_trading_day(today) or today

        def fetch(name: str) -> Optional[dict]:
            text = str(name or "")
            m = re.search(r"(\d{6})", text)
            code = m.group(1) if m else codes.get(self._ticker_key(text))
            if not code:
                return None
            hit, reason = price_stage.stage_as_of(code, prev_day)
            if hit is None and reason == "short_history":
                # 上市不满 61 个交易日，本来就没有 60 日口径。返回一个只带标记的
                # 空壳，让排序那边标成「10 日数据不足」；取不到（net_error /
                # bad_code）仍返回 None，不标注——K 线 501 不等于数据不足。
                return {"short_history": True}
            return hit

        self._stage_lookup = fetch
        counts = self._focus.apply_stage(fetch)
        logger.warning(
            "Focus stage: 刷新 %d 只，未取到 %d 只，跳过 %d 只",
            counts.get("ok", 0),
            counts.get("miss", 0),
            counts.get("skipped", 0),
        )

    def _validate_profile_tools(self) -> None:
        for profile_id in self.profiles.ids:
            profile = self.profiles.get(profile_id)
            for block in profile.definition.enrichment.blocks:
                unknown = set(block.tools) - self.tools.names
                if unknown:
                    raise ValueError(
                        f"Profile {profile_id} block {block.id} uses unknown tools: "
                        f"{', '.join(sorted(unknown))}"
                    )

    @retry(
        retry=retry_if_exception_type(Exception) & retry_if_not_exception_type(AIProviderUnavailableError),
        stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10), reraise=True,
    )
    async def _complete(self, **kwargs: Any) -> str:
        return await self.client.complete(**kwargs)

    async def _complete_model(
        self,
        model: type[ModelT],
        *,
        system: str,
        user: str,
        error_message: str,
        validator: Optional[Callable[[ModelT], None]] = None,
    ) -> ModelT:
        validation_error: Optional[Exception] = None
        for attempt in range(2):
            request: dict[str, Any] = {
                "system": system,
                "user": user,
                "temperature": 0,
            }
            response = await self._complete(**request)
            parsed = parse_json_response(response)
            try:
                result = model.model_validate(parsed)
                if validator:
                    validator(result)
                return result
            except (ValidationError, ValueError) as exc:
                validation_error = exc
                user += (
                    "\n\nYour previous response did not satisfy the output contract. "
                    f"Validation error: {exc}. Return only a corrected JSON object."
                )
        detail = " ".join(str(validation_error).split()) if validation_error else "no response"
        raise ValueError(f"{error_message}: {detail}") from validation_error

    async def enrich_batch(self, items: list[ContentItem]) -> EnrichmentBatchResult:
        # 开盘前先刷新一遍池内票的位置：后面每个题材的成员筛选都要读它。
        # 走线程池，别让这一百多次 HTTP 把事件循环堵住。
        try:
            await asyncio.to_thread(self._refresh_focus_stage)
        except Exception as exc:  # noqa: BLE001 - 刷新失败不该挡整份早报
            logger.warning("Focus stage refresh failed: %s", exc)
        semaphore = asyncio.Semaphore(self.concurrency)

        async def process(
            item: ContentItem, task_id: TaskID
        ) -> tuple[str, Optional[Exception]]:
            async with semaphore:
                try:
                    await self._enrich_item(item)
                except AIProviderUnavailableError:
                    raise
                except Exception as exc:
                    logger.error("Error enriching item %s: %s", item.id, exc)
                    if await self._apply_analysis_fallback(item):
                        logger.warning(
                            "Kept item %s with its analysis summary only; the "
                            "enriched blocks are missing for this run",
                            item.id,
                        )
                        try:
                            await self._refresh_themes(item)
                        except Exception as theme_exc:
                            logger.warning(
                                "Theme refresh after fallback failed for %s: %s",
                                item.id,
                                theme_exc,
                            )
                        # The item keeps its analysis summary and still ships,
                        # but the enriched blocks are missing, so the batch must
                        # not read as a clean run: report it as a failure.
                        return item.id, exc
                    return item.id, exc
                finally:
                    progress.advance(task_id)
            return item.id, None

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            transient=True,
            console=self.console,
        ) as progress:
            task_id = progress.add_task("Enriching", total=len(items))
            outcomes = await gather_ai_tasks([process(item, task_id) for item in items])

        self._log_theme_metrics(items)
        # Run-wide passes: a theme seen both ways in one digest, a positive
        # verdict the tape does not support, and a negative verdict that still
        # listed tickers, all need every item in hand.
        self._merge_theme_directions(items)
        self._align_direction_with_state(items)
        self._suppress_negative_members(items)
        # Every item is done, so the profiles fetched this run are written
        # once: tomorrow's themes are largely the same set of names, and the
        # F10 endpoint charges a request for each repeat.
        written = self._member_profiles.flush()
        if written:
            logger.warning("Member profile cache: %d shard(s) written", written)

        return EnrichmentBatchResult(
            succeeded_ids=[item_id for item_id, exc in outcomes if exc is None],
            failures={
                item_id: f"{type(exc).__name__}: {exc}"
                for item_id, exc in outcomes
                if exc is not None
            },
        )

    def _annotate_mainline(self, item: ContentItem) -> None:
        """Attach each theme's industry line and its last-close limit-up count.

        Kept here rather than in the index lookup: the line is a digest-time
        annotation about the market, not a property of the theme catalogue.
        """
        if self._mainline is None or not self._mainline.available:
            return
        for theme in (item.metadata or {}).get("ashare_themes") or []:
            self._mainline.annotate(theme)

    def _log_decision(self, item: ContentItem) -> None:
        """One line per item: which themes, which pass, which line, how many names.

        The published digest shows the result but not how it was reached, and
        the default log level is WARNING, so this line is the only record of
        which pass chose a theme and whether the mainline annotation was there.
        """
        themes = (item.metadata or {}).get("ashare_themes") or []
        if not themes:
            return
        parts = []
        for theme in themes:
            state = theme.get("mainline") or {}
            parts.append(
                f"{theme.get('name')}"
                f"[{theme.get('picked') or '?'}"
                f"/{theme.get('direction') or '?'}"
                f"/{format_state(state) or '主线--'}"
                f"/{len(theme.get('members') or [])}只]"
            )
        logger.warning(
            "Theme decision %s | %s | %s",
            item.id,
            (item.title or "")[:40],
            " ".join(parts),
        )

    def _log_theme_metrics(self, items: list[ContentItem]) -> None:
        """One WARNING block with the run's countable theme statistics.

        Each number points at a specific failure: a high model share means the
        heat list and the keyword recall missed the day's wording, a repeated
        ticker means the member list is not being re-ranked per story, a theme
        without members means the lianban fetch ran out of budget, and a low
        mainline-active share means the picks are drifting away from what the
        market traded.
        """
        sources: Counter = Counter()
        names: list[str] = []
        tickers: list[str] = []
        no_members = 0
        neutral = 0
        lines_total = 0
        lines_active = 0
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                sources[str(theme.get("picked") or "?")] += 1
                name = str(theme.get("name") or "")
                if name:
                    names.append(name)
                members = theme.get("members") or []
                if not members:
                    no_members += 1
                tickers.extend(str(member).split("（")[0].strip() for member in members)
                if theme.get("direction") == NEUTRAL:
                    neutral += 1
                state = theme.get("mainline")
                if state:
                    lines_total += 1
                    if state.get("today"):
                        lines_active += 1
        if not names:
            logger.warning("Theme metrics: no theme line this run")
            return
        repeated_theme = "、".join(
            f"{name}x{count}" for name, count in Counter(names).most_common(3) if count > 1
        ) or "none"
        repeated_ticker = "、".join(
            f"{name}x{count}" for name, count in Counter(tickers).most_common(3) if count > 1
        ) or "none"
        logger.warning(
            "Theme metrics: %d theme lines over %d items, source %s, no-members %d, "
            "neutral %d, mainline-active %d/%d, repeated themes %s, repeated tickers %s",
            len(names),
            len(items),
            "、".join(f"{key}{value}" for key, value in sorted(sources.items())),
            no_members,
            neutral,
            lines_active,
            lines_total,
            repeated_theme,
            repeated_ticker,
        )

    def _merge_theme_directions(self, items: list[ContentItem]) -> None:
        """One verdict per theme for the whole digest.

        A theme read both ways used to blank every line and vanish; the
        first verdict now stands.
        """
        seen: dict[str, set[str]] = {}
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                direction = theme.get("direction")
                if direction == NEUTRAL:
                    continue
                name = str(theme.get("name") or "")
                if name:
                    seen.setdefault(name, set()).add(str(direction))
        conflicts = {name for name, directions in seen.items() if len(directions) > 1}
        if not conflicts:
            return
        kept = set()
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                name = str(theme.get("name") or "")
                if name not in conflicts or theme.get("direction") == NEUTRAL:
                    continue
                # 「多空交织」是中立话术，读者要的是主方向。同一题材被两条新闻
                # 读成相反方向时，首条那个判断仍然成立，这里只交代还有反向解读，
                # 不再把整条线写成「没有方向」。
                base_reason = str(theme.get("direction_reason") or "").strip()
                note = "另有反向解读，注意反向风险"
                theme["direction_reason"] = (
                    f"{base_reason}；{note}" if base_reason and note not in base_reason else note
                )
                if name in kept:
                    theme["direction"] = NEUTRAL
                kept.add(name)
        logger.warning("Direction conflict merged: %s", "、".join(sorted(conflicts)))

    # A positive verdict has to agree with the tape. On 2026-11-20 four lines
    # said 积极影响 and then wrote 板块回落 / 已退潮 in their own reason: the
    # direction judge reads the story, not the session, so it cannot know the
    # theme closed with no limit-up.
    FADE_WORDS = ("回落", "退潮", "见顶", "走弱", "高位")

    def _align_direction_with_state(self, items: list[ContentItem]) -> None:
        """Downgrade a positive call the tape does not support.

        Two triggers, both already on the theme: a mainline state with no
        limit-up today and a flat-or-shrinking three-day count, and the judge's
        own reason saying 回落/退潮. Either one makes the line contradict the
        count printed next to it, so the verdict drops to neutral and the
        reason records which check fired.
        """
        faded: list[str] = []
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                if theme.get("direction") != POSITIVE:
                    continue
                state = theme.get("mainline") or {}
                reason = str(theme.get("direction_reason") or "").strip()
                cold = (
                    bool(state)
                    and int(state.get("today") or 0) == 0
                    and int(state.get("delta3") or 0) <= 0
                )
                worded = any(word in reason for word in self.FADE_WORDS)
                if not (cold or worded):
                    continue
                note = "板块无涨停" if cold else "理由自述回落"
                theme["direction"] = NEUTRAL
                theme["direction_reason"] = f"{reason}；{note}" if reason else note
                faded.append(f"{theme.get('name')}({note})")
        if faded:
            logger.warning("Direction aligned with tape: %s", "、".join(faded))

    def _suppress_negative_members(self, items: list[ContentItem]) -> None:
        """A negative verdict lists no names.

        Naming tickers right after saying the story hurts them reads as a
        contradiction: on 2026-11-18 青云科技 sat under 负面影响 on its
        limit-up day. The member list stays on the record; only the rendered
        line drops it.
        """
        cleared = 0
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                if theme.get("direction") == NEGATIVE and theme.get("members"):
                    theme["members"] = []
                    cleared += 1
        if cleared:
            logger.warning("Negative themes without members: %d", cleared)

    async def _apply_analysis_fallback(self, item: ContentItem) -> bool:
        """Keep a failed item in the digest using its first-pass analysis.

        The daily summary only renders items that carry an artifact for the
        language, so a single enrichment failure used to drop the story from
        the digest entirely. Reusing the analysis summary keeps the item, just
        without the background and impact blocks.

        The analysis pass writes in the source language, so an English item
        that failed enrichment used to land in the Chinese digest as English
        text. One short translation call keeps the item readable; any failure
        leaves the original text in place.
        """
        processing = item.processing
        analysis = processing.analysis if processing else None
        summary = (analysis.summary or "").strip() if analysis else ""
        if not summary:
            return False
        for language in self.languages:
            if language in processing.artifacts:
                continue
            title, body = await self._localized_fallback_text(
                item.title, summary, language
            )
            processing.artifacts[language] = ContentArtifact(
                language=language,
                title=title,
                blocks=[
                    ContentBlock(
                        id="summary",
                        type="section",
                        title="",
                        content=body,
                        primary=True,
                    )
                ],
                sources=[],
            )
        return True

    async def _localized_fallback_text(
        self, title: str, summary: str, language: str
    ) -> tuple[str, str]:
        """Localize a fallback title and summary into the digest language."""
        title = normalize_language(title, language)
        summary = normalize_language(summary, language)
        if language.lower() != "zh":
            return title, summary
        translate_title = _looks_english(title)
        translate_summary = _looks_english(summary)
        if not translate_title and not translate_summary:
            return title, summary
        try:
            response = await self._complete(
                system=(
                    "Translate the supplied news headline and summary into "
                    "Simplified Chinese. Keep company names, tickers, figures "
                    "and units exactly as written in the source. Return JSON "
                    'only: {"title": "...", "summary": "..."}'
                ),
                user=json.dumps(
                    {"title": title, "summary": summary}, ensure_ascii=False
                ),
                temperature=0,
            )
            parsed = parse_json_response(response) or {}
            new_title = str(parsed.get("title") or "").strip()
            new_summary = str(parsed.get("summary") or "").strip()
            if translate_title and new_title:
                title = new_title
            if translate_summary and new_summary:
                summary = new_summary
        except AIProviderUnavailableError:
            raise
        except Exception as exc:
            logger.warning(
                "Fallback translation failed for %s: %s", title[:40], exc
            )
        return normalize_language(title, language), summary

    async def _enrich_item(self, item: ContentItem) -> None:
        if not item.processing or not item.processing.analysis:
            raise ValueError("Item must be analyzed before enrichment")
        profile = self.profiles.get(item.processing.classification.profile)
        for language in self.languages:
            item.processing.artifacts.pop(language, None)
        tool_results = await self._plan_and_execute_tools(item, profile)
        sources = self._sources_from_tool_results(tool_results)

        artifacts = {}
        # The digest renders the first configured language; a failure on a
        # secondary language must not throw away a good primary artifact, and
        # the primary failing must not throw away a good secondary one.
        primary_language = self.languages[0] if self.languages else None
        primary_error: Optional[Exception] = None
        for language in self.languages:
            try:
                generated = await self._generate_artifact(
                    item, profile, language, tool_results
                )
                self._expand_request_source_refs(generated.blocks, tool_results)
                self._validate_blocks(generated.blocks, profile, tool_results)
                generated.blocks, lang_sources, cross_dropped = _drop_cross_topic_blocks(
                    str(item.title or ""), generated.blocks, sources, self._stock_names()
                )
                if cross_dropped:
                    logger.warning(
                        "Cross-topic context dropped for %s: %s",
                        item.id,
                        "、".join(f"{bid}→{name}" for bid, name in cross_dropped),
                    )
                    if item.metadata is not None:
                        item.metadata["ashare_themes"] = []
                generated.title = normalize_language(generated.title, language)
                for block in generated.blocks:
                    block.title = normalize_language(block.title, language)
                    block.content = normalize_language(block.content, language)
                referenced = {
                    source_id
                    for block in generated.blocks
                    for source_id in block.source_refs
                }
                artifacts[language] = ContentArtifact(
                    language=language,
                    title=generated.title,
                    blocks=generated.blocks,
                    sources=[source for source in lang_sources.values() if source.id in referenced],
                )
            except AIProviderUnavailableError:
                raise
            except Exception as exc:
                if language == primary_language:
                    primary_error = exc
                else:
                    logger.warning(
                        "Enrichment failed for language %s on %s: %s",
                        language,
                        item.id,
                        exc,
                    )
        item.processing.artifacts.update(artifacts)
        if primary_error is not None:
            raise primary_error
        await self._refresh_themes(item)

    async def _refresh_themes(self, item: ContentItem) -> None:
        """Re-run the A-share theme lookup now that the enriched blocks exist.

        The analysis pass only sees the headline and the one-line summary, and
        most theme terms first appear in the background or impact block. The
        heat-list lookup itself is token-free; only an item the heat list misses
        costs one short pick call, and the direction verdict that follows is one
        more call per item that ended up with themes. Members are fetched last,
        for the themes the line will actually show.
        """
        if self._theme_index is None:
            self._theme_index = ThemeIndex()
        if not self._theme_index.available:
            return
        await attach_themes(
            item, self._theme_index, MemberFetcher(), picker=self._theme_picker
        )
        self._annotate_mainline(item)
        self._focus.annotate_all(item)
        await self._direction_judge.judge(item)
        await self._attach_members(item)
        self._log_decision(item)

    async def _attach_members(self, item: ContentItem) -> None:
        """Fetch member lists and rank each one against this item's story.

        Runs after the direction pass: a theme judged neutral never reaches the
        line, so fetching its members first spent roughly half of the lianban
        budget on lists nobody saw. On 2026-11-18 that extra load is what
        tripped the limiter and left five themes with no names at all. A theme
        whose verdict call failed still renders under 方向待定, so it is
        fetched here too.

        Every line is ranked the same way. The first line used to keep the page
        order verbatim — five names by three-month strength, whatever the story
        — which left the digest's most visible line outside every later
        improvement: the business gate, the profile shortlist, the market
        check. Page order is now only what a line falls back to when the rank
        call itself fails.
        """
        themes = (item.metadata or {}).get("ashare_themes") or []
        fetcher = MemberFetcher()
        for theme in themes:
            if theme.get("direction") == NEUTRAL or theme.get("members"):
                continue
            members = await fetcher.get(
                theme["slug"], theme.get("members_count"), theme.get("name")
            )
            # 监管异动名单上的票不进任何题材的成员列表：它刚被交易所点名，
            # 第二天还摆在「这条线今天看谁」里，等于把风险当机会。
            risky = [m for m in members if self._focus.is_risky(m)]
            if risky:
                members = [m for m in members if not self._focus.is_risky(m)]
                logger.warning(
                    "Members %s: 监管异动名单剔除 %d 只（%s）",
                    theme.get("name"),
                    len(risky),
                    "、".join(risky[:5]),
                )
            theme["member_total"] = len(members)
            # 台账优先只对命中 10 日主线矩阵的题材生效：题材本身没进矩阵，
            # 说明这条线没在发酵，拿窗口里的票去顶上等于用旧名单回答新新闻。
            # 没命中时整行走业务闸门加模型取股。
            # 命中口径是「过去 10 日至少上过一次榜」，不是「表里有这条线」：
            # 某条线当天涨停数为 0 也可能留在表里，那样会把没发酵的线当成主线。
            state = theme.get("mainline") or {}
            on_mainline = bool(state) and int(state.get("sum10") or 0) > 0
            theme["focus_applied"] = on_mainline
            carry: dict[str, str] = {}
            board: dict[str, object] = {}
            theme["members"] = await self._rank_members(
                item,
                str(theme.get("name") or ""),
                members,
                focus_stocks=(theme.get("focus_stocks") or []) if on_mainline else [],
                carry=carry,
                board=board,
            )
            # 盘面回执与正主：正文每组带一行「几家上涨、中位多少」，
            # 读者一眼能看出这组昨天有没有走出来。只陈述，不判定。
            theme["board"] = board
            # 「资金承载」只记指标：标出哪只是靠资金与情绪待在这条线上，
            # 不改入选、不改排序。先跑一段看误伤，再决定要不要写进正文。
            theme["carry"] = carry
        # 题材页已下架的线要整条拿掉，不能只把成员清空：留着它，这条线还会
        # 出现在题材坐标和推荐池里，读者看到的是一个连页面都没有的题材。
        # 2026-12-08 的「国产芯片」就是这样，页早已消失，却靠 11-23 的旧名单
        # 继续进决策。
        # 下架裁定要保守：一个题材页消失是可能的（2026-12-08 的国产芯片），
        # 但一轮里好几个题材同时「没成员」，更可能是解析规则失效或站点改版，
        # 不是它们真的下线。那时宁可不剔——误删会把还在的线整条拿掉，
        # 比留着一个过期名单严重得多。
        drop = fetcher.retire_verdict()
        if drop:
            gone = [t for t in themes if str(t.get("slug") or "") in drop]
            if gone:
                for t in gone:
                    slug = str(t.get("slug") or "")
                    name = str(t.get("name") or slug)
                    rec = fetcher.streak_record(slug)
                    # 剔除是不可逆的，日志要能让人当场判断对不对：空了几天、
                    # 从哪天起、怎么撤回来。
                    logger.warning(
                        "Dropping theme %s (%s): the page has listed no members for %d "
                        "consecutive day(s), %s to %s. If this is a parse break rather "
                        "than a real retirement, delete the %s entry from "
                        "data/member_profiles/theme_retire_streak.json to reset the count.",
                        name,
                        slug,
                        int(rec.get("count") or 0),
                        rec.get("first") or "?",
                        rec.get("last") or "?",
                        slug,
                    )
                themes[:] = [t for t in themes if str(t.get("slug") or "") not in drop]
        elif fetcher.suspected:
            logger.warning(
                "%d themes returned no members this run (%s); likely a parse break, "
                "keeping them all instead of dropping",
                len(fetcher.suspected),
                "、".join(sorted(fetcher.suspected)[:5]),
            )
        # 只剩超龄名单的题材当天不进题材块：成员空着还占一行，读者看不到任何东西，
        # 反而以为这条线今天没人。题材本身不剔（页面可能还在，只是限流），
        # 等它抓回来或者攒够天数进 retire_verdict。
        if fetcher.overaged:
            aged = [t for t in themes if str(t.get("slug") or "") in fetcher.overaged]
            if aged:
                logger.warning(
                    "Themes left out of the block today (only an over-aged member list): %s",
                    "、".join(str(t.get("name") or t.get("slug")) for t in aged),
                )
                themes[:] = [
                    t for t in themes if str(t.get("slug") or "") not in fetcher.overaged
                ]
        fetcher.save_streak()

    @staticmethod
    def _ticker_key(name: str) -> str:
        """「工业富联（601138）」→「工业富联」。代码会变，名字不会。"""
        return str(name or "").split("（")[0].split("(")[0].strip()

    def _cap_repeats(self, names: list[str], pool: list[str]) -> list[str]:
        """把本 run 已经点过 REPEAT_CAP 次的票换成本题材的替补。

        ``pool`` 是这个题材的短名单（主营强的在前），替补只从没上过场的人里
        挑，挑不到就保留原样：宁可重复一次，也不要空一行。
        """
        out: list[str] = []
        for name in names:
            key = self._ticker_key(name)
            if self._used_tickers.get(key, 0) >= REPEAT_CAP:
                replacement = next(
                    (
                        cand
                        for cand in pool
                        # 替补不能是这一行里已经在的名字：否则换进来的就是
                        # 原列表里的另一只，行内立刻出现两只一样的。
                        if self._ticker_key(cand) not in self._used_tickers
                        and cand not in out
                        and cand not in names
                    ),
                    None,
                )
                if replacement is not None:
                    out.append(replacement)
                    self._used_tickers[self._ticker_key(replacement)] = 1
                    continue
            out.append(name)
            self._used_tickers[key] = self._used_tickers.get(key, 0) + 1
        return out

    def _prefer_focus(
        self,
        names: list[str],
        focus_stocks: list[dict],
        members: list[str],
    ) -> list[str]:
        """把晚报窗口里点过名的票排到这一行前面。

        早报的票池原本只看「这条新闻与主营是否相关」，于是一条连续七日在
        主线的线，和一条昨天才上榜的线，写出来是一样的。窗口里点过名的票
        说明资金已经认过它，新闻落到同一条线上时，它比一只业务相关却一直
        没动过的票更值得写。

        只做排序：名字必须还在本题材的成分股里，不新造；超出 ``MEMBER_LIMIT``
        的部分照旧截掉，重复由 ``_cap_repeats`` 统一记账。
        """
        if not focus_stocks:
            return names
        # 按「名字」比较，不按字符串：members 里是「旋极信息（300324）」，
        # 窗口里存的是「旋极信息」，直接比会当成两只票排进同一行。
        by_key = {self._ticker_key(member): member for member in members}
        seen = {self._ticker_key(name) for name in names}
        head: list[str] = []
        for stock in focus_stocks:
            if not isinstance(stock, dict):
                continue
            key = self._ticker_key(str(stock.get("name") or ""))
            real = by_key.get(key)
            if not real or key in seen:
                continue
            head.append(real)
            seen.add(key)
            if len(head) >= MEMBER_LIMIT:
                break
        if not head:
            return names
        return (head + names)[:MEMBER_LIMIT]

    async def _rank_members(
        self,
        item: ContentItem,
        theme_name: str,
        members: list[str],
        focus_stocks: Optional[list[dict]] = None,
        carry: Optional[dict] = None,
        board: Optional[dict] = None,
    ) -> list[str]:
        """取股第 4、5 步：先按新闻选出这一行，再过护栏、按 gain10 重排。

        ``carry`` 收「资金承载」标注（name → 主营/资金），只记不排序。
        ``board`` 收这一行的盘面回执与正主：昨日涨跌统计、新闻主体是谁。
        回执只陈述事实，不参与任何取舍——把昨日盘面当成「这条新闻算不算数」
        的前提会瞒掉「昨日涨、今日利空」的线，用户已明确否掉这条路。
        """
        line = await self._rank_members_raw(
            item, theme_name, members, focus_stocks, carry
        )
        final = self._finalize_line(line, focus_stocks, board)
        # 正主优先：新闻主体是本组某只票时，它必须排在首位。2026-12-10 的
        # 「中无人机 37 亿合同」里，签约方是它自己，映射却只有五只外围票，
        # 而且全跌——读者会以为这条线只有外围在动。
        analysis = getattr(getattr(item, "processing", None), "analysis", None)
        subject = str(getattr(analysis, "subject", "") or "").strip() if analysis else ""
        lead, outside = pick_rules.lead_of(
            str(getattr(item, "title", "") or ""), final, self._name_code_map(),
            subject=subject,
        )
        if board is not None:
            board["lead"] = lead or ""
            board["lead_missing"] = outside
            guard = pick_rules.guard_reason(outside) if outside else ""
            if guard:
                board["lead_reason"] = f"已剔除：{guard}"
            elif outside and outside in self._name_code_map():
                board["lead_reason"] = "非本题材成员（A 股，属其他题材）"
            elif outside:
                board["lead_reason"] = "非 A 股上市公司（港股/美股等），本组只列 A 股成员"
        if lead:
            head = [n for n in final if pick_rules.base_name(n) == lead]
            rest = [n for n in final if pick_rules.base_name(n) != lead]
            final = head + rest
        return final

    def _finalize_line(
        self,
        names: list[str],
        focus_stocks: Optional[list[dict]] = None,
        board: Optional[dict] = None,
    ) -> list[str]:
        """护栏硬剔，再按 gain10 降序；前一日涨停的排末尾。

        取数函数未注入（测试、无行情的环境）时只过护栏、不排序：宁可保
        持上游顺序，也不拿默认值冒充行情。
        """
        kept, dropped = pick_rules.guard_names(names)
        if dropped:
            logger.warning("护栏剔除 %s", "、".join(dropped))
        if not kept or self._stage_lookup is None:
            return kept
        stages: dict[str, Optional[dict]] = {}
        for name in kept:
            key = self._ticker_key(name)
            if key not in self._stage_cache:
                try:
                    self._stage_cache[key] = self._stage_lookup(name)
                except Exception as exc:  # noqa: BLE001 - 取不到就保持原序
                    logger.warning("gain10 取数失败 %s: %s", name, exc)
                    self._stage_cache[key] = None
            stages[name] = self._stage_cache[key]
        # 台账票先排序、补位票后排序，两组各自按 gain10 排；不分组的话
        # 前一步的 _prefer_focus 会被整个抹平。
        head_keys = frozenset(
            self._ticker_key(str(stock.get("name") or ""))
            for stock in (focus_stocks or [])
            if isinstance(stock, dict)
        )
        if board is not None:
            board.update(pick_rules.board_stats(kept, stages))
        return pick_rules.order(kept, stages, head_keys)

    async def _rank_members_raw(
        self,
        item: ContentItem,
        theme_name: str,
        members: list[str],
        focus_stocks: Optional[list[dict]] = None,
        carry: Optional[dict] = None,
    ) -> list[str]:
        """Rank a theme's members against this story.

        The page order is a three-month strength ranking, so it answers "which
        names have been strong", never "which names this event touches". The
        model sees the story and the theme's own list and keeps only the names
        whose business the event touches; it may return fewer than five, and
        the strongest businesses on the profile shortlist top the line up to
        MEMBER_FLOOR.
        """
        profiles = await self._member_profiles.annotate(members)
        # A member whose main business is a hotel or a textile mill cannot be
        # moved by a computing-power story, whatever the theme page says: on
        # 2026-11-20 首旅酒店 (hotels 93.4%) sat in 阿里概念 and 华升股份
        # (textiles 82.1%) in 算力租赁. Dropping them before the shortlist is
        # what the revenue ranking could not do.
        # 2026-12-15: apply the gate before the short-list early return too.
        # 甲骨文云这类小题材成员不足 5 只时曾直接跳过主营过滤，齐心集团、
        # 万通发展等弱关联票就这样进了正文。
        on_topic = [
            member
            for member in members
            if not _off_topic_business(profiles.get(member, ""))
        ]
        if len(on_topic) >= MIN_BUSINESS_MATCH:
            members = on_topic
        else:
            logger.warning(
                "Business gate %s: %d/%d on topic, kept the original list",
                theme_name,
                len(on_topic),
                len(members),
            )
        if len(members) <= MEMBER_LIMIT:
            return self._cap_repeats(
                self._prefer_focus(list(members), focus_stocks or [], members),
                list(members),
            )
        excerpt = " ".join(matching_text(item).split())[:800]
        # Only the names whose business is large enough for the story to move
        # reach the model; the page order's tail is kept out of the prompt,
        # not out of the member list.
        shortlist = rank_candidates(members, profiles)
        listing = render_listing(shortlist, profiles, len(shortlist))
        try:
            response = await self.client.complete(
                system=MEMBER_RANK_PROMPT,
                user=f"新闻：{excerpt}\n\n题材：{theme_name}\n成分股：{listing}",
                temperature=0,
                max_tokens=160,
            )
        except Exception as exc:  # noqa: BLE001 - page order is still a valid line
            logger.warning("Member re-rank failed for %s: %s", theme_name, exc)
            return pick_members(members, MEMBER_LIMIT)
        parsed = parse_json_response(response or "")
        raw = parsed.get("picks") if isinstance(parsed, dict) else None
        picked: list[str] = []
        if isinstance(raw, list):
            for entry in raw:
                name = str(entry or "").strip()
                name = name.split("（")[0].split("(")[0].strip()
                if not name:
                    continue
                for member in members:
                    if name in member and member not in picked:
                        picked.append(member)
                        break
        # A floor, not a quota: three relevant names stand. The top-up follows
        # the profile shortlist rather than the page order, so a thin answer is
        # still filled with names the story can move.
        for member in shortlist:
            if len(picked) >= MEMBER_FLOOR:
                break
            if member not in picked:
                picked.append(member)
        picks = picked[:MEMBER_LIMIT]
        # Keep the model's length: the cap swaps, it never pads.
        final = diversify(picks, profiles, len(picks))
        # 业务相关不等于全报只点一次：同一只票连着出现在三条新闻里，读者会
        # 以为题材就这几家公司。换人时只从本题材的短名单里挑没上过场的，
        # 行数保持不变——短一行比重复一次更糟。
        # 盘面优先：窗口里点过名、今天又落在同一条线上的票排在前面。
        # 只做排序与合并，不新增成分股之外的名字。
        final = self._prefer_focus(final, focus_stocks or [], members)
        final = self._cap_repeats(final, shortlist)
        # Where the model's picks sit in lianban's own order. If they cluster in
        # the first thirty, the 120-name window is mostly dead weight and can be
        # tightened without losing anything.
        positions = [members.index(name) + 1 for name in final if name in members]
        logger.warning(
            "Member re-rank %s: %s | 原序位置 %s",
            theme_name,
            "、".join(final),
            positions,
        )
        # 资金承载：这一行里哪几只不是靠主营待在这条线上。只打日志与回填
        # 字段，不参与上面的任何一步取舍——先跑一段，看标注准不准。
        marks = carry_marks(final, profiles)
        if carry is not None:
            carry.update(marks)
        funds = [name for name in final if marks.get(name) == CARRY_FUNDS]
        logger.warning(
            "资金承载 %s: %d/%d 只 | 画像缺 %d 只%s",
            theme_name,
            len(funds),
            len(final),
            sum(1 for name in final if name not in marks),
            f"（{'、'.join(funds)}）" if funds else "",
        )
        return final

    @staticmethod
    def _expand_request_source_refs(
        blocks: list[ContentBlock],
        tool_results: list[ToolResult],
    ) -> None:
        """Expand a request-level citation to its concrete result citations."""
        request_sources = {
            (result.block_id, result.request_id): [
                f"{result.request_id}-{index}"
                for index, _ in enumerate(result.results, start=1)
            ]
            for result in tool_results
        }
        for block in blocks:
            expanded = []
            for source_ref in block.source_refs:
                expanded.extend(
                    request_sources.get((block.id, source_ref), [source_ref])
                )
            block.source_refs = list(dict.fromkeys(expanded))

    async def _plan_and_execute_tools(
        self, item: ContentItem, profile: LoadedProfile
    ) -> list[ToolResult]:
        allowed = {
            block.id: set(block.tools)
            for block in profile.definition.enrichment.blocks
        }
        if not any(allowed.values()):
            return []

        def validate_tool_plan(plan: ToolPlan) -> None:
            for request in plan.tool_requests[:MAX_TOOL_REQUESTS]:
                if request.block_id not in allowed:
                    raise ValueError(f"Tool request targets unknown block: {request.block_id}")
                if request.tool not in allowed[request.block_id]:
                    raise ValueError(
                        f"Tool {request.tool} is not allowed for block {request.block_id}"
                    )

        plan = await self._complete_model(
            ToolPlan,
            system=tool_planning_prompt(profile.definition.enrichment.blocks),
            user=item_context(item, profile, include_content=True),
            error_message="Invalid enrichment tool plan",
            validator=validate_tool_plan,
        )

        results = []
        seen = set()
        history_requested = False
        for request in plan.tool_requests[:MAX_TOOL_REQUESTS]:
            if request.tool == "history_search":
                if history_requested:
                    continue
                history_requested = True
            key = (request.block_id, request.tool, json.dumps(request.arguments, sort_keys=True))
            if key in seen:
                continue
            seen.add(key)
            results.append(
                await self.tools.execute(
                    request_id=f"tool-{len(results) + 1}",
                    block_id=request.block_id,
                    tool=request.tool,
                    arguments=request.arguments,
                    current_item=item,
                )
            )
        return results

    async def _generate_artifact(
        self,
        item: ContentItem,
        profile: LoadedProfile,
        language: str,
        tool_results: list[ToolResult],
    ) -> GeneratedArtifact:
        configured_blocks = profile.definition.enrichment.blocks
        result_block_ids = {result.block_id for result in tool_results}
        base_blocks = [
            block for block in configured_blocks if block.id not in result_block_ids
        ]
        title = ""
        generated_by_id: dict[str, ContentBlock] = {}

        if base_blocks:
            required_base_ids = {
                block.id for block in base_blocks if not block.optional
            }
            allowed_base_ids = {block.id for block in base_blocks}
            configured_ids = {block.id for block in configured_blocks}

            def validate_required_blocks(generated: GeneratedArtifact) -> None:
                generated_ids = [block.id for block in generated.blocks]
                # A block a tool already filled is dropped further down
                # instead of failing the item. Rejecting it here made the two
                # checks disagree, so a model that repeated a tool-backed
                # block lost the whole item.
                unknown = set(generated_ids) - configured_ids
                if unknown:
                    raise ValueError(
                        "unknown blocks: " + ", ".join(sorted(unknown))
                    )
                if len(generated_ids) != len(set(generated_ids)):
                    raise ValueError("duplicate block IDs")
                missing = required_base_ids - set(generated_ids)
                if missing:
                    raise ValueError(
                        "missing required blocks: " + ", ".join(sorted(missing))
                    )

            generated = await self._complete_model(
                GeneratedArtifact,
                system=artifact_prompt(profile, language, base_blocks),
                user=(
                    item_context(item, profile, include_content=True)
                    + "\n\n# Tool results\n\nNo tool results are available to these blocks."
                ),
                error_message="Invalid enrichment artifact",
                validator=validate_required_blocks,
            )
            title = generated.title.strip()
            allowed_ids = {block.id for block in base_blocks}
            for generated_block in generated.blocks:
                if generated_block.id not in allowed_ids:
                    if generated_block.id in configured_ids:
                        continue
                    raise ValueError(
                        f"Artifact contains unknown block: {generated_block.id}"
                    )
                if generated_block.id in generated_by_id:
                    raise ValueError(
                        f"Artifact contains duplicate block: {generated_block.id}"
                    )
                generated_by_id[generated_block.id] = generated_block
            missing = {
                block.id
                for block in base_blocks
                if not block.optional and block.id not in generated_by_id
            }
            if missing:
                raise ValueError(
                    f"Artifact is missing required blocks: {', '.join(sorted(missing))}"
                )

        for block in configured_blocks:
            if block.id not in result_block_ids:
                continue
            block_results = [
                result for result in tool_results if result.block_id == block.id
            ]
            response_model = GeneratedBlockWithHeader if not title else GeneratedBlock

            def validate_requested_block(generated: GeneratedBlock) -> None:
                if generated.block is None:
                    if not block.optional:
                        raise ValueError(f"missing required block: {block.id}")
                    return
                if generated.block.id != block.id:
                    raise ValueError(
                        f"block ID {generated.block.id} does not match {block.id}"
                    )

            generated = await self._complete_model(
                response_model,
                system=block_prompt(
                    profile,
                    language,
                    block,
                    include_header=not title,
                ),
                user=(
                    item_context(item, profile, include_content=True)
                    + f"\n\n# Tool results for block `{block.id}`\n\n"
                    + tool_results_text(block_results)
                ),
                error_message=f"Invalid enrichment block: {block.id}",
                validator=validate_requested_block,
            )

            if not title:
                title = generated.title.strip()
            if generated.block is None:
                if not block.optional:
                    raise ValueError(f"Artifact is missing required block: {block.id}")
                continue
            if generated.block.id != block.id:
                raise ValueError(
                    f"Artifact block {generated.block.id} does not match requested block {block.id}"
                )
            generated_by_id[block.id] = generated.block

        if not title:
            raise ValueError("Enrichment artifact title cannot be empty")
        blocks = [
            generated_by_id[block.id]
            for block in configured_blocks
            if block.id in generated_by_id
        ]
        configured_by_id = {block.id: block for block in configured_blocks}
        for generated_block in blocks:
            generated_block.primary = configured_by_id[generated_block.id].primary
        return GeneratedArtifact(title=title, blocks=blocks)

    @staticmethod
    def _sources_from_tool_results(
        results: list[ToolResult],
    ) -> dict[str, ArtifactSource]:
        sources = {}
        for result in results:
            for index, entry in enumerate(result.results, start=1):
                source_id = f"{result.request_id}-{index}"
                sources[source_id] = ArtifactSource(
                    id=source_id,
                    title=entry["title"],
                    url=entry["url"],
                )
        return sources

    @staticmethod
    def _validate_blocks(
        blocks: list[ContentBlock],
        profile: LoadedProfile,
        tool_results: list[ToolResult],
    ) -> None:
        configured: dict[str, ProfileBlock] = {
            block.id: block for block in profile.definition.enrichment.blocks
        }
        seen = set()
        for block in blocks:
            if block.id not in configured:
                raise ValueError(f"Artifact contains unknown block: {block.id}")
            if block.id in seen:
                raise ValueError(f"Artifact contains duplicate block: {block.id}")
            seen.add(block.id)
            if not block.title.strip() or not block.content.strip():
                raise ValueError(f"Artifact block {block.id} cannot be empty")
            block_source_ids = {
                f"{result.request_id}-{index}"
                for result in tool_results
                if result.block_id == block.id
                for index, _ in enumerate(result.results, start=1)
            }
            unknown_refs = set(block.source_refs) - block_source_ids
            if unknown_refs:
                raise ValueError(
                    f"Block {block.id} contains unknown source refs: "
                    f"{', '.join(sorted(unknown_refs))}"
                )
        required = {block.id for block in configured.values() if not block.optional}
        missing = required - seen
        if missing:
            raise ValueError(
                f"Artifact is missing required blocks: {', '.join(sorted(missing))}"
            )
