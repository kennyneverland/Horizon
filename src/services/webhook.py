"""Webhook notification service for Horizon."""

import asyncio
import json
import logging
from functools import lru_cache
from pathlib import Path
import os
import re
from rich.console import Console
from dataclasses import asdict, dataclass
from enum import Enum
from urllib.parse import urlsplit, urlunsplit
from datetime import datetime, timezone
from typing import Any, List, Optional, Union, cast
import httpx

from ..ai.markdown_utils import clean_app_summary_markdown
from ..console_icons import get_icons
from ..models import ContentItem, WebhookConfig
from ..ai.summarizer import DailySummarizer
from ..url_security import UnsafeURLError, safe_request, validate_http_url

logger = logging.getLogger(__name__)


class WebhookDeliveryStatus(str, Enum):
    DISABLED = "disabled"
    SKIPPED = "skipped"
    SUCCESS = "success"
    HTTP_FAILURE = "http_failure"
    PLATFORM_FAILURE = "platform_failure"
    NETWORK_FAILURE = "network_failure"
    INTERNAL_FAILURE = "internal_failure"


@dataclass(frozen=True)
class WebhookDeliveryResult:
    status: WebhookDeliveryStatus
    status_code: int | None = None
    detail: str | None = None
    error_type: str | None = None

    @property
    def sent(self) -> bool:
        return self.status == WebhookDeliveryStatus.SUCCESS

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["status"] = self.status.value
        result["sent"] = self.sent
        return result


# Pattern: #{key} or #{key?param1=val1&param2=val2}
_PLACEHOLDER_RE = re.compile(r"#\{(\w+)(\?\w+=[^}]+)?\}")
_SENSITIVE_HEADER_RE = re.compile(
    r"(authorization|token|secret|signature|key|password)", re.IGNORECASE
)
# The digest emits its reference list as a collapsed <details> block. That works
# on the published page but not in a chat message: the webhook renderer takes
# Markdown only and ignores HTML, so the block arrived as a flat wall of links
# that cost about 29% of the body and pushed the tail of the digest out of the
# message. Only the labelled reference block is dropped; the page keeps it.
_REFERENCE_DETAILS_RE = re.compile(
    r"<details>\s*<summary>\s*(?:参考链接|References)\s*</summary>.*?</details>",
    re.IGNORECASE | re.DOTALL,
)


# Server酱瞬时故障：HTTP 400 且返回体 code=30001（database error）。
# 2026-12-29 用户决定：再次出现同类 30001 判为可重试，重试 1 次间隔 5s；
# 仍失败只告警不阻断，长图推送兜底（早晚报共用推送通道）。
_SERVERCHAN_TRANSIENT_CODE = "30001"
_SERVERCHAN_TRANSIENT_RETRY_DELAY = 5.0

_WEEKDAYS_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _weekday_cn(date: str) -> str:
    """``2026-11-23`` → ``周一``；解析不了返回空串，标题退化成不带星期。"""
    try:
        day = datetime.strptime(str(date)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return ""
    return _WEEKDAYS_CN[day.weekday()]


def _month_day_cn(date: str) -> str:
    """``2026-11-23`` → ``11月23日``；解析不了就原样返回。"""
    try:
        day = datetime.strptime(str(date)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return str(date)
    return f"{day.month}月{day.day}日"


def _truncate(value: str, limit: int, split: str) -> str:
    """Truncate a string to at most *limit* characters by splitting on *split*.

    Segments are accumulated in order until adding the next one would
    exceed *limit* characters.  Remaining segments are dropped.

    Args:
        value: The full text to truncate
        limit: Maximum number of characters allowed
        split: Delimiter to split value into segments

    Returns:
        Truncated text
    """
    segments = value.split(split)
    kept: list[str] = []
    current_chars = 0

    for seg in segments:
        # +len(split) for the delimiter that will be re-joined
        seg_chars = len(seg) + (len(split) if kept else 0)
        if kept and current_chars + seg_chars > limit:
            break
        kept.append(seg)
        current_chars += seg_chars

    return split.join(kept)


def _render(
    template: Union[str, dict, list], variables: dict
) -> Union[str, dict, list]:
    """Replace #{key} and #{key?params} placeholders in a template.

    Supports strings, dicts, and lists.  For dicts/lists, walks all
    string values recursively and replaces placeholders.

    Parameterized syntax: #{key?limit=N&split=DELIM}
      - limit: maximum number of output characters
      - split: delimiter to split the value into segments before
               accumulating up to *limit* characters

    Args:
        template: Template with #{key} placeholders — str, dict, or list
        variables: Dict mapping placeholder keys to replacement values

    Returns:
        Same type as template, with placeholders replaced
    """
    if isinstance(template, dict):
        return {k: _render(v, variables) for k, v in template.items()}
    if isinstance(template, list):
        return [_render(item, variables) for item in template]
    if isinstance(template, str):

        def _replace(match: re.Match) -> str:
            key = match.group(1)
            params_str = match.group(2)  # e.g. "?limit=500&split=---"

            value = variables.get(key)
            if value is None:
                return match.group(0)  # leave placeholder unchanged

            if not params_str:
                return str(value)

            # Parse params: ?limit=500&split=---
            raw_params = params_str.lstrip("?")
            params: dict[str, str] = {}
            for pair in raw_params.split("&"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    params[k] = v

            limit = int(params.get("limit", "0")) if "limit" in params else 0
            split_delim = params.get("split", "---")

            if limit and split_delim:
                return _truncate(str(value), limit, split_delim)

            return str(value)

        return _PLACEHOLDER_RE.sub(_replace, template)
    # int, float, bool, None — return as-is
    return template


def _format_markdown_for_webhook(value: str) -> str:
    """Flatten HTML constructs that chat/webhook Markdown often cannot render."""
    return clean_app_summary_markdown(_REFERENCE_DETAILS_RE.sub("", value))


def _prepare_variables_for_body(
    raw_body: Union[str, dict, list, None], variables: dict
) -> dict:
    """Apply webhook-safe variable formatting before body rendering."""
    if raw_body is None or "summary" not in variables:
        return variables

    prepared = dict(variables)
    prepared["summary"] = _format_markdown_for_webhook(str(variables["summary"]))
    return prepared


def _isjson(s: str) -> bool:
    """Return True if the string starts with a JSON open brace."""
    s = s.strip()
    return s.startswith("{") or s.startswith("[")


def _is_feishu_platform(platform: str) -> bool:
    """Return whether platform should use Feishu/Lark card rendering."""
    return platform.lower() in {"feishu", "lark"}


def _text(value: str) -> dict[str, str]:
    """Build a Feishu plain text object."""
    return {"tag": "plain_text", "content": value}


def _markdown(content: str) -> dict[str, str]:
    """Build a Feishu Markdown component."""
    return {"tag": "markdown", "content": content}


def _collapsible_panel(title: str, content: str) -> dict[str, Any]:
    """Build a Feishu Card JSON 2.0 collapsible panel."""
    return {
        "tag": "collapsible_panel",
        "expanded": False,
        "header": {
            "title": _text(title),
            "icon": {
                "tag": "standard_icon",
                "token": "down-small-ccm_outlined",
                "size": "16px 16px",
            },
            "icon_position": "right",
            "icon_expanded_angle": -180,
        },
        "border": {"color": "grey", "corner_radius": "5px"},
        "elements": [_markdown(content)],
    }


def _extract_headers(headers_str: Optional[str]) -> dict:
    """Parse custom headers from a multi-line "Key: Value" string.

    Args:
        headers_str: Multi-line string, each line "Key: Value"

    Returns:
        dict: Parsed headers as key-value pairs
    """
    if not headers_str:
        return {}

    headers = {}
    for line in headers_str.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(":", 1)
        if len(parts) != 2:
            logger.warning("Invalid webhook header line: %s", line)
            continue
        k, v = parts[0].strip(), parts[1].strip()
        headers[k] = v

    return headers


def _is_serverchan_transient(result: WebhookDeliveryResult) -> bool:
    """HTTP 400 且返回体 code=30001（Server酱 database error）：可重试一次。"""
    if result.status != WebhookDeliveryStatus.HTTP_FAILURE or result.status_code != 400:
        return False
    try:
        data = json.loads(result.detail or "")
    except (TypeError, ValueError):
        return False
    return isinstance(data, dict) and str(data.get("code")) == _SERVERCHAN_TRANSIENT_CODE


def redact_url(url: str) -> str:
    """Return a log-safe URL without query strings or fragments."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if not parts.scheme or not parts.netloc:
        return "<redacted-url>"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    """Mask sensitive header values for logs and dry-run output."""
    return {
        key: "<redacted>" if _SENSITIVE_HEADER_RE.search(key) else value
        for key, value in headers.items()
    }


# Optional overlay: one greeting line per endpoint, positional against the
# URLs in ``url_env``. Read from a file rather than the typed config because it
# is a single recipient's greeting, not a delivery setting.
BANNER_OVERLAY_PATH = Path("data/webhook_banners.json")


@lru_cache(maxsize=4)
def _load_banners(path: str) -> tuple[str, ...]:
    """Read the per-endpoint banner list, or () when the overlay is absent."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return ()
    rows = doc.get("banners") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return ()
    return tuple(str(row or "").strip() for row in rows)


class WebhookNotifier:
    """Sends webhook notifications after pipeline completion or failure."""

    def __init__(self, config: WebhookConfig, console=None, icons=None):
        self.config = config
        self.console = console if console is not None else Console(stderr=True)
        self.icons = icons if icons is not None else get_icons()
        self.url = None
        # Every URL found in ``url_env``; the first one is the primary endpoint.
        self.urls: List[str] = []
        self._fanout = False
        self._validate_config()  # sets self.url or raises ValueError

    def _validate_url(self, url: str) -> str:
        """Validate webhook URL has a valid scheme (http/https) and hostname.
        Raises:
            ValueError: If the URL is empty, has wrong scheme, no hostname,
                        or is structurally invalid
        """
        url = url.strip()
        # Remove shell escape artifacts: \? \= \& \% before query chars
        url = re.sub(r"\\([?=&%])", r"\1", url)
        if not url:
            raise ValueError(
                f"Webhook URL is empty (env var '{self.config.url_env}' is set but empty)"
            )
        try:
            validate_http_url(url)
            httpx.URL(url)
        except (httpx.InvalidURL, UnsafeURLError) as e:
            raise ValueError(
                f"Webhook URL is structurally invalid: '{url}' — {e} "
                f"(env var '{self.config.url_env}')"
            ) from e
        return url

    def _validate_config(self) -> None:
        """Validate webhook URL configuration and print warnings for skip scenarios.

        Raises ValueError when URL is present but invalid.
        Sets self.url to the validated URL, or leaves it None for skip scenarios.
        """
        if not self.config.url_env:
            # url_env not configured at all
            logger.warning("Webhook enabled but url_env is not configured, skipping notification.")
            self.console.print(
                "[yellow]Webhook enabled but 'url_env' is not set in config. "
                "No notification URL available, skipping.[/yellow]"
            )
            return

        raw_url = os.getenv(self.config.url_env)
        if raw_url is None:
            # env var name configured, but the env var itself doesn't exist
            logger.warning(
                "Webhook enabled but env var '%s' is not set, skipping notification.",
                self.config.url_env,
            )
            self.console.print(
                f"[yellow]Webhook enabled but env var '{self.config.url_env}' is not set "
                f"in your environment. Skipping notification.[/yellow]"
            )
            return

        # env var exists — validate every URL it holds. Several endpoints may be
        # listed so one digest can reach more than one subscriber; the first is
        # the primary and its delivery result is the one reported.
        raw_urls = [part.strip() for part in re.split(r"[,\n]+", raw_url) if part.strip()]
        if not raw_urls:
            raise ValueError(
                f"Webhook URL is empty (env var '{self.config.url_env}' is set but empty)"
            )
        self.urls = [self._validate_url(part) for part in raw_urls]
        self.url = self.urls[0]

    def _banner_for(self, url: Optional[str]) -> str:
        """Return the per-endpoint banner, already spaced to sit above the body.

        The banner is a greeting for one recipient, not a delivery setting, so
        it lives in ``data/webhook_banners.json`` rather than in the typed
        config. Its entries are positional against the URLs in ``url_env``:
        entry 0 belongs to the first URL, an empty entry means no banner. That
        is what lets a second recipient see a line the primary one does not.
        """
        banners = _load_banners(str(BANNER_OVERLAY_PATH))
        if not url or not banners:
            return ""
        try:
            index = self.urls.index(url)
        except ValueError:
            return ""
        if index >= len(banners):
            return ""
        text = banners[index]
        return f"{text}\n\n" if text else ""

    def _render_request_components(
        self, variables: dict
    ) -> tuple[str, str | None, dict[str, str]]:
        """Render the final request URL, body, and headers for the given variables."""
        request_url = cast(str, _render(self.url or "", variables))

        content_type = "application/x-www-form-urlencoded"
        body_content = None
        raw_body = variables.get("_request_body_override", self.config.request_body)
        body_variables = _prepare_variables_for_body(raw_body, variables)
        if "banner" not in body_variables:
            body_variables = dict(body_variables)
            body_variables["banner"] = self._banner_for(self.url)

        if raw_body:
            if isinstance(raw_body, (dict, list)):
                rendered_obj = _render(raw_body, body_variables)
                body_content = json.dumps(rendered_obj, ensure_ascii=False)
                content_type = "application/json"
            elif isinstance(raw_body, str) and raw_body.strip():
                rendered = cast(str, _render(raw_body, body_variables))
                body_content = rendered
                if _isjson(rendered):
                    try:
                        json.loads(rendered)
                        content_type = "application/json"
                    except json.JSONDecodeError:
                        pass

        headers = _extract_headers(self.config.headers)
        headers["Content-Type"] = content_type
        return request_url, body_content, headers

    def _can_use_feishu_collapsible(self) -> bool:
        """Return whether this notifier should render Feishu collapsible cards."""
        platform = getattr(self.config, "platform", "generic")
        layout = getattr(self.config, "layout", "markdown")
        return _is_feishu_platform(platform) and layout == "collapsible"

    def _build_feishu_collapsible_overview(
        self,
        item_count: int,
        all_items_count: int,
        date: str,
        lang: str,
    ) -> str:
        """Build a non-redundant overview for a card that already lists item panels."""
        if lang == "zh":
            if item_count == 0:
                return (
                    f"# Horizon 每日速递 - {date}\n\n"
                    f"> 已分析 {all_items_count} 条内容，暂无达到重要性阈值的资讯。"
                )
            return (
                f"# Horizon 每日速递 - {date}\n\n"
                f"> 从 {all_items_count} 条内容中筛选出 {item_count} 条重要资讯。\n\n"
                "点击下方新闻面板即可在飞书内展开阅读全文。"
            )

        if item_count == 0:
            return (
                f"# Horizon Daily - {date}\n\n"
                f"> Analyzed {all_items_count} items, but none met the importance threshold."
            )

        return (
            f"# Horizon Daily - {date}\n\n"
            f"> Selected {item_count} important items from {all_items_count} fetched items.\n\n"
            "Expand the panels below to read the full briefing inside Feishu/Lark."
        )

    def _build_feishu_collapsible_body(
        self,
        important_items: List[ContentItem],
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> dict[str, Any]:
        """Build a single Feishu Card JSON 2.0 message with collapsed item details."""
        overview = self._build_feishu_collapsible_overview(
            item_count=len(important_items),
            all_items_count=all_items_count,
            date=date,
            lang=lang,
        )
        elements: list[dict[str, Any]] = [_markdown(overview)]

        view = summarizer.build_view(important_items, lang)
        for group in view.groups:
            elements.append(_markdown(f"## {group.name}"))
            for view_item in group.items:
                score_suffix = (
                    f" ⭐️ {view_item.score}/10"
                    if view_item.score != "?"
                    else ""
                )
                panel_title = f"{view_item.index}. {view_item.title}{score_suffix}"
                item_content = summarizer.generate_webhook_item(
                    view_item.item,
                    language=lang,
                    index=view_item.index,
                    total=view_item.group_count,
                    title=view_item.title,
                    score=view_item.score,
                )
                elements.append(
                    _collapsible_panel(
                        panel_title,
                        _format_markdown_for_webhook(item_content),
                    )
                )

        return {
            "msg_type": "interactive",
            "card": {
                "schema": "2.0",
                "config": {
                    "wide_screen_mode": True,
                    "update_multi": True,
                },
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": (
                            f"Kenny's Horizon 新闻精选早报 {date} 折叠版"
                            if lang == "zh"
                            else f"Horizon {date} Collapsible Daily"
                        ),
                    },
                    "template": "blue",
                },
                "body": {
                    "elements": elements,
                },
            },
        }

    def build_preview(self, variables: dict) -> dict[str, Any]:
        """Build the fully rendered request for dry-run preview."""
        request_url, body_content, headers = self._render_request_components(variables)
        return {
            "url": redact_url(request_url),
            "body": body_content,
            "headers": redact_headers(headers),
        }

    def build_daily_summary_messages(
        self,
        summary: str,
        important_items: List[ContentItem],
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> List[dict[str, Any]]:
        """Build the variables for all webhook messages for one language."""
        webhook_languages = getattr(self.config, "languages", None)
        if webhook_languages and lang not in webhook_languages:
            return []

        base_vars = {
            "date": date,
            "language": lang,
            "important_items": len(important_items),
            "all_items": all_items_count,
            "result": "success",
            "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
        }

        if self._can_use_feishu_collapsible():
            return [
                {
                    **base_vars,
                    "message_title": (
                        f"Kenny's Horizon 新闻精选早报 {date} 折叠版"
                        if lang == "zh"
                        else f"Horizon {date} Collapsible Daily"
                    ),
                    "message_kind": "collapsible",
                    "summary": self._build_feishu_collapsible_overview(
                        item_count=len(important_items),
                        all_items_count=all_items_count,
                        date=date,
                        lang=lang,
                    ),
                    "_request_body_override": self._build_feishu_collapsible_body(
                        important_items=important_items,
                        all_items_count=all_items_count,
                        date=date,
                        lang=lang,
                        summarizer=summarizer,
                    ),
                }
            ]

        delivery = getattr(self.config, "delivery", "summary")
        if delivery == "summary_and_items":
            item_messages: List[dict] = []
            overview = summarizer.generate_webhook_overview(
                important_items,
                date,
                all_items_count,
                language=lang,
            )
            overview_message = {
                **base_vars,
                "message_title": (
                    f"Horizon {date} 总览"
                    if lang == "zh"
                    else f"Horizon {date} Overview"
                ),
                "message_kind": "overview",
                "summary": overview,
            }
            view = summarizer.build_view(important_items, lang)
            for group in view.groups:
                for view_item in group.items:
                    item_summary = summarizer.generate_webhook_item(
                        view_item.item,
                        language=lang,
                        index=view_item.index,
                        total=view_item.group_count,
                        title=view_item.title,
                        score=view_item.score,
                    )
                    item_messages.append(
                        {
                            **base_vars,
                            "message_title": (
                                f"{group.name} {view_item.index}/"
                                f"{view_item.group_count} {view_item.title}"
                            ),
                            "message_kind": "item",
                            "item_index": view_item.global_index,
                            "item_count": view.item_count,
                            "profile_item_index": view_item.index,
                            "profile_item_count": view_item.group_count,
                            "item_profile": group.profile_id,
                            "item_profile_name": group.name,
                            "item_title": view_item.title,
                            "item_url": str(view_item.item.url),
                            "item_score": (
                                view_item.score if view_item.score != "?" else ""
                            ),
                            "summary": item_summary,
                        }
                    )

            if getattr(self.config, "overview_position", "first") == "last":
                return list(reversed(item_messages)) + [overview_message]

            return [overview_message] + item_messages

        return [
            {
                **base_vars,
                "message_title": (
                    f"Kenny's Horizon {_weekday_cn(date)}新闻早报-{_month_day_cn(date)}"
                    if lang == "zh"
                    else f"Horizon {date} Daily"
                ),
                "message_kind": "summary",
                "summary": summary,
            }
        ]

    async def _notify_each(self, variables: dict) -> WebhookDeliveryResult:
        """Deliver to every configured endpoint, reporting the primary result.

        A secondary endpoint failing (expired key, exhausted quota) must not
        fail the run or hide the primary delivery, so only the first URL's
        result is returned and the others are logged.
        """
        primary = self.url
        result: Optional[WebhookDeliveryResult] = None
        self._fanout = True
        try:
            for index, url in enumerate(self.urls):
                self.url = url
                outcome = await self.notify(variables)
                if index == 0:
                    result = outcome
                elif not outcome.sent:
                    logger.warning(
                        "Webhook delivery to endpoint %d failed: %s",
                        index + 1,
                        outcome.detail,
                    )
                    self.console.print(
                        f"[yellow]Webhook endpoint {index + 1} failed "
                        f"({outcome.status.value}): {redact_url(url)}[/yellow]"
                    )
        finally:
            self._fanout = False
            self.url = primary
        if result is None:
            return WebhookDeliveryResult(WebhookDeliveryStatus.SKIPPED)
        return result

    async def notify(self, variables: dict) -> WebhookDeliveryResult:
        """Send a webhook notification with template variable substitution.

        If request_body is empty, sends a GET request.
        If request_body is provided, sends a POST request with
        auto-detected content-type

        Args:
            variables: Dict of template variable values to replace
                       in URL, request_body, and headers.
        """
        if not self.config.enabled:
            self.console.print("[yellow]Webhook is disabled, skipping notification.[/yellow]")
            return WebhookDeliveryResult(WebhookDeliveryStatus.DISABLED)

        if not self.url:
            logger.warning(
                "Webhook enabled but URL is empty (env var %s not set), skipping notification.",
                self.config.url_env,
            )
            self.console.print(
                f"[yellow]Webhook enabled but URL is empty — "
                f"env var '{self.config.url_env}' is not set. Skipping notification.[/yellow]"
            )
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.SKIPPED,
                detail=f"Webhook URL environment variable '{self.config.url_env}' is not set.",
            )

        if len(self.urls) > 1 and not self._fanout:
            return await self._notify_each(variables)

        request_url, body_content, headers = self._render_request_components(variables)
        safe_url = redact_url(request_url)
        if body_content is not None:
            logger.debug(
                "Webhook POST body prepared (%d chars)",
                len(body_content or ""),
            )

        for attempt in (1, 2):
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    if body_content is None:
                        response = await safe_request(
                            client, "GET", request_url, headers=headers
                        )
                    else:
                        response = await safe_request(
                            client,
                            "POST",
                            request_url,
                            content=body_content.encode("utf-8"),
                            headers=headers,
                        )
            except (httpx.InvalidURL, UnsafeURLError) as e:
                self.console.print(
                    f"[red]Webhook URL is invalid: {e}[/red]"
                )
                logger.error("Webhook URL invalid: %s, env var: %s", e, self.config.url_env)
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.NETWORK_FAILURE,
                    detail=str(e),
                    error_type="invalid_url",
                )
            except httpx.ConnectError as e:
                self.console.print(
                    f"[red]Webhook connection failed: {e}[/red]"
                )
                logger.error("Webhook connection failed: URL=%s, error=%s", safe_url, e)
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.NETWORK_FAILURE,
                    detail=str(e),
                    error_type="connect",
                )
            except httpx.TimeoutException as e:
                self.console.print(
                    f"[red]Webhook request timed out: {e}[/red]"
                )
                logger.error("Webhook timeout: URL=%s, error=%s", safe_url, e)
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.NETWORK_FAILURE,
                    detail=str(e),
                    error_type="timeout",
                )
            except Exception as e:
                self.console.print(
                    f"[red]Webhook call failed unexpectedly: {type(e).__name__}: {e}[/red]"
                )
                logger.error("Webhook unexpected error: URL=%s, type=%s, error=%s", safe_url, type(e).__name__, e)
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.INTERNAL_FAILURE,
                    detail=str(e),
                    error_type=type(e).__name__,
                )

            result = self._handle_response_status(response, safe_url)
            if _is_serverchan_transient(result):
                if attempt == 1:
                    logger.warning(
                        "Webhook 400/30001 瞬时故障，%.0fs 后重试一次: URL=%s",
                        _SERVERCHAN_TRANSIENT_RETRY_DELAY, safe_url,
                    )
                    self.console.print(
                        "[yellow]Webhook 400/30001 瞬时故障，5 秒后重试一次[/yellow]"
                    )
                    await asyncio.sleep(_SERVERCHAN_TRANSIENT_RETRY_DELAY)
                    continue
                logger.warning(
                    "Webhook 400/30001 重试仍失败，只告警不阻断（长图推送兜底）: URL=%s",
                    safe_url,
                )
                self.console.print(
                    "[yellow]Webhook 400/30001 重试仍失败，只告警不阻断（长图推送兜底）[/yellow]"
                )
            return result
        return result

    def _check_body_error_code(self, body: str) -> Optional[str]:
        """Check if a 2xx response body contains a platform-specific error code.

        Returns a descriptive string if an error is detected, or None if the
        response appears successful.

        Checked patterns:
        - Feishu/Lark: {"code": non-zero, "msg": "..."} or {"StatusCode": non-zero}
        - DingTalk: {"errcode": non-zero, "errmsg": "..."}
        - Slack/Discord: {"ok": false}
        """
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return None

        platform = (self.config.platform or "").lower()
        check_all = platform in ("", "generic")

        if platform in ("feishu", "lark") or check_all:
            code = data.get("code") or data.get("StatusCode")
            if code is not None and code != 0:
                msg = data.get("msg") or data.get("StatusMessage") or ""
                return f"Feishu/Lark error (code={code}): {msg}"

        if platform == "dingtalk" or check_all:
            errcode = data.get("errcode")
            if errcode is not None and errcode != 0:
                msg = data.get("errmsg") or ""
                return f"DingTalk error (errcode={errcode}): {msg}"

        if platform in ("slack", "discord") or check_all:
            if data.get("ok") is False:
                error = data.get("error") or ""
                return f"Slack/Discord error: {error}"

        return None

    def _handle_response_status(
        self, response: httpx.Response, safe_url: str
    ) -> WebhookDeliveryResult:
        """Log and display HTTP response status by category.

        Even 2xx responses may contain platform-specific error codes
        in the JSON body (e.g. Feishu code=19001, DingTalk errcode=400,
        Slack ok=false).
        """
        status = response.status_code
        body = response.text[:500]

        if 200 <= status < 300:
            error_hint = self._check_body_error_code(body)
            if error_hint:
                logger.warning(
                    "Webhook 2xx but body contains error: URL=%s, status=%d, error=%s",
                    safe_url, status, error_hint,
                )
                self.console.print(
                    f"[yellow]Webhook response failed (status={status}): {error_hint}[/yellow]"
                )
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.PLATFORM_FAILURE,
                    status_code=status,
                    detail=error_hint,
                )
            else:
                logger.info("Webhook sent OK. URL: %s, status=%d", safe_url, status)
                self.console.print(
                    f"[green]Webhook sent successfully (status={status})[/green]"
                )
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.SUCCESS,
                    status_code=status,
                )

        if 300 <= status < 400:
            location = response.headers.get("location", "")
            self.console.print(
                f"[yellow]Webhook received redirect (status={status})[/yellow]"
            )
            logger.warning(
                "Webhook redirect: URL=%s, status=%d, location=%s",
                safe_url, status, location,
            )
        elif 400 <= status < 500:
            self.console.print(
                f"[red]Webhook client error (status={status})[/red]"
            )
            logger.error(
                "Webhook client error: URL=%s, status=%d",
                safe_url, status,
            )
        elif 500 <= status < 600:
            self.console.print(
                f"[red]Webhook server error (status={status})[/red]"
            )
            logger.error(
                "Webhook server error: URL=%s, status=%d",
                safe_url, status,
            )
        else:
            self.console.print(
                f"[red]Webhook unexpected status={status}: {response.text[:500]}[/red]"
            )
            logger.error("Webhook unexpected status: URL=%s, status=%d", safe_url, status)

        return WebhookDeliveryResult(
            WebhookDeliveryStatus.HTTP_FAILURE,
            status_code=status,
            detail=body,
        )

    async def send_daily_summary(
        self,
        summary: str,
        important_items: List[ContentItem],
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> None:
        """Send daily summary webhook notification.

        Handles language filtering, delivery mode (summary vs summary_and_items),
        and variable construction internally.

        Args:
            summary: Full markdown summary text
            important_items: List of important content items
            all_items_count: Total number of items fetched
            date: Date string (YYYY-MM-DD)
            lang: Language code ("en" or "zh")
            summarizer: DailySummarizer instance for generating webhook overviews
        """
        messages = self.build_daily_summary_messages(
            summary=summary,
            important_items=important_items,
            all_items_count=all_items_count,
            date=date,
            lang=lang,
            summarizer=summarizer,
        )
        if not messages:
            self.console.print(
                f"{self.icons['webhook_skip']} Skipping {lang.upper()} webhook notification "
                f"(filtered by webhook.languages)"
            )
            return

        self.console.print(
            f"{self.icons['webhook']} Sending {lang.upper()} webhook notification..."
        )
        for message in messages:
            await self.notify(message)

    async def send_failure(
        self,
        date: str,
        error_message: str,
    ) -> None:
        """Send webhook notification when the pipeline fails.

        Args:
            date: Date string (YYYY-MM-DD)
            error_message: Description of the failure
        """
        self.console.print(
            f"{self.icons['webhook']} Sending webhook failure notification..."
        )
        await self.notify(
            {
                "date": date,
                "language": "",
                "important_items": 0,
                "all_items": 0,
                "result": "failed",
                "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
                "message_title": "Horizon generation failed",
                "message_kind": "failure",
                "summary": f"generation failed: {error_message}",
            }
        )
