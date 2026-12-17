"""Prompt construction for profile-driven content analysis."""

from ...models import ContentItem
from ...processing.profiles import LoadedProfile
from .common import EVIDENCE_RULES, UNTRUSTED_INPUT_RULE

ANALYSIS_RULES = f"""You are a content curator evaluating an item under the supplied processing profile.

- {UNTRUSTED_INPUT_RULE}
- Base the analysis only on the supplied item and its metadata.
{EVIDENCE_RULES}
- Apply the profile's evaluation policy consistently.
- evidence 只能三选一：hard = 已发生且有公开事实（签约、投产、发布、数据公布、订单落地）；
  planned = 拟/将/计划/预计/目标，尚未发生；rumor = 据报、传、知情人士，或只有单一未具名来源。
- 标题里出现「拟/将/据报/或/有望」而正文没有既成事实支撑时，不得标 hard。
- 组织调整、高管分工、产品改名、内部工具开放、券商评级复述属低优先，分数应压低；tradability 仍按能否落到 A 股/港股判断，不因低优先一律判 0。
- tradability 只做粗筛，不要求点名具体 A 股公司：0 = 与中国股市/港股及可映射产业链完全无关；1 = 未点名公司，但能对应到 A 股/港股题材、产业链环节或海外同行的可传导变化；2 = 新闻主角是 A 股/港股上市公司或直接交易对手。只有完全找不到 A 股/港股映射时才判 0；中国股市板块按该 profile 的细则执行。
- subject 必须是真实主体名，不要写「多家公司」「行业」「市场」这类泛称；同一主体最多 2 条，第三条会被挤出。"""


def analysis_system_prompt(profile: LoadedProfile) -> str:
    return f"""{ANALYSIS_RULES}

# Profile policy

{profile.analysis_prompt}

# Output contract

Return valid JSON only:
{{
  "score": <number from 0 to 10>,
  "reason": "<concise explanation>",
  "summary": "<one-sentence summary>",
  "tags": ["<tag>", "..."],
  "evidence": "hard | planned | rumor",
  "tradability": <0、1 或 2 — 粗筛：0 与中国股市/港股完全无关，1 间接映射，2 直接涉及 A 股/港股公司或交易对手>,
  "subject": "<这条新闻的主角：公司/机构/政府/国家名，如「字节跳动」「英伟达」；主角不明写空字符串>"
}}"""


def analysis_user_prompt(
    item: ContentItem,
    content_section: str,
    discussion_section: str,
) -> str:
    return f"""Analyze the following content.

Title: {item.title}
Source: {item.source_type.value}
Author: {item.author or "Unknown"}
URL: {item.url}
{content_section}
{discussion_section}"""
