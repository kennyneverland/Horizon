"""Main orchestrator coordinating the entire workflow."""

import asyncio
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path
from typing import Dict, List, Literal, Optional
from urllib.parse import unquote_plus, urlsplit
import httpx
from rich.console import Console

from .console_icons import get_icons
from .models import Config, ContentItem
from .storage.manager import StorageManager, safe_output_path
from .services.email import EmailManager
from .services.webhook import WebhookNotifier
from .services.wechat import WeChatNotifier
from .scrapers.base import BaseScraper
from .scrapers.github import GitHubScraper
from .scrapers.hackernews import HackerNewsScraper
from .scrapers.rss import RSSScraper
from .scrapers.reddit import RedditScraper
from .scrapers.telegram import TelegramScraper
from .scrapers.twitter import TwitterScraper
from .scrapers.twitter_playwright import TwitterPlaywrightScraper
from .scrapers.openbb import OpenBBScraper
from .scrapers.ossinsight import OSSInsightScraper
from .scrapers.gdelt import GDELTScraper
from .scrapers.google_news import GoogleNewsScraper
from .scrapers.insightintochina import InsightIntoChinaScraper
from .ai.client import AIClient, create_ai_client
from .ai.errors import AIProviderUnavailableError
from .processing import opening
from .processing.tradability import applies_to as tradability_applies
from .processing.tradability import capped_score
from .ai.analyzer import ContentAnalyzer
from .ai.summarizer import DailySummarizer
from .ai.enricher import ContentEnricher, EnrichmentBatchResult

# 硬闸门：超期条目不进当日要闻。抓取窗口是 24 小时，但 feed 会回填旧稿、
# 或把 updated 当发布时间，老稿仍能穿过来。AUDIT 2026-12-09 的验收标准
# 是「事件日期超 7 天不入当日要闻」，在这里落地。
STALE_ITEM_DAYS = 7


def drop_stale_items(items, *, days: int = STALE_ITEM_DAYS, now=None):
    """Return ``(kept, dropped_count)`` after removing items older than ``days``.

    Items without a publish time are kept: we cannot prove they are stale, and
    dropping them would silently empty the feeds that never publish a date.
    """
    moment = now or datetime.now(timezone.utc)
    cutoff = moment - timedelta(days=days)
    kept = []
    dropped = 0
    for item in items:
        published = getattr(item, "published_at", None)
        if published is None:
            kept.append(item)
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        if published < cutoff:
            dropped += 1
            continue
        kept.append(item)
    return kept, dropped
from .ai.tokens import get_usage_snapshot
from .processing import ProfileRegistry
from .processing.content import COMMENTS_MARKER, split_content
from .processing.digest_rules import (
    apply_digest_with_rules,
    filter_items_with_cross_group_dedup,
)
from .processing.tools import ToolRegistry


# 仓库根：发布目录、模板等一律以此为锚，不押当前工作目录。
_REPO_ROOT = Path(__file__).resolve().parents[1]


_TRACKING_QUERY_PARAMETERS = {
    "_ga",
    "dclid",
    "fbclid",
    "gclid",
    "igshid",
    "li_fat_id",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "ttclid",
    "twclid",
    "vero_id",
}


def _deduplication_url_key(url: str) -> tuple[str, str, str, str, Optional[int], str, str]:
    """Return a conservative URL identity key for cross-source deduplication."""
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if (scheme, port) in {("http", 80), ("https", 443)}:
        port = None

    path = parsed.path.rstrip("/") or "/"
    query_parts = []
    for part in parsed.query.split("&") if parsed.query else []:
        name = unquote_plus(part.partition("=")[0]).lower()
        if name.startswith("utm_") or name in _TRACKING_QUERY_PARAMETERS:
            continue
        query_parts.append(part)

    return (
        scheme,
        parsed.username or "",
        parsed.password or "",
        host,
        port,
        path,
        "&".join(query_parts),
    )


def _digest_card_desc(summary: str, limit: int = 100) -> str:
    """早报没有单句定性，卡片描述取正文里信息量最大的第一段。

    「从 453 条内容中筛选出 33 条」这种计数句对读者没有信息量，跳过；
    往下取隔夜外围那一行，那里有具体指数与个股幅度，转发时一眼能看出
    今天该关注什么。
    """
    for raw in (summary or "").splitlines():
        line = raw.strip().lstrip(">").strip()
        if not line or line.startswith(("#", "---", "|")):
            continue
        plain = re.sub(r"[*_`\[\]()]|「|」", "", line)
        plain = re.sub(r"\s+", " ", plain).strip()
        if not plain:
            continue
        if re.match(r"^从\s*\d+\s*条内容中筛选出\s*\d+\s*条", plain):
            continue
        return plain[:limit]
    return ""


@dataclass
class BalancedDigestResult:
    """Items and selection statistics from balanced digest filtering."""

    items: List[ContentItem]
    enabled: bool = False
    group_counts: Dict[str, int] = field(default_factory=dict)
    group_limits: Dict[str, Optional[int]] = field(default_factory=dict)
    duplicate_categories: List[str] = field(default_factory=list)


@dataclass
class FilteringPipelineResult:
    """Items and statistics from score, topic, and digest filtering."""

    items: List[ContentItem]
    threshold_count: int
    topic_dedup_count: int
    topic_dedup_removed: int
    balanced_digest: BalancedDigestResult
    eligible_count: Optional[int] = None


@dataclass
class SourceFetchOutcome:
    """Result of fetching one configured source."""

    source_name: str
    status: Literal["success", "empty", "partial_failure", "failure"]
    items: List[ContentItem] = field(default_factory=list)
    error: Optional[str] = None
    failures: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        result: Dict[str, object] = {
            "source": self.source_name,
            "status": self.status,
            "item_count": len(self.items),
        }
        if self.error is not None:
            result["error"] = self.error
        if self.failures:
            result["failures"] = self.failures
        return result


@dataclass
class FetchReport:
    """Aggregate diagnostics for one fetch across configured sources."""

    outcomes: List[SourceFetchOutcome] = field(default_factory=list)

    @property
    def status(self) -> Literal["not_attempted", "success", "partial_failure", "failure"]:
        if not self.outcomes:
            return "not_attempted"
        if self.all_failed:
            return "failure"
        if self.failed_count:
            return "partial_failure"
        return "success"

    @property
    def failed_count(self) -> int:
        return sum(outcome.status in {"failure", "partial_failure"} for outcome in self.outcomes)

    @property
    def all_failed(self) -> bool:
        return bool(self.outcomes) and all(outcome.status == "failure" for outcome in self.outcomes)

    def failure_message(self) -> str:
        failures = "; ".join(
            f"{outcome.source_name}: {outcome.error or 'unknown error'}"
            for outcome in self.outcomes
            if outcome.status == "failure"
        )
        return f"All {len(self.outcomes)} attempted sources failed ({failures})"

    def to_dict(self) -> Dict[str, object]:
        return {
            "status": self.status,
            "attempted": len(self.outcomes),
            "successful": len(self.outcomes) - self.failed_count,
            "empty": sum(outcome.status == "empty" for outcome in self.outcomes),
            "failed": self.failed_count,
            "partial_failure": sum(outcome.status == "partial_failure" for outcome in self.outcomes),
            "item_count": sum(len(outcome.items) for outcome in self.outcomes),
            "sources": [outcome.to_dict() for outcome in self.outcomes],
        }


_AUDIO_PROGRAM_MARKERS = (
    "fm-radio",
    "fm radio",
    "fmradio",
    "播客",
    "podcast",
    "音频节目",
    "音频版",
    "视频节目",
    "直播回放",
)


def _is_audio_program(item) -> bool:
    """True for podcast, radio and video-programme entries.

    These are episodes rather than a single reportable event: the title names a
    show and a date, so scoring them on "commercial significance" only ever
    returns a number that means nothing, and one of them took a slot in 中国股市
    on 2026-11-23 at 7.5. Dropping them before the scoring pass keeps the pool
    to items that can be cited as a piece of news.
    """
    title = str(getattr(item, "title", "") or "").lower().replace(" ", "")
    return any(marker.replace(" ", "") in title for marker in _AUDIO_PROGRAM_MARKERS)


class HorizonOrchestrator:
    """Orchestrates the complete workflow for content aggregation and analysis."""

    icons = get_icons()

    def __init__(
        self,
        config: Config,
        storage: StorageManager,
        console: Optional[Console] = None,
        profiles: Optional[ProfileRegistry] = None,
        posts_dir: Optional[Path] = None,
    ):
        """Initialize orchestrator.

        Args:
            config: Application configuration
            storage: Storage manager
            console: Shared Rich Console instance
            profiles: Profile registry override
            posts_dir: Where daily posts go; defaults to the repo docs/_posts
        """
        self.config = config
        self.storage = storage
        self.posts_dir = (
            Path(posts_dir) if posts_dir else _REPO_ROOT / "docs" / "_posts"
        )
        self.console = console or Console(stderr=True)
        self.icons = get_icons(config.display.icon_style)
        self.profiles = profiles or ProfileRegistry.load(
            Path(config.processing.profiles_dir), config.processing.default_profile
        )
        self.profiles.validate_source_references(
            config.sources.model_dump(mode="json")
        )
        for profile_id in config.processing.profile_settings:
            self.profiles.get(profile_id)
        if config.digest.profile_order:
            configured_profiles = set(config.digest.profile_order)
            unknown_profiles = configured_profiles - self.profiles.ids
            if unknown_profiles:
                raise ValueError(
                    "digest.profile_order contains unknown profiles "
                    f"({', '.join(sorted(unknown_profiles))})"
                )
            config.digest.profile_order.extend(
                profile.id
                for profile in self.profiles.profiles
                if profile.id not in configured_profiles
            )
        self.profiles.validate_digest_references(config.digest)
        self.email_manager = EmailManager(config.email, console=self.console) if config.email else None
        self.webhook_notifier = (
            WebhookNotifier(config.webhook, console=self.console, icons=self.icons)
            if config.webhook and config.webhook.enabled
            else None
        )
        self.wechat_notifier = (
            WeChatNotifier(config.wechat, self.storage, console=self.console, icons=self.icons)
            if config.wechat and config.wechat.enabled
            else None
        )
        self.last_fetch_report: Optional[FetchReport] = None

    @cached_property
    def ai_client(self) -> AIClient:
        """Share one client and account selection across the run's AI stages."""
        return create_ai_client(self.config.ai)

    async def run(self, force_hours: Optional[int] = None) -> None:
        """Execute the complete workflow.

        Args:
            force_hours: Hours already returned by collection_hours(). This
                method does not check the window again.
        """
        self.console.print(
            f"[bold cyan]{self.icons['start']} Horizon - Starting aggregation...[/bold cyan]\n"
        )

        # Check email subscriptions if configured
        if (
            self.email_manager
            and self.config.email
            and self.config.email.enabled
            and self.config.email.imap_enabled
        ):
            self.console.print(f"{self.icons['email']} Checking for new email subscriptions...")
            self.email_manager.check_subscriptions(self.storage)

        try:
            # 0. 开盘异动按 09:45 口径、09:50 取数（opening.READ_AT），任务是 09:35 触发的。
            # 这里只起一个任务让它睡到 09:50 再抓，抓新闻、打分照常并行；等到
            # 组装摘要时才 await 它，那时早就回来了。串行等这五分钟会把推送整体
            # 再推后五分钟，而这五分钟本来就有别的事在做。
            self._opening_task = None
            try:
                compact = datetime.now(timezone.utc).strftime("%Y%m%d")
                self._opening_task = asyncio.create_task(
                    opening.fetch_opening(compact, at=opening.READ_AT, store=opening.STORE)
                )
            except Exception:  # noqa: BLE001 - 开盘块可选，opening 内部已记日志
                self._opening_task = None

            # 1. Determine time window
            since = self._determine_time_window(force_hours)
            self.console.print(
                f"{self.icons['date']} Fetching content since: "
                f"{since.strftime('%Y-%m-%d %H:%M:%S')}\n"
            )

            # 2. Fetch content from all sources
            all_items = await self.fetch_all_sources(since)
            self.console.print(
                f"{self.icons['fetched']} Fetched {len(all_items)} items from all sources\n"
            )

            # 2.5 硬闸门：超 7 天的条目不进当日要闻
            all_items, stale_dropped = drop_stale_items(all_items)
            if stale_dropped:
                self.console.print(
                    f"{self.icons['cleanup']} Dropped {stale_dropped} items older "
                    f"than {STALE_ITEM_DAYS} days\n"
                )

            if self.last_fetch_report and self.last_fetch_report.all_failed:
                raise RuntimeError(self.last_fetch_report.failure_message())

            if not all_items:
                self.console.print("[yellow]No new content found. Exiting.[/yellow]")
                return

            # 3. Merge cross-source duplicates (same URL from different sources)
            merged_items = self.merge_cross_source_duplicates(all_items)
            if len(merged_items) < len(all_items):
                self.console.print(
                    f"{self.icons['merge']} Merged "
                    f"{len(all_items) - len(merged_items)} cross-source duplicates "
                    f"→ {len(merged_items)} unique items\n"
                )

            # 播客、电台、视频节目是节目单而不是一条新闻，打分前就剔掉
            audio_items = [item for item in merged_items if _is_audio_program(item)]
            if audio_items:
                merged_items = [
                    item for item in merged_items if not _is_audio_program(item)
                ]
                self.console.print(
                    f"{self.icons['cleanup']} Dropped {len(audio_items)} "
                    f"audio/video programme items\n"
                )

            # 4. Analyze with AI
            analyzed_items = await self.analyze_items(merged_items)
            self.console.print(
                f"{self.icons['ai']} Analyzed {len(analyzed_items)} items with AI\n"
            )

            # 4.5 中国股市板块的题材加权与落标门槛。只对 china-market 生效：
            # 早报其余板块要的是全球视野，被 A 股当下在炒什么牵着走就成了追热点。
            #
            # 加权的两类依据，都是「预期」而不是「兑现」：
            #   十日主线——该题材所属产业线在过去十个交易日的涨停天数，一天涨停是
            #     轮动，十天里六天有涨停才是市场真正在付钱的方向；最近两个交易日被
            #     lianban 标记过热的线不加权，涨停数超标之后常见快速回落。
            #   信号类型——国家级产业政策、交易所/监管的市场制度调整、产业链涨价，
            #     都在兑现之前就改变预期；订单、中标、合同与地方规划只是确认已经
            #     买过的东西，能过传导闸但不进加权。
            # 两者取较大值而不是相加，一条新闻最多抬 1.0。
            #
            # 落标门槛：中国股市板块至少 60% 的条目要能落到 A 股题材，否则这个板块
            # 与财经要闻就没有区别。落不到的条目不剔除，只扣 0.3，让能落标的排在前面。
            try:
                from .processing.ashare_themes import ThemeIndex, matching_text
                from .processing.conduction import conduction_filter
                from .processing.theme_weight import (
                    LANDING_FLOOR,
                    UNMATCHED_PENALTY,
                    bonus_for,
                    describe,
                    is_confirmation,
                    load_line_map,
                    load_weights,
                    overheated_lines,
                    signal_bonus,
                )

                theme_index = ThemeIndex()
                weights = load_weights()
                line_map = load_line_map()
            except Exception as exc:  # noqa: BLE001 - 没有索引就不加权
                theme_index = None
                weights = {}
                line_map = {}
                self.console.print(f"[yellow]Theme weighting skipped: {exc}[/yellow]")

            if theme_index is not None and theme_index.available:
                china_items = []
                for item in analyzed_items:
                    processing = item.processing
                    analysis = processing.analysis if processing else None
                    classification = processing.classification if processing else None
                    if analysis is None or classification is None:
                        continue
                    if classification.profile != "china-market":
                        continue
                    text = matching_text(item)
                    themes = theme_index.match(text)
                    gated = (
                        conduction_filter(
                            [dict(theme) for theme in themes],
                            text,
                            str(getattr(item, "id", "")),
                        )
                        if themes
                        else []
                    )
                    names = [str(theme["name"]) for theme in gated]
                    if names:
                        analysis.theme_names = names
                    china_items.append((item, text, names))

                landed = sum(1 for _, _, names in china_items if names)
                total = len(china_items)
                if total:
                    rate = landed / total
                    self.console.print(
                        f"{self.icons['detail']} 中国股市落标率：{landed}/{total} "
                        f"= {rate:.0%}"
                    )
                    if rate < LANDING_FLOOR:
                        # 报标题，不只报总数：2026-12-08 只打了 34/94，新增那 2 条是什么无从查起。
                        missing_titles = [
                            str(getattr(item, "title", "") or "")[:50]
                            for item, _, names in china_items
                            if not names
                        ]
                        if missing_titles:
                            self.console.print(
                                f"      未落标 {len(missing_titles)} 条："
                                + " ｜ ".join(missing_titles)
                            )
                        for item, _, names in china_items:
                            if names:
                                continue
                            analysis = item.processing.analysis
                            if analysis.score is not None:
                                # 扣分是为了排序，不是判死刑：score 里减掉（正文
                                # 印的分要对得上名次），扣掉的量记在 landing_penalty
                                # 里，阈值判定再用 score + landing_penalty 还原。
                                # 不记这一笔，6.2 扣成 5.9 就永远过不了 6.0，
                                # 「不剔除、只扣 0.3」这句话就是假的。
                                analysis.landing_penalty = UNMATCHED_PENALTY
                                analysis.score = max(0.0, analysis.score - UNMATCHED_PENALTY)
                        self.console.print(
                            f"      低于 {LANDING_FLOOR:.0%}，未落标条目扣 "
                            f"{UNMATCHED_PENALTY} 分"
                        )

                lifted = {"主线": 0, "国家级产业政策": 0, "市场制度": 0, "产业链涨价": 0}
                hot = 0
                for item, text, names in china_items:
                    if not names:
                        continue
                    analysis = item.processing.analysis
                    hot_lines = overheated_lines(names, weights, line_map)
                    if hot_lines:
                        hot += 1
                        self.console.print(
                            f"      [dim]过热不加权：{'、'.join(hot_lines)} | "
                            f"{(item.title or '')[:32]}[/dim]"
                        )
                    signal, kind = signal_bonus(text)
                    if signal <= 0 and is_confirmation(text):
                        # 兑现型：订单、合同、中标、地方规划，主线与信号都不加
                        continue
                    mainline = 0.0 if hot_lines else bonus_for(names, weights, line_map)
                    if signal > mainline:
                        bonus, label = signal, kind
                    else:
                        bonus, label = mainline, ("主线" if mainline else "")
                    if bonus and analysis.score is not None:
                        before = analysis.score
                        analysis.score = min(10.0, before + bonus)
                        # 加权只服务排序。加了多少要单独记账，否则落盘和回查看到的
                        # 是被抬过的分，分不清“新闻本身弱”和“被加权抬高”。还有反方向：
                        # 过热线不加权，它的新闻分数会系统性偏低。
                        analysis.theme_lift = round(analysis.score - before, 4)
                        lifted[label] = lifted.get(label, 0) + 1
                summary = "、".join(f"{k} {v} 条" for k, v in lifted.items() if v)
                self.console.print(
                    f"{self.icons['detail']} 中国股市加权：{summary or '无'}；"
                    f"过热跳过 {hot} 条"
                )
                persistent = describe(weights)
                if persistent:
                    self.console.print(f"      10 日持续主线：{persistent}")

            # 4.6 评分埋点：把每条分析结果落盘，供事后评估筛选器。
            # 只写文件，不参与判定；写失败也不能拖垮出报。
            try:
                from .processing.analysis_log import write_analysis_log
                write_analysis_log(
                    analyzed_items,
                    self.config.processing.profile_settings,
                    self.storage.data_dir / "analysis",
                    default_profile=self.config.processing.default_profile,
                    tradability_gate=self.config.processing.tradability_gate,
                    console=self.console,
                )
            except Exception as exc:  # noqa: BLE001 - 埋点失败不影响出报
                self.console.print(f"[yellow]Analysis log skipped: {exc}[/yellow]")

            # 5. Filter, deduplicate, and balance the digest
            filtering_result = await self.select_digest_items(
                analyzed_items,
            )
            important_items = filtering_result.items
            self._require_digest_items(important_items)

            # Show per-sub-source selection breakdown
            selected_counts: Dict[str, int] = defaultdict(int)
            for item in important_items:
                key = f"{item.source_type.value}/{self._sub_source_label(item)}"
                selected_counts[key] += 1
            for source_key, count in sorted(selected_counts.items()):
                self.console.print(f"      {self.icons['detail']} {source_key}: {count}")
            self.console.print("")

            # 6. Search related stories + enrich with background knowledge (2nd AI pass)
            enrichment_result = await self.enrich_items(important_items)
            if enrichment_result.status == "failure":
                raise RuntimeError(
                    f"Enrichment failed for all {len(important_items)} selected items: "
                    + ", ".join(enrichment_result.failed_ids)
                )

            # 7. Generate and save daily summaries for each configured language
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            # 开盘异动：走到这里已经是 09:50 以后，09:50 取的那份早回来了。
            opening_snapshot = None
            if getattr(self, "_opening_task", None) is not None:
                # 09:02 起跑、09:45 取数，这里可能要等到十点前。先说一声：日志
                # 静默十几分钟很容易被当成卡死（2026-11-23 晚报就这样被手动
                # 取消过一次），而这一段恰恰是在按设计等数据。
                if not self._opening_task.done():
                    self.console.print(
                        f"{self.icons['date']} Waiting for the 09:50 opening block…\n"
                    )
                try:
                    opening_snapshot = await self._opening_task
                except Exception:  # noqa: BLE001 - 少一块不该让早报失败
                    opening_snapshot = None
            # 4.7 早报落盘：入报条目连同题材与个股名单写一份结构化档案。
            # 页面渲染完条目就没了（items are never serialised），第二天没法回头核
            # 「这条新闻的题材、题材的个股，市场认不认」。只写不读，失败不拖垮出报。
            try:
                from .processing.morning_history import write_morning_history
                write_morning_history(
                    important_items,
                    self.storage.data_dir / "morning_history",
                    today=today,
                    analyzed=len(analyzed_items),
                    fetched=len(all_items),
                    merged=len(merged_items),
                    console=self.console,
                )
            except Exception as exc:  # noqa: BLE001 - 落盘失败不影响出报
                self.console.print(f"[yellow]Morning history skipped: {exc}[/yellow]")

            # 4.8 候选池全量存档：入报的 33 条之外，被筛掉的几百条也留一份。
            # 共振回查要按题材纵向找新闻，而 33 条是横向榜单，回答不了「这个题材
            # 过去三天有没有新闻」。只存抓取源的事实字段，不存模型摘要。
            try:
                from .processing.news_pool import write_news_pool
                write_news_pool(
                    analyzed_items,
                    self.storage.data_dir / "news_pool",
                    today=today,
                    analyzed=len(analyzed_items),
                    console=self.console,
                )
            except Exception as exc:  # noqa: BLE001 - 落盘失败不影响出报
                self.console.print(f"[yellow]News pool skipped: {exc}[/yellow]")

            # P1-12 口径对账（12-22 定稿）：四个数一起打日志、写 morning_history.counts。
            # 报告统计行「从 N 条内容中筛选出 M 条」的 N 改用「分析后」数
            # （len(analyzed_items)），与 news_pool / morning_history 的 analyzed 一致；
            # 不再用抓取原始数（len(all_items)，在陈旧剔除与跨源去重之前）。
            self.console.print(
                f"   Counts: 抓取 {len(all_items)} | 去重后 {len(merged_items)} "
                f"| 分析后 {len(analyzed_items)} | 入报 {len(important_items)}"
            )
            # 隔夜事件一句。只在中英双语里有中文时才需要，模型调用一次、两个
            # 语言共用；取不到就空串，_overnight_block 少印一行。
            event_note = await self._event_note() if "zh" in self.config.ai.languages else ""

            for lang in self.config.ai.languages:
                language_items = [
                    item for item in important_items
                    if item.processing and lang in item.processing.artifacts
                ]
                try:
                    _summarizer_client = self.ai_client
                except Exception:  # noqa: BLE001 - 无密钥时重点注意题材降级不印，不挡早报
                    _summarizer_client = None
                summarizer = DailySummarizer(
                    profile_names=self.profiles.names,
                    profile_order=self.config.digest.profile_order,
                    ai_client=_summarizer_client,
                )
                summary = await summarizer.generate_summary(
                    language_items,
                    today,
                    len(analyzed_items),
                    language=lang,
                    opening_snapshot=opening_snapshot,
                    event_note=event_note,
                )

                # 2026-12-29：早报正文实际渲染的成员对（资金承载覆盖率分母）补写进
                # morning_history；渲染在 write_morning_history 之后，只能渲染完再回写。
                if lang == "zh":
                    try:
                        from .processing.morning_history import write_rendered_pairs
                        # 渲染跑过就落盘（哪怕 0 对），空列表表示当日正文没有渲染成员行，
                        # 避免被当成历史缺字段回退到全部 (题材, 代码) 对。
                        _rp = getattr(summarizer, "_rendered_pairs", None) or []
                        write_rendered_pairs(
                            self.storage.data_dir / "morning_history", today, _rp
                        )
                    except Exception as exc:  # noqa: BLE001
                        self.console.print(f"[yellow]Rendered pairs skipped: {exc}[/yellow]")

                # 2026-12-15：早报隔夜外围落盘，供当日晚报回看「隔夜传导兑现」。
                # 失败不影响出报。
                snap = getattr(summarizer, "_overnight_snapshot", None)
                if lang == "zh" and isinstance(snap, dict) and snap:
                    try:
                        snap_dir = self.storage.data_dir / "morning_overnight"
                        snap_dir.mkdir(parents=True, exist_ok=True)
                        (snap_dir / f"{today}.json").write_text(
                            json.dumps(snap, ensure_ascii=False, indent=1),
                            encoding="utf-8",
                        )
                    except Exception as exc:  # noqa: BLE001
                        self.console.print(
                            f"[yellow]Morning overnight snapshot skipped: {exc}[/yellow]"
                        )

                # Save to data/summaries/
                summary_path = self.storage.save_daily_summary(today, summary, language=lang)
                self.console.print(
                    f"{self.icons['save']} Saved {lang.upper()} summary to: {summary_path}\n"
                )

                # Copy to docs/ for GitHub Pages
                try:
                    post_filename = f"{today}-summary-{lang}.md"
                    posts_dir = self.posts_dir
                    posts_dir.mkdir(parents=True, exist_ok=True)

                    dest_path = safe_output_path(posts_dir, post_filename)

                    # Add Jekyll front matter
                    card_desc = _digest_card_desc(summary)
                    front_matter = (
                        "---\n"
                        "layout: default\n"
                        f"title: \"Horizon Summary: {today} ({lang.upper()})\"\n"
                        f"date: {today}\n"
                        f"lang: {lang}\n"
                        + (
                            f"description: {json.dumps(card_desc, ensure_ascii=False)}\n"
                            if card_desc
                            else ""
                        )
                        + "---\n\n"
                    )

                    # Strip leading H1 header to avoid duplication with Jekyll title
                    summary_content = summary
                    first_line = summary_content.strip().split("\n")[0]
                    if first_line.startswith("# "):
                        parts = summary_content.split("\n", 1)
                        if len(parts) > 1:
                            summary_content = parts[1].strip()

                    with open(dest_path, "w", encoding="utf-8") as f:
                        f.write(front_matter + summary_content)

                    self.console.print(
                        f"{self.icons['document']} Copied {lang.upper()} summary "
                        f"to GitHub Pages: {dest_path}\n"
                    )
                except Exception as e:
                    self.console.print(
                        f"[yellow]{self.icons['warning']} Failed to copy "
                        f"{lang.upper()} summary to docs/: {e}[/yellow]\n"
                    )

                # Send email if configured
                if self.email_manager and self.config.email and self.config.email.enabled:
                    self.console.print(
                        f"{self.icons['email']} Sending {lang.upper()} email summary..."
                    )
                    subscribers = self.storage.load_subscribers()
                    subject = f"Horizon Summary ({lang.upper()}) - {today}"
                    self.email_manager.send_daily_summary(summary, subject, subscribers)

                # Send webhook notification if configured
                if self.webhook_notifier:
                    await self.webhook_notifier.send_daily_summary(
                        summary=summary,
                        important_items=language_items,
                        all_items_count=len(analyzed_items),
                        date=today,
                        lang=lang,
                        summarizer=summarizer,
                    )
                if self.wechat_notifier:
                    await self.wechat_notifier.send_daily_summary(summary, lang)

            self.console.print(
                f"[bold green]{self.icons['success']} "
                "Horizon completed successfully![/bold green]"
            )
            usage = get_usage_snapshot()
            if usage.total_tokens > 0:
                self.console.print(
                    f"\n{self.icons['tokens']} Token usage this run: "
                    f"{usage.total_tokens} tokens "
                    f"(input: {usage.total_input_tokens}, output: {usage.total_output_tokens})"
                )
                for provider, u in sorted(usage.per_provider.items()):
                    if u.total <= 0:
                        continue
                    self.console.print(
                        f"   {self.icons['detail']} {provider}: {u.total} tokens "
                        f"(in: {u.input_tokens}, out: {u.output_tokens})"
                    )

        except Exception as e:
            self.console.print(
                f"[bold red]{self.icons['error']} Error: {e}[/bold red]"
            )

            # Send webhook failure notification if configured
            if self.webhook_notifier:
                await self.webhook_notifier.send_failure(
                    date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    error_message=str(e),
                )
            if self.wechat_notifier:
                await self.wechat_notifier.send_failure(
                    date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    error_message=str(e),
                )

            raise

    def _determine_time_window(self, force_hours: Optional[int] = None) -> datetime:
        hours = force_hours if force_hours is not None else self.config.collection.time_window_hours
        return datetime.now(timezone.utc) - timedelta(hours=hours)

    async def fetch_all_sources(self, since: datetime) -> List[ContentItem]:
        """Fetch content from all configured sources.

        This is a stable stage entry point for integrations such as MCP.

        Args:
            since: Fetch items published after this time

        Returns:
            List[ContentItem]: All fetched items
        """
        self.last_fetch_report = None
        async with httpx.AsyncClient(timeout=30.0) as client:
            tasks = []

            # GitHub sources
            if self.config.sources.github:
                github_scraper = GitHubScraper(self.config.sources.github, client)
                tasks.append(self._fetch_with_progress("GitHub", github_scraper, since))

            # Hacker News
            if self.config.sources.hackernews.enabled:
                hn_scraper = HackerNewsScraper(self.config.sources.hackernews, client)
                tasks.append(self._fetch_with_progress("Hacker News", hn_scraper, since))

            # RSS feeds
            if self.config.sources.rss:
                from .extractors import ExtractorRegistry
                rss_scraper = RSSScraper(
                    self.config.sources.rss,
                    client,
                    ExtractorRegistry(self.config.extractors),
                )
                tasks.append(self._fetch_with_progress("RSS Feeds", rss_scraper, since))

            # Reddit
            if self.config.sources.reddit.enabled:
                reddit_scraper = RedditScraper(self.config.sources.reddit, client)
                tasks.append(self._fetch_with_progress("Reddit", reddit_scraper, since))

            # Telegram
            if self.config.sources.telegram.enabled:
                telegram_scraper = TelegramScraper(self.config.sources.telegram, client)
                tasks.append(self._fetch_with_progress("Telegram", telegram_scraper, since))

            # Twitter (Apify or Playwright mode)
            if self.config.sources.twitter and self.config.sources.twitter.enabled:
                tw_cfg = self.config.sources.twitter
                if tw_cfg.mode == "playwright":
                    twitter_scraper = TwitterPlaywrightScraper(tw_cfg)
                else:
                    twitter_scraper = TwitterScraper(tw_cfg, client)
                tasks.append(self._fetch_with_progress("Twitter", twitter_scraper, since))

            # OpenBB (financial news / filings via the OpenBB Platform SDK)
            if self.config.sources.openbb and self.config.sources.openbb.enabled:
                openbb_scraper = OpenBBScraper(self.config.sources.openbb, client)
                tasks.append(self._fetch_with_progress("OpenBB", openbb_scraper, since))

            # OSS Insight trending repos
            if self.config.sources.ossinsight and self.config.sources.ossinsight.enabled:
                oss_scraper = OSSInsightScraper(self.config.sources.ossinsight, client)
                tasks.append(self._fetch_with_progress("OSS Insight", oss_scraper, since))

            # GDELT 2.0 DOC API (key-less global news)
            if self.config.sources.gdelt and self.config.sources.gdelt.enabled:
                gdelt_scraper = GDELTScraper(self.config.sources.gdelt, client)
                tasks.append(self._fetch_with_progress("GDELT", gdelt_scraper, since))

            # Google News RSS (key-less news search)
            if self.config.sources.google_news and self.config.sources.google_news.enabled:
                gn_scraper = GoogleNewsScraper(self.config.sources.google_news, client)
                tasks.append(self._fetch_with_progress("Google News", gn_scraper, since))

            # InsightIntoChina research list (HTML only, no RSS endpoint)
            if (
                self.config.sources.insightintochina
                and self.config.sources.insightintochina.enabled
            ):
                iic_scraper = InsightIntoChinaScraper(
                    self.config.sources.insightintochina, client
                )
                tasks.append(
                    self._fetch_with_progress("InsightIntoChina", iic_scraper, since)
                )

            # Fetch all concurrently
            outcomes = await asyncio.gather(*tasks)
            self.last_fetch_report = FetchReport(outcomes=list(outcomes))

            # Flatten successful and empty outcomes; failures remain in the report.
            all_items: List[ContentItem] = []
            for outcome in outcomes:
                all_items.extend(outcome.items)

            return all_items

    async def _fetch_with_progress(
        self, name: str, scraper: BaseScraper, since: datetime
    ) -> SourceFetchOutcome:
        """Fetch from a scraper with progress indication.

        Args:
            name: Source name for display
            scraper: Scraper instance
            since: Fetch items after this time

        Returns:
            SourceFetchOutcome: Named fetch result and diagnostics
        """
        self.console.print(f"{self.icons['fetch']} Fetching from {name}...")
        try:
            result = await scraper.fetch(since)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            self.console.print(f"[red]   Failed to fetch {name}: {error}[/red]")
            return SourceFetchOutcome(
                source_name=name,
                status="failure",
                error=error,
            )

        items = result.items
        self.console.print(f"   Found {len(items)} items from {name}")
        for source, error in result.failures.items():
            self.console.print(f"[yellow]   {name}/{source}: {error}[/yellow]")

        # Show per-sub-source breakdown when there are multiple sub-sources
        sub_counts: Dict[str, int] = defaultdict(int)
        for item in items:
            sub_counts[self._sub_source_label(item)] += 1
        if len(sub_counts) > 1:
            for sub, count in sorted(sub_counts.items()):
                self.console.print(f"      {self.icons['detail']} {sub}: {count}")

        return SourceFetchOutcome(
            source_name=name,
            status=result.status,
            items=items,
            error="; ".join(f"{source}: {error}" for source, error in result.failures.items()) or None,
            failures=result.failures,
        )

    @staticmethod
    def _sub_source_label(item: ContentItem) -> str:
        """Return a human-readable sub-source label for an item."""
        meta = item.metadata
        if meta.get("subreddit"):
            return f"r/{meta['subreddit']}"
        if meta.get("feed_name"):
            return meta["feed_name"]
        if meta.get("channel"):
            return f"@{meta['channel']}"
        if meta.get("period") and meta.get("repo"):
            return f"ossinsight:{meta.get('primary_language', 'all')}"
        if meta.get("repo"):
            return meta["repo"]
        if meta.get("watchlist"):
            return meta["watchlist"]
        if meta.get("source_name"):
            return meta["source_name"]
        if meta.get("gn_query"):
            return f"google_news:{meta['gn_query']}"
        if meta.get("domain"):
            return meta["domain"]
        return item.author or "unknown"

    def merge_cross_source_duplicates(self, items: List[ContentItem]) -> List[ContentItem]:
        """Merge items that point to the same URL from different sources.

        This is a stable stage helper for integrations such as MCP.

        Keeps the item with the richest content and combines metadata.

        Args:
            items: Items to deduplicate

        Returns:
            List[ContentItem]: Deduplicated items
        """
        # Group by normalized URL
        url_groups: Dict[tuple[object, ...], List[ContentItem]] = {}
        for item in items:
            if isinstance(item.profile, list):
                requested_profile: object = tuple(
                    profile_id.strip() for profile_id in item.profile
                )
            else:
                requested_profile = (item.profile or "auto").strip() or "auto"
            key = (*_deduplication_url_key(str(item.url)), requested_profile)
            url_groups.setdefault(key, []).append(item)

        merged = []
        for group in url_groups.values():
            group_copies = [item.model_copy(deep=True) for item in group]
            if len(group) == 1:
                merged.append(group_copies[0])
                continue

            # Pick the item with the richest content as primary
            primary = max(group_copies, key=lambda x: len(x.content or ""))

            # Merge metadata and source info from other items
            all_sources = []
            for item in group_copies:
                if item.source_type.value not in all_sources:
                    all_sources.append(item.source_type.value)
                # Merge metadata (engagement, discussion, etc.)
                for mk, mv in item.metadata.items():
                    if mk not in primary.metadata or not primary.metadata[mk]:
                        primary.metadata[mk] = mv

                # Append content (e.g., comments from another source)
                if item is not primary and item.content:
                    if primary.content and item.content not in primary.content:
                        primary.content = (primary.content or "") + f"\n\n--- From {item.source_type.value} ---\n" + item.content

            primary.metadata["merged_sources"] = all_sources
            merged.append(primary)

        return merged

    async def _event_note(self) -> str:
        """隔夜事件一句：代码召回候选，模型挑并写。

        2026-12-11 用户裁定「先做提示，不带映射」，所以这里只产出一句事实，
        不写传导方向、不推个股。

        取不到候选、模型不可用、解析失败、写出来的话对不上候选——一律返回
        空串，早报少印一行，不挡后面的流程，也不拿行情播报顶替。
        """
        from .processing.event_flash import fetch_event_flash, validate_note
        from .ai.prompting.event_brief import EVENT_BRIEF_SYSTEM, EVENT_BRIEF_USER
        from .ai.utils import parse_json_response

        try:
            brief = await asyncio.to_thread(fetch_event_flash)
        except Exception as exc:  # noqa: BLE001 - 可选块，失败就不印
            self.console.print(f"[yellow]Event flash skipped: {exc}[/yellow]")
            return ""

        candidates = (brief or {}).get("candidates") or []
        if not candidates:
            self.console.print("   Event flash: 无候选，跳过")
            return ""

        listing = "\n".join(
            f"[{c['i']}] {c['time']} n={c['n']} {c['text']}" for c in candidates
        )
        try:
            response = await self.ai_client.complete(
                system=EVENT_BRIEF_SYSTEM,
                user=EVENT_BRIEF_USER.format(items=listing),
            )
        except Exception as exc:  # noqa: BLE001 - 少一行不影响出报
            self.console.print(f"[yellow]Event note skipped: {exc}[/yellow]")
            return ""

        result = parse_json_response(response)
        if not isinstance(result, dict):
            self.console.print("[yellow]Event note: 解析失败，跳过[/yellow]")
            return ""

        picks = result.get("picks")
        note = validate_note(result.get("note"), picks, candidates)
        if not note:
            self.console.print(
                f"[yellow]Event note 未通过校验（picks={picks!r}），跳过[/yellow]"
            )
            return ""
        self.console.print(f"   Event note: picks={picks} → {note}")
        return note

    async def merge_topic_duplicates(
        self,
        items: List[ContentItem],
        *,
        log: bool = True,
        cross_profile: bool = False,
    ) -> List[ContentItem]:
        """Merge items covering the same topic using AI semantic deduplication.

        This is a stable stage helper for integrations such as MCP.

        Sends all item titles, tags, and summaries to AI in a single call.
        The highest-scored item of each duplicate group is kept as the primary.
        A group may keep at most one additional item when the model marks it in
        ``keep_extra`` as a genuinely different angle; all remaining duplicates
        are merged into the primary's source text and comments.

        Falls back to returning items unchanged if the AI call fails.
        """
        if len(items) <= 1:
            return items

        from .ai.prompting.deduplication import TOPIC_DEDUP_USER, topic_dedup_system
        from .ai.utils import parse_json_response

        # Build the item list for the prompt
        lines = []
        for i, item in enumerate(items):
            analysis = item.processing.analysis if item.processing else None
            tags = ", ".join(analysis.tags) if analysis and analysis.tags else "—"
            summary = analysis.summary if analysis else "—"
            event_key = getattr(analysis, "event_key", None) if analysis else None
            event_line = (
                f"\n    Event: {event_key.strip()}"
                if isinstance(event_key, str) and event_key.strip()
                else ""
            )
            lines.append(
                f"[{i}] {item.title}\n    Tags: {tags}\n    Summary: {summary}{event_line}"
            )
        items_text = "\n\n".join(lines)

        from .processing.dedup_trace import write_dedup_trace

        try:
            ai_client = self.ai_client
            response = await ai_client.complete(
                system=topic_dedup_system(cross_profile),
                user=TOPIC_DEDUP_USER.format(items=items_text),
            )
            result = parse_json_response(response)
            if result is None:
                write_dedup_trace(
                    "topic_dedup",
                    items=items,
                    kept=items,
                    raw_response=response,
                    note="parse_failed",
                    cross_profile=cross_profile,
                )
                if log:
                    self.console.print("[yellow]  dedup: could not parse AI response, skipping[/yellow]")
                return items

            duplicate_groups = result.get("duplicates", [])
            keep_extra_raw = result.get("keep_extra", [])
        except AIProviderUnavailableError:
            raise
        except Exception as e:
            write_dedup_trace(
                "topic_dedup",
                items=items,
                kept=items,
                note=f"ai_failed: {e}",
                cross_profile=cross_profile,
            )
            if log:
                self.console.print(f"[yellow]  dedup: AI call failed ({e}), skipping[/yellow]")
            return items

        if not duplicate_groups:
            write_dedup_trace(
                "topic_dedup",
                items=items,
                kept=items,
                raw_response=response,
                parsed=result,
                cross_profile=cross_profile,
            )
            return items

        def score_of(idx: int) -> float:
            analysis = items[idx].processing.analysis if items[idx].processing else None
            return analysis.score if analysis and analysis.score is not None else float("-inf")

        # Keep valid indices only; groups that share an item describe one topic
        if not isinstance(duplicate_groups, list):
            duplicate_groups = []
        if not isinstance(keep_extra_raw, list):
            keep_extra_raw = []
        # 跨板块事件去重是最后一遵，不给「留两个角度」的例外：读者看到两条
        # 就是同一件事说了两遍。
        keep_extra_set = set() if cross_profile else {
            idx
            for idx in keep_extra_raw
            if isinstance(idx, int) and not isinstance(idx, bool)
        }
        parent = list(range(len(items)))

        def find(idx: int) -> int:
            while parent[idx] != idx:
                parent[idx] = parent[parent[idx]]
                idx = parent[idx]
            return idx

        grouped: set[int] = set()
        for group in duplicate_groups:
            if not isinstance(group, list):
                continue
            members = sorted({
                idx
                for idx in group
                if isinstance(idx, int) and not isinstance(idx, bool) and 0 <= idx < len(items)
            })
            if len(members) < 2:
                continue
            if cross_profile:
                grouped.update(members)
                for idx in members[1:]:
                    parent[find(idx)] = find(members[0])
                continue
            # 跨板块不合并：只在同一 profile 内并组。
            by_profile: Dict[object, List[int]] = defaultdict(list)
            for idx in members:
                item = items[idx]
                processing = getattr(item, "processing", None)
                classification = getattr(processing, "classification", None) if processing else None
                profile_key = getattr(classification, "profile", None) if classification else None
                if not isinstance(profile_key, str) or not profile_key:
                    raw_profile = getattr(item, "profile", None)
                    if isinstance(raw_profile, (list, tuple)):
                        profile_key = tuple(str(p).strip() for p in raw_profile)
                    elif isinstance(raw_profile, str) and raw_profile.strip():
                        profile_key = raw_profile.strip()
                    else:
                        profile_key = "auto"
                by_profile[profile_key].append(idx)
            for part in by_profile.values():
                if len(part) < 2:
                    continue
                grouped.update(part)
                for idx in part[1:]:
                    parent[find(idx)] = find(part[0])
        clusters: Dict[int, List[int]] = defaultdict(list)
        for idx in sorted(grouped):
            clusters[find(idx)].append(idx)

        # Build a set of indices to drop (all non-primary duplicates)
        drop_indices: set[int] = set()
        for members in clusters.values():
            # Highest analysis score wins; ties keep the earlier (higher-ranked) item
            primary_idx = min(members, key=lambda idx: (-score_of(idx), idx))
            primary = items[primary_idx]
            extra_candidates = [
                idx
                for idx in members
                if idx != primary_idx and idx in keep_extra_set
            ]
            extra_idx = (
                min(extra_candidates, key=lambda idx: (-score_of(idx), idx))
                if extra_candidates
                else None
            )
            if extra_idx is not None and log:
                self.console.print(
                    f"   [dim]dedup: keep extra [{extra_idx}] "
                    f"{items[extra_idx].title} (different angle)[/dim]"
                )
            for dup_idx in members:
                if dup_idx == primary_idx or dup_idx == extra_idx:
                    continue
                dup = items[dup_idx]
                # Merge the duplicate's source text before the primary's community
                # comments so later stages still read it as source content
                primary_parts = split_content(primary.content)
                dup_parts = split_content(dup.content)
                header = f"--- From {dup.source_type.value} ---"
                main = primary_parts.main
                if dup_parts.main and dup_parts.main not in main:
                    main = f"{main}\n\n{header}\n{dup_parts.main}" if main else f"{header}\n{dup_parts.main}"
                comments = primary_parts.comments
                if dup_parts.comments and dup_parts.comments not in comments:
                    labeled = f"{header}\n{dup_parts.comments}"
                    comments = f"{comments}\n\n{labeled}" if comments else labeled
                merged = main
                if comments:
                    merged = f"{main}\n\n{COMMENTS_MARKER}\n{comments}"
                primary.content = merged or primary.content
                if log:
                    self.console.print(
                        f"   [dim]dedup: keep [{primary_idx}] {primary.title}[/dim]\n"
                        f"   [dim]       drop [{dup_idx}] {dup.title}[/dim]"
                    )
                drop_indices.add(dup_idx)

        kept_items = [item for i, item in enumerate(items) if i not in drop_indices]
        write_dedup_trace(
            "topic_dedup",
            items=items,
            kept=kept_items,
            dropped=[item for i, item in enumerate(items) if i in drop_indices],
            raw_response=response,
            parsed=result,
            cross_profile=cross_profile,
        )
        return kept_items

    async def filter_items(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        apply_balance: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Threshold, deduplicate across every profile, then balance.

        The threshold pass itself is ``_filter_items_base``; running the AI
        dedup once over the whole pool instead of once per profile is what
        keeps one event from appearing in several sections at once.
        """
        return await filter_items_with_cross_group_dedup(
            self,
            items,
            self._filter_items_base,
            threshold=threshold,
            topic_dedup=topic_dedup,
            apply_balance=apply_balance,
            log=log,
        )

    async def _filter_items_base(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        apply_balance: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Score thresholding and per-profile topic dedup."""
        threshold_items = []
        for item in items:
            if self.passes_profile_filter(item, threshold):
                threshold_items.append(item)
        threshold_items.sort(
            key=lambda item: (
                item.processing.analysis.score
                if item.processing and item.processing.analysis and item.processing.analysis.score is not None
                else -1
            ),
            reverse=True,
        )

        if log:
            self.console.print(
                f"{self.icons['filter']} Selected {len(threshold_items)} items "
                "with profile filters\n"
            )

        deduped_items = threshold_items
        if topic_dedup and deduped_items:
            profile_groups: Dict[str, List[ContentItem]] = defaultdict(list)
            for item in deduped_items:
                profile_id = (
                    item.processing.classification.profile
                    if item.processing
                    else self.profiles.default_profile
                )
                profile_groups[profile_id].append(item)
            deduped_items = []
            for profile_id, profile_items in profile_groups.items():
                settings = self.config.processing.profile_settings.get(profile_id)
                if settings is None or settings.topic_dedup:
                    deduped_items.extend(
                        await self.merge_topic_duplicates(profile_items, log=log)
                    )
                else:
                    deduped_items.extend(profile_items)
            deduped_items.sort(
                key=lambda item: (
                    item.processing.analysis.score
                    if item.processing
                    and item.processing.analysis
                    and item.processing.analysis.score is not None
                    else -1
                ),
                reverse=True,
            )
        topic_dedup_removed = len(threshold_items) - len(deduped_items)

        if log and topic_dedup_removed:
            self.console.print(
                f"{self.icons['cleanup']} Removed {topic_dedup_removed} topic duplicates "
                f"→ {len(deduped_items)} unique items\n"
            )

        balanced_digest = (
            self.apply_balanced_digest(deduped_items, log=log)
            if apply_balance
            else BalancedDigestResult(items=deduped_items)
        )
        return FilteringPipelineResult(
            items=balanced_digest.items,
            threshold_count=len(threshold_items),
            topic_dedup_count=len(deduped_items),
            topic_dedup_removed=topic_dedup_removed,
            balanced_digest=balanced_digest,
        )

    def _require_digest_items(self, items: List[ContentItem]) -> None:
        """入报 0 条时停止出空报并让 CI 标红，避免静默推送空页面。"""
        if not items:
            self.console.print(
                "[bold red]入报 0 条：停止生成空报，本次运行标记失败[/bold red]"
            )
            raise RuntimeError("早报筛选结果为 0 条，停止生成空报")

    async def select_digest_items(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Select final digest items using the same stages for every entry point."""
        initial = await self.filter_items(
            items,
            threshold=threshold,
            topic_dedup=topic_dedup,
            apply_balance=False,
            log=log,
        )
        candidates = initial.items
        await self._expand_twitter_discussion(candidates)

        # Targeted re-analysis can lower a score, so reapply profile filters.
        eligible = [
            item
            for item in candidates
            if self.passes_profile_filter(item, threshold)
        ]
        eligible.sort(
            key=lambda item: (
                item.processing.analysis.score
                if item.processing
                and item.processing.analysis
                and item.processing.analysis.score is not None
                else -1
            ),
            reverse=True,
        )
        balanced = self.apply_balanced_digest(eligible, log=log)
        return FilteringPipelineResult(
            items=balanced.items,
            threshold_count=initial.threshold_count,
            topic_dedup_count=initial.topic_dedup_count,
            topic_dedup_removed=initial.topic_dedup_removed,
            balanced_digest=balanced,
            eligible_count=len(eligible),
        )

    def passes_profile_filter(
        self,
        item: ContentItem,
        threshold: Optional[float] = None,
    ) -> bool:
        if not item.processing or not item.processing.analysis:
            return False
        profile_id = item.processing.classification.profile
        settings = self.config.processing.profile_settings.get(profile_id)
        effective_threshold = threshold
        if effective_threshold is None and settings is not None:
            effective_threshold = settings.threshold
        if effective_threshold is None:
            return True
        analysis = item.processing.analysis
        score = analysis.score
        if score is None:
            return False
        # tradability = 0：模型自己判「这条新闻落不到 A 股任何标的」。分数封顶
        # 4.0，低于所有板块阈值，等于拦在门外。规则写在提示词里，模型不遵守时
        # 此前没有任何代码侧校验，12-11 评估报告的三条反例就是这样进正文的。
        # 只对白名单板块生效：tech-blog 这类不落 A 股的板块不参与。
        if self.config.processing.tradability_gate and tradability_applies(profile_id):
            score = capped_score(score, getattr(analysis, "tradability", None))
        # 落标扣分只参与排序。判定用还原后的分，否则「不剔除、只扣 0.3」
        # 会在阈值这一步变成剔除，中国股市板块因此常年填不满配额。
        penalty = getattr(analysis, "landing_penalty", 0.0) or 0.0
        return score + penalty >= effective_threshold

    def apply_balanced_digest(
        self,
        items: List[ContentItem],
        *,
        log: bool = True,
    ) -> BalancedDigestResult:
        """Apply group quotas, then reserve priority slots and fill leftovers.

        ``_apply_balanced_digest_base`` is the plain quota pass; the rules that
        run on top of it live in ``processing.digest_rules``.
        """
        return apply_digest_with_rules(
            self, items, self._apply_balanced_digest_base, log=log
        )

    def _apply_balanced_digest_base(
        self,
        items: List[ContentItem],
        *,
        log: bool = True,
    ) -> BalancedDigestResult:
        """Apply configured category quotas and the final item cap.

        Categories are read from ``item.metadata["category"]``, or from the
        resolved ``item.processing.classification.profile`` when
        ``digest.group_by`` is ``"profile"``. If a category appears in more than
        one configured group, the first group in config order wins.
        """
        digest = self.config.digest
        groups = digest.category_groups
        max_items = digest.max_items

        if not groups and max_items is None and digest.default_group_limit is None:
            return BalancedDigestResult(items=items)

        sorted_items = sorted(
            items,
            key=lambda item: (
                item.processing.analysis.score
                if item.processing and item.processing.analysis and item.processing.analysis.score is not None
                else -1
            ),
            reverse=True,
        )

        category_to_group: Dict[str, str] = {}
        duplicate_categories: List[str] = []
        for group_key, group in groups.items():
            for category in group.categories:
                if category in category_to_group:
                    if category_to_group[category] != group_key:
                        duplicate_categories.append(category)
                    continue
                category_to_group[category] = group_key

        if log:
            for category in sorted(set(duplicate_categories)):
                first_group = category_to_group[category]
                self.console.print(
                    f"[yellow]Warning: category '{category}' is configured in multiple "
                    f"groups; using '{first_group}'.[/yellow]"
                )

        selected: List[tuple[ContentItem, str]] = []
        group_counts: Dict[str, int] = defaultdict(int)
        default_group = digest.default_group

        for item in sorted_items:
            if digest.group_by == "profile":
                category = (
                    item.processing.classification.profile if item.processing else None
                )
            else:
                category = item.metadata.get("category")
            group_key = (
                category_to_group.get(category, default_group)
                if isinstance(category, str)
                else default_group
            )

            if group_key in groups:
                limit = groups[group_key].limit
            else:
                limit = digest.default_group_limit

            if limit is not None and group_counts[group_key] >= limit:
                continue

            selected.append((item, group_key))
            group_counts[group_key] += 1

        if max_items is not None:
            selected = selected[:max_items]

        final_counts: Dict[str, int] = defaultdict(int)
        for _, group_key in selected:
            final_counts[group_key] += 1

        group_limits: Dict[str, Optional[int]] = {
            group_key: group.limit for group_key, group in groups.items()
        }
        group_limits.setdefault(default_group, digest.default_group_limit)

        if log:
            self.console.print(
                f"{self.icons['balance']} Balanced digest selected "
                f"{len(selected)}/{len(items)} items"
            )
            for group_key, group in groups.items():
                label = group.name or group_key
                self.console.print(
                    f"      {self.icons['detail']} {label}: "
                    f"{final_counts.get(group_key, 0)}/{group.limit}"
                )
            if (
                final_counts.get(default_group, 0)
                or digest.default_group_limit is not None
            ):
                limit_label = (
                    str(digest.default_group_limit)
                    if digest.default_group_limit is not None
                    else "unlimited"
                )
                self.console.print(
                    f"      {self.icons['detail']} {default_group}: "
                    f"{final_counts.get(default_group, 0)}/{limit_label}"
                )
            self.console.print("")

        return BalancedDigestResult(
            items=[item for item, _ in selected],
            enabled=True,
            group_counts=dict(final_counts),
            group_limits=group_limits,
            duplicate_categories=sorted(set(duplicate_categories)),
        )

    async def _expand_twitter_discussion(self, items: List[ContentItem]) -> None:
        """Second-stage: fetch reply text for important Twitter items and re-analyze.

        Only runs when sources.twitter.fetch_reply_text is True.
        Bounded by max_tweets_to_expand to control cost.
        """
        tw_cfg = self.config.sources.twitter
        if not tw_cfg or not tw_cfg.enabled or not tw_cfg.fetch_reply_text:
            return

        from .models import SourceType

        twitter_items = [
            item for item in items
            if item.source_type == SourceType.TWITTER
        ][:tw_cfg.max_tweets_to_expand]

        if not twitter_items:
            return

        self.console.print(
            f"{self.icons['discussion']} Fetching reply text for "
            f"{len(twitter_items)} Twitter items..."
        )

        async with httpx.AsyncClient(timeout=30.0) as client:
            if tw_cfg.mode == "playwright":
                self.console.print(
                    "   [yellow]Reply expansion not yet supported in Playwright mode.[/yellow]"
                )
                return
            scraper = TwitterScraper(tw_cfg, client)
            expanded = []
            for item in twitter_items:
                try:
                    reply_lines = await scraper.fetch_replies_for_item(item)
                    if TwitterScraper.append_discussion_content(item, reply_lines):
                        expanded.append(item)
                        self.console.print(
                            f"   {self.icons['discussion']} {len(reply_lines)} replies "
                            f"added to: {item.title[:60]}"
                        )
                except Exception as exc:
                    self.console.print(
                        f"   [yellow]{self.icons['warning']} Reply fetch failed for "
                        f"{item.id}: {exc}[/yellow]"
                    )

        if not expanded:
            return

        self.console.print(
            f"   Re-analyzing {len(expanded)} Twitter items with reply context...\n"
        )
        ai_client = self.ai_client
        analyzer = ContentAnalyzer(
            ai_client, self.profiles, console=self.console,
            concurrency=self.config.ai.analysis_concurrency,
            throttle_sec=self.config.ai.throttle_sec,
        )
        await analyzer.analyze_batch(expanded)

    async def enrich_items(self, items: List[ContentItem]) -> EnrichmentBatchResult:
        """Enrich items with background knowledge (2nd AI pass).

        For each item that passed the score threshold, call AI to generate
        background knowledge based on the item's actual content.

        Args:
            items: Important items to enrich (modified in-place)
        """
        if not items:
            return EnrichmentBatchResult()

        self.console.print(
            f"{self.icons['enrich']} Enriching with background knowledge..."
        )
        ai_client = self.ai_client
        enricher = ContentEnricher(
            ai_client,
            self.profiles,
            self.config.ai.languages,
            console=self.console,
            tools=ToolRegistry(self.storage.summaries_dir),
            concurrency=self.config.ai.enrichment_concurrency,
        )
        result = await enricher.enrich_batch(items)
        self.console.print(
            f"   Enriched {result.succeeded_count}/{len(items)} items"
        )
        if result.failed_count:
            self.console.print(
                f"   [yellow]Skipped {result.failed_count} items after enrichment "
                f"failed: {', '.join(result.failed_ids)}[/yellow]"
            )
        self.console.print("")
        self._record_gate_shadow(items)
        return result

    def _record_gate_shadow(self, items: List[ContentItem]) -> None:
        """把当日候选票交给主营闸门影子模式记档：只记不拦，推荐结果不变。

        调用点在 ``enrich_items`` 里 ``enrich_batch`` 返回之后：那时
        ``_attach_members`` → ``_rank_members`` 已定稿，``_suppress_negative_members``
        也剔过负面题材的成员票，拿到的才是真正上版的名单。

        名单在 ``metadata['ashare_themes'][*]['members']`` 里，形如
        「旋极信息（300324）」；``record()`` 只认纯代码，这里按括号取六位。
        同一套四档同时写进每个题材的 ``carry_tier``（``gate_shadow.annotate``），
        供正文资金承载后缀使用；2026-12-28 起 carry_mark 只作参考、不再驱动标签。
        """
        codes: List[str] = []
        themes: List[dict] = []
        # 2026-12-30：正文实际渲染的 (code, theme) 对一并交给 record 入档。
        # 只按 codes 反查题材池成员会漏掉题材池外补充票（12-30 漏 2 对），
        # 导致资金承载覆盖率分母少算。
        pairs: List[tuple] = []
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                themes.append(theme)
                theme_name = str(theme.get("name") or "").strip()
                for name in theme.get("members") or []:
                    match = re.search(r"[（(](\d{6})[）)]", str(name))
                    if not match:
                        continue
                    code = match.group(1)
                    if code not in codes:
                        codes.append(code)
                    if theme_name:
                        pairs.append((code, theme_name))
        if not codes:
            self.console.print("   Gate shadow: 0 codes, skipped")
            return
        date = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
        try:
            from .ai import gate_shadow

            ctx = gate_shadow.build()
            # 2026-12-28 起正文「（主营无对应，属资金承载）」只认 gate_shadow 四档
            # carrier：在这里按同一套口径给每个题材写 carry_tier（只标注，不改名单）。
            gate_shadow.annotate(themes, ctx)
            written = gate_shadow.record(codes, date, ctx=ctx, pairs=pairs)
        except Exception as exc:  # noqa: BLE001 - 记档失败不该挡整份早报
            self.console.print(f"   [yellow]Gate shadow skipped: {exc}[/yellow]")
            return
        self.console.print(f"   Gate shadow: {len(codes)} codes, {written} rows")

    async def analyze_items(self, items: List[ContentItem]) -> List[ContentItem]:
        """Analyze content items with AI.

        Args:
            items: Items to analyze

        Returns:
            List[ContentItem]: Analyzed items
        """
        self.console.print(f"{self.icons['ai']} Analyzing content with AI...")

        # 2027-01-02 建议一：前日晚报市场确认热点上下文（data/morning_context/<date>.json）
        focus_context = None
        try:
            from .processing import morning_context

            if morning_context.mode() != "off":
                today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
                focus_context = morning_context.ensure(today)
                if focus_context:
                    kept, dropped = morning_context.filter_cited(items, focus_context)
                    if morning_context.mode() == "on":
                        if dropped:
                            items = kept
                            self.console.print(
                                f"   Morning context: 剔除晚报已引新闻 {len(dropped)} 条"
                            )
                    elif dropped:
                        self.console.print(
                            f"   Morning context shadow: 拟剔除晚报已引新闻 {len(dropped)} 条（不改筛选）"
                        )
        except Exception as exc:  # noqa: BLE001 - 上下文缺失不该挡早报
            self.console.print(f"   [yellow]Morning context skipped: {exc}[/yellow]")

        ai_client = self.ai_client
        analyzer = ContentAnalyzer(
            ai_client, self.profiles, console=self.console,
            concurrency=self.config.ai.analysis_concurrency,
            throttle_sec=self.config.ai.throttle_sec,
            focus_context=focus_context,
        )

        return await analyzer.analyze_batch(items)