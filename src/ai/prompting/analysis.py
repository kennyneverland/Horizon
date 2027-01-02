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
- 以下低价值/噪声类属低优先，分数应压低，不因标题含 AI、科技或金融就抬高：
  组织调整、高管分工、产品改名、内部工具开放；
  生活/人物/娱乐/消费医疗创业（如生育诊所出售、关停）等与 A 股或科技产业无关的稿件；
  海外公司招聘、扩编、单一人事变动，无产能/订单/价格等硬信息；
  泛泛的 AI 工具/模型发布，未给出定价、付费客户、收入或成本影响；
  香港本地养老金、收费等与 A 股题材无关的本地金融新闻；
  券商评级复述、单一目标价调整，未给出新的基本面事实或可核对传导。
  海外低传导（海外小公司融资/获批/招聘、非科技主线的海外社会与政治稿件）；
  评论/观点/预测稿（社论、专栏、观点访谈，没有新增事实）；
  泛低价值产品（泛泛的 AI 工具/功能上线、单一创业公司产品发布，无定价、付费客户、收入或成本影响）。
  近期实例（12-21～12-31 审计噪声，按内容判断不是关键词）：IMVARIA 获 FDA 肺结节检测许可、Progressive 收购 Fetch Pet Insurance（海外低传导）；Nvidia 投资 AI 公司的评论稿、Quoting Artificial Analysis（评论/观点）；Friend's AI 吊坠月费 999 美元、Meta 把聊天变社交广告（泛低价值产品）。
- 前日晚报确认热点（user prompt 附「前日晚报市场确认热点清单」时生效）：score 填不含热点加分的基础分，按本板块评分口径正常打分；新闻若针对清单中的热点给出新增事实或催化（政策/预算、订单/中标、业绩、数据公布、公司公告、海外映射、价格/供需变化、攻击事件、技术路线），填 hot_theme_match（须是清单里的热点题材名）、hot_boost（0-2，由程序加到基础分：单条上限 +2、最终不超过 7 分，基础分已达 8 分以上不加分）、hot_reason（依据）；不要把热点加分自行计入 score；仅盘面复盘、板块拉升、涨停潮、收评、ETF 推介、券商评级复述不因热点加分（hot_boost 写 0）。
- market_recap：纯盘面复盘、板块拉升、涨停潮、收评、ETF 推介、指数涨跌或券商评级/目标价复述等没有新增事实的稿件填 true，其余填 false。
- subject 必须是真实主体名，不要写「多家公司」「行业」「市场」这类泛称；同一主体最多 2 条，第三条会被挤出。
- tags 必须来自正文/标题里实际写到的人名、机构、事件或概念，不得照抄参考链接里的无关条目；正文没提的事件不能进标签。
- 新闻主体是某个产业/题材（如工信部发布人形机器人标准）时，优先使用该题材同名概念（如「人形机器人」），不要用泛相关概念（如「特斯拉概念」）替代；正文题材名与摘要里的题材名必须一致。
- event_key 是这条新闻的事件键，用于去重：写成「主体-事件」的全小写英文连字符短语（最多 5 个词，如 nvidia-h200-export-rule、ecb-rate-hike），只描述标题的主事件；同一事件的不同来源、不同语言报道必须给同一个 event_key；无法判断单一事件时写空字符串。"""


def analysis_system_prompt(profile: LoadedProfile, hot_context: bool = False) -> str:
    # 2027-01-02 建议一：有前日晚报热点上下文时才在输出契约里追加三个留痕字段。
    hot_extra = ""
    if hot_context:
        hot_extra = (
            ',\n  "hot_theme_match": "<命中的前日晚报确认热点题材名；未命中写空字符串>",'
            '\n  "hot_boost": <0 到 2 的加分额；由程序加到基础分，无加分写 0>,'
            '\n  "hot_reason": "<加分依据：新闻里的新增事实；无写空字符串>"'
        )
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
  "subject": "<这条新闻的主角：公司/机构/政府/国家名，如「字节跳动」「英伟达」；主角不明写空字符串>",
  "event_key": "<lowercase-hyphen-event-slug，如 nvidia-h200-export-rule；无法判断写空字符串>",
  "market_recap": <true 表示纯盘面复述类稿件；否则 false>{hot_extra}
}}"""


def analysis_user_prompt(
    item: ContentItem,
    content_section: str,
    discussion_section: str,
    focus_section: str = "",
) -> str:
    return f"""Analyze the following content.

Title: {item.title}
Source: {item.source_type.value}
Author: {item.author or "Unknown"}
URL: {item.url}
{content_section}
{discussion_section}{focus_section}"""
