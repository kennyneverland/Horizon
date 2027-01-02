"""Content analysis using AI."""

import asyncio
import logging
from typing import List, Optional
from pydantic import ValidationError
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, MofNCompleteColumn
from tenacity import retry, retry_if_exception_type, retry_if_not_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

from .client import AIClient
from .classifier import ContentClassifier
from .prompting.analysis import analysis_system_prompt, analysis_user_prompt
from .utils import gather_ai_tasks, parse_json_response
from .errors import AIProviderUnavailableError
from ..models import ContentAnalysis, ContentItem
from ..processing.china_focus import boost_analysis
from ..processing.citation_check import adjust_analysis
from ..processing import morning_context
from ..processing.content import select_content, split_content
from ..processing.profiles import ProfileRegistry


class ContentAnalyzer:
    """Analyzes content items using AI to determine importance."""

    def __init__(
        self,
        ai_client: AIClient,
        profiles: ProfileRegistry,
        console: Optional[Console] = None,
        *,
        concurrency: int = 1,
        throttle_sec: float = 0.0,
        ashare_themes: bool = True,
        focus_context: Optional[dict] = None,
    ):
        self.client = ai_client
        self.profiles = profiles
        self.classifier = ContentClassifier(ai_client, profiles)
        self.console = console or Console(stderr=True)
        self.concurrency = max(concurrency, 1)
        self.throttle_sec = max(throttle_sec, 0.0)
        # ``ashare_themes`` is still accepted from callers, but the analysis
        # pass no longer touches the theme index. Only enriched items reach the
        # digest, and the enrichment pass re-runs the lookup on the fuller text
        # (background + impact blocks), so matching here spent the shared
        # lianban request budget on candidates that were about to be dropped.
        self.ashare_themes = bool(ashare_themes)
        # 2027-01-02 建议一：前日晚报市场确认热点清单（data/morning_context/<date>.json）；
        # 只在开关不是 off 时注入分析 user prompt，不改 system 硬规则。
        self.focus_context = focus_context if isinstance(focus_context, dict) else None

    @staticmethod
    def _parse_json_response(response: str) -> Optional[dict]:
        """Try multiple strategies to extract a JSON object from an AI response.

        Returns the parsed dict, or None if all strategies fail.
        """
        return parse_json_response(response)

    async def analyze_batch(self, items: List[ContentItem]) -> List[ContentItem]:
        semaphore = asyncio.Semaphore(self.concurrency)

        async def _process(item: ContentItem, index: int, progress_task) -> ContentItem:
            async with semaphore:
                try:
                    await self._analyze_item(item)
                except AIProviderUnavailableError:
                    raise
                except Exception as e:
                    logger.error("Error analyzing item %s: %s", item.id, e)
                    if item.processing:
                        item.processing.analysis = ContentAnalysis(
                            score=None,
                            reason="Analysis failed",
                            summary=item.title,
                        )
                if self.throttle_sec > 0 and index < len(items) - 1:
                    await asyncio.sleep(self.throttle_sec)
            progress.advance(progress_task)
            return item

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            transient=True,
            console=self.console,
        ) as progress:
            task = progress.add_task("Analyzing", total=len(items))
            coros = [
                _process(item, i, task) for i, item in enumerate(items)
            ]
            analyzed_items = await gather_ai_tasks(coros)

        return analyzed_items

    @retry(
        retry=retry_if_exception_type(Exception) & retry_if_not_exception_type(AIProviderUnavailableError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=2, max=10)
    )
    async def _analyze_item(self, item: ContentItem) -> None:
        """Analyze a single content item.

        Args:
            item: Content item to analyze (modified in-place)
        """
        profile = await self.classifier.resolve(item)
        if item.processing:
            item.processing.artifacts.clear()

        content_parts = split_content(item.content)
        selected_content = select_content(
            content_parts.main,
            profile.definition.content.analysis_max_chars,
            profile.definition.content.sampling,
        )
        content_section = f"Content: {selected_content}" if selected_content else ""

        # Prepare discussion section (comments, engagement)
        discussion_parts = []
        if content_parts.comments:
            discussion_parts.append(
                f"Community Comments:\n{content_parts.comments[:1500]}"
            )

        meta = item.metadata
        engagement_items = []
        if meta.get("score"):
            engagement_items.append(f"score: {meta['score']}")
        if meta.get("descendants"):
            engagement_items.append(f"{meta['descendants']} comments")
        if meta.get("favorite_count"):
            engagement_items.append(f"{meta['favorite_count']} likes")
        if meta.get("retweet_count"):
            engagement_items.append(f"{meta['retweet_count']} retweets")
        if meta.get("reply_count"):
            engagement_items.append(f"{meta['reply_count']} replies")
        if meta.get("views"):
            engagement_items.append(f"{meta['views']} views")
        if meta.get("bookmarks"):
            engagement_items.append(f"{meta['bookmarks']} bookmarks")
        if meta.get("upvote_ratio"):
            engagement_items.append(f"upvote ratio: {meta['upvote_ratio']:.0%}")
        if engagement_items:
            discussion_parts.append(f"Engagement: {', '.join(engagement_items)}")
        if meta.get("discussion_url"):
            discussion_parts.append(f"Discussion: {meta['discussion_url']}")
        if meta.get("community_note"):
            discussion_parts.append(f"Community Note: {meta['community_note']}")

        discussion_section = "\n".join(discussion_parts) if discussion_parts else ""

        # 2027-01-02 建议一：前日晚报热点上下文（只作上下文，不改硬规则）
        focus_section = ""
        # 2027-01-02 复核：仅 on 注入；shadow 不注入 prompt（严格只留痕不改筛选）
        if self.focus_context:
            focus_section = morning_context.focus_prompt(self.focus_context)

        # Generate user prompt
        user_prompt = analysis_user_prompt(item, content_section, discussion_section, focus_section)

        # Get AI completion
        response = await self.client.complete(
            system=analysis_system_prompt(profile, hot_context=bool(focus_section)),
            user=user_prompt,
        )

        result, failure = self._validate_analysis_response(response)
        if result is None:
            repair_response = await self.client.complete(
                system=analysis_system_prompt(profile, hot_context=bool(focus_section)),
                user=(
                    user_prompt
                    + "\n\nYour previous response did not satisfy the output contract "
                    f"({failure}). Analyze the item again and return only the required JSON object."
                ),
                temperature=0,
            )
            result, failure = self._validate_analysis_response(repair_response)

        if result is None:
            logger.warning(
                "Could not parse analysis response for %s after one repair attempt (%s), using defaults",
                item.id,
                failure,
            )
            if item.processing:
                item.processing.analysis = ContentAnalysis(
                    score=None,
                    reason="Analysis response parse failed",
                    summary=item.title,
                )
            return

        if item.processing:
            adjusted = await adjust_analysis(item, result)
            analysis = boost_analysis(item, adjusted)
            # 2027-01-02 审计修复：hot_boost 不再只靠提示词，代码落分；
            # shadow 只记录命中与拟加分，不改分。
            # 2027-01-02 复核：热点名须在当日 confirmed 白名单内，写错/幻觉的命中清空。
            if morning_context.mode() == "on":
                confirmed = set()
                if isinstance(self.focus_context, dict):
                    confirmed = {
                        str(x).strip()
                        for x in (self.focus_context.get("confirmed") or [])
                        if str(x).strip()
                    }
                analysis = morning_context.apply_hot_boost(analysis, allowed=confirmed)
            item.processing.analysis = analysis

    @classmethod
    def _validate_analysis_response(
        cls,
        response: str,
    ) -> tuple[Optional[ContentAnalysis], str]:
        parsed = cls._parse_json_response(response)
        if not isinstance(parsed, dict):
            return None, "response was not a JSON object"
        try:
            result = ContentAnalysis.model_validate(parsed)
        except ValidationError as exc:
            first_error = exc.errors(include_url=False)[0]
            location = ".".join(str(part) for part in first_error["loc"])
            return None, f"invalid field {location or '<root>'}: {first_error['type']}"
        if result.score is None:
            return None, "score is required by the analysis contract"
        return result, ""
