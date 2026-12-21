"""Two-way impact direction for the A-share themes matched to one item.

Theme matching is a literal word lookup: it can only tell that a story mentions
a theme. Whether the story helps or hurts that theme's constituents is a
reading judgement, so it is asked of the model separately - one short call per
item, and only for themes that already matched.

The direction judge is where a theme's wording is actually produced, so it is
also where the mainline state has to arrive. The picker sees the limit-up count
when it chooses a theme, but the sentence a reader ends up with - "业绩提振需求"
versus "该方向已过热" - is written here. Passing the state only to the picker
left the fire mark with nothing to act on: on 2026-11-18 a theme sitting on 22
limit-ups and marked hot still rendered as a fresh positive.

The member list rides along for the same reason the state does: a bare theme
name cannot tell the judge whether its constituents sit on the restricted side
of a story or the substituting side. On 2026-11-19 an export-control item was
read as negative for 国产 AI 芯片 because the judge only saw the theme name.
"""

import asyncio
import logging
from typing import Any, Dict, List, Literal, Optional, Sequence

from pydantic import BaseModel, Field

from .utils import gather_ai_tasks, parse_json_response
from ..processing.ashare_themes import IMPACT, NEGATIVE, NEUTRAL, POSITIVE, matching_text
from ..processing.mainline import format_state

logger = logging.getLogger(__name__)

EXCERPT_CHARS = 1200

SYSTEM_PROMPT = """你是 A 股题材影响判定助手。给定一条新闻和它已经匹配上的题材，判断这条新闻把每个题材往哪个方向推——必须给出一个主方向，并把反向风险写进 reason。

判定规则：
- 逐个题材独立判断。不要用整条新闻的情绪套给所有题材。
- 判断对象是该题材所对应板块及其成分股的基本面或预期，不是新闻里被点名的那家公司本身。
- 同一件事对不同题材经常方向相反。例如出口管制对国产替代题材偏积极、对依赖海外供应链的题材偏消极；价格战对头部厂商偏积极、对二线厂商偏消极。
- 四个方向：positive（积极影响）、negative（负面影响）、neutral（只是提到该题材，读不出任何方向）、impact（影响：有明确方向但受益方与受损方并存，如出口管制、制裁、加税）。neutral 不是「不好判断」的出口；出口管制/制裁/加税/限制类一律判 impact，不得判 positive。
- 判 impact 时 reason 必须写成「受益方：…；受损方：…」两句，各写具体环节；被限制出口的设备/技术环节属受损方，不得列为受益方。
- 利好与利空同时存在时，取量级更大、对成分股影响更直接的那一侧作主方向，再用「，但…」半句把反向风险写进 reason。只有通篇读不出方向（例如只是把该题材列进一份名单）才判 neutral。
- 题材名后面【】内的内容是主线状态与成员名单，不属于题材名。输出 name 时只写题材名本身，不要带【】及其内容。
- 先看题材成员是谁，再判断方向。同一件事对「站在受限方」的成员是利空，对「站在替代方」的成员是利好。例如海外芯片获取受限，对成员全是国产芯片设计的题材偏积极；对成员是海外卡租赁商的题材偏消极。
- 「成员：」列出的是该题材的成分股，不是这条新闻涉及的公司。判断对象始终是这些成员，不是新闻里被点名的那家公司。
- 题材后面若带主线状态（如「主线算力 涨停22🔥 前日5」），它说明该产业线上一交易日的涨停家数，只说明资金当天是否在交易这个方向，不是这条新闻导致它涨的证据。
- 带 🔥 表示该方向已进入过热区（该站口径：单日 ≥20 家；其对 2022 年以来 946 个交易日的回测显示，达到该量级的主线次日家数腰斩概率约 66%）。方向仍按新闻本身判断，但 reason 必须体现该方向已被充分交易、追高风险上升，不得只写成新增利好。其中「涨停N🔥 前日低」属突然加速、消息驱动，持续性待次日验证；「涨停N🔥 前日也高」属连续亢奋，接近衰竭。
- 标了「今日归零」表示该方向已退潮：方向仍按新闻本身判断，但 reason 应说明已回落，不得写成「正在发酵」。
- 警告、加息、评级下调/目标价下调、风险提示、出口管制/制裁/加征关税/限制类新闻，不得判 positive；若对成分股是明确利空判 negative，读不出则判 neutral。reason 必须写受益方/受损方，不能只写「但加息压估值」却仍标积极影响。
- 出口管制类：被限制出口的设备/技术环节本身是受损方，不得把该环节的设备股列为受益；只有明确处于国产替代/替代方且成员属该环节的才可判 positive，reason 须写明「设备受限压扩产」等受损面。
- 海外宏观（海外央行利率、海外通胀、海外政策）必须写出对 A 股该题材的具体传导链；写不出传导链的判 neutral，不挂个股。不要用「银行」「公用事业」这类宽泛板块承接海外加息。
- 只按新闻主体的直接业务事件判断题材方向，不按主体个股的其他概念标签；PCB 公司建 PCB 工厂，不应因为它是机器人概念股就判机器人题材受益。
- reason 不超过 26 个汉字：前半句是主判断的依据，后半句用「，但…」交代反向风险。不要复述新闻内容。

输出格式：只输出一个 JSON 对象，不要任何解释文字。
{"themes": [{"name": "<题材名>", "direction": "positive|negative|neutral|impact", "reason": "<方向依据>"}]}
name 必须与给定题材名逐字一致，不要新增题材，不要漏掉给定题材。"""


class ThemeVerdict(BaseModel):
    """One theme's direction for one item."""

    name: str
    direction: Literal["positive", "negative", "neutral", "impact"]
    reason: str = ""


class ThemeVerdictBatch(BaseModel):
    themes: List[ThemeVerdict] = Field(default_factory=list)


class ThemeDirectionJudge:
    """Ask the model which way a story pushes each already-matched theme."""

    def __init__(
        self,
        ai_client: Any,
        *,
        concurrency: int = 5,
        max_tokens: int = 400,
    ):
        self.client = ai_client
        self.concurrency = max(concurrency, 1)
        self.max_tokens = max_tokens

    @staticmethod
    def _themes(item: Any) -> List[Dict[str, Any]]:
        metadata = getattr(item, "metadata", None) or {}
        themes = metadata.get("ashare_themes") or []
        return [theme for theme in themes if isinstance(theme, dict) and theme.get("name")]

    async def judge_batch(self, items: Sequence[Any]) -> int:
        """Judge every item that has matched themes; returns the success count.

        A failed item keeps its themes without a direction, and the digest
        renders those under a separate, direction-free label.
        """
        pending = [item for item in items if self._themes(item)]
        if not pending:
            return 0
        semaphore = asyncio.Semaphore(self.concurrency)

        async def run(item: Any) -> bool:
            async with semaphore:
                return await self.judge(item)

        results = await gather_ai_tasks([run(item) for item in pending])
        return sum(1 for ok in results if ok)

    async def judge(self, item: Any) -> bool:
        themes = self._themes(item)
        if not themes:
            return True
        try:
            response = await self.client.complete(
                system=SYSTEM_PROMPT,
                user=self._user_prompt(item, themes),
                temperature=0,
                max_tokens=self.max_tokens,
            )
            verdicts = self._parse(response or "")
        except Exception as exc:  # a direction miss must never fail the item
            logger.warning(
                "Theme direction judge failed for %s: %s", getattr(item, "id", "?"), exc
            )
            return False
        if not verdicts:
            logger.warning(
                "Theme direction judge returned no usable verdict for %s",
                getattr(item, "id", "?"),
            )
            return False
        missed = []
        for theme in themes:
            verdict = verdicts.get(theme["name"])
            if verdict is None:
                # The model sometimes echoes the whole labelled token
                # ("AI芯片【状态：…】") as the name. Fall back to a prefix
                # match so a formatting slip cannot silently drop the verdict.
                for key, candidate in verdicts.items():
                    if key.startswith(theme["name"]):
                        verdict = candidate
                        break
            if verdict is None:
                missed.append(str(theme["name"]))
                continue
            theme["direction"] = verdict.direction
            if verdict.reason:
                theme["direction_reason"] = verdict.reason
        if missed:
            # Silence here is what hid the 11-19 regression: the call returned
            # usable verdicts, so the item counted as a success while a third
            # of its themes had no direction at all.
            logger.warning(
                "Theme direction missing for %s: %s",
                getattr(item, "id", "?"),
                "、".join(missed),
            )
        return True

    @staticmethod
    def _parse(response: str) -> Dict[str, ThemeVerdict]:
        parsed = parse_json_response(response)
        if not isinstance(parsed, dict):
            return {}
        try:
            batch = ThemeVerdictBatch.model_validate(parsed)
        except Exception:
            return {}
        return {
            verdict.name.strip(): verdict
            for verdict in batch.themes
            if verdict.name and verdict.name.strip()
        }

    @staticmethod
    def _user_prompt(item: Any, themes: Sequence[Dict[str, Any]]) -> str:
        text = " ".join(matching_text(item).split())[:EXCERPT_CHARS]
        labelled = []
        for theme in themes:
            extra = []
            tag = format_state(theme.get("mainline"))
            if tag:
                extra.append(f"状态：{tag}")
            members = list(theme.get("members") or [])[:5]
            if members:
                extra.append("成员：" + "、".join(members))
            suffix = f"【{'；'.join(extra)}】" if extra else ""
            labelled.append(f"{theme['name']}{suffix}")
        names = "；".join(labelled)
        return (
            f"新闻内容：{text}\n\n"
            f"已匹配题材：{names}\n\n"
            f"请判断这条新闻把上述每一个题材往哪个方向推：{POSITIVE}（积极影响）、"
            f"{NEGATIVE}（负面影响）、{NEUTRAL}（只是提到、读不出方向），"
            f"或 {IMPACT}（影响：受益方与受损方并存，如出口管制、制裁、加税）。"
            f"必须给主方向，反向风险写进 reason，按给定格式输出 JSON。"
        )
