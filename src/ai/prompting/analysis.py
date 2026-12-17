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
- 组织调整、高管分工、产品改名、内部工具开放、券商评级复述属低优先，tradability 通常为 0。
- tradability_strict 是只落盘、不参与筛选的严格观察口径：只按「有没有具体 A 股承接」判：0 = 没有点名任何 A 股上市公司，也说不出具体 A 股供应链环节（客户/供应商/同业可比）；1 = 能点名至少一家 A 股公司或具体环节，但只是间接；2 = 新闻主角就是 A 股公司或直接交易对手。只有同行业、同主题、海外扩产或海外初创融资，却点不出具体 A 股承接的，一律判 0，不要判 1。例：Faraday Future 出售整车业务、Antares Nuclear 海外融资、US Farathane 美国工厂扩建，若未点名 A 股客户/供应商，均判 0。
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
  "tradability": <0、1 或 2 — 参与筛选：0 无 A 股供应链，1 间接，2 可直接映射>,
  "tradability_strict": <0、1 或 2 — 严格观察口径，只落盘，不参与筛选>,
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
