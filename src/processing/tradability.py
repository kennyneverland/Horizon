"""tradability：这条新闻能不能落到 A 股标的。

模型从 2026-12-04 起每条都给这个字段（0 无 A 股供应链 / 1 间接 / 2 可直接映射），
但一直只活在内存里：过滤不看它，news_pool 不落它。2026-12-11 的评估报告拿三条
当日反例说明后果——戴安娜王妃「复仇裙」拍卖 6.0 分进财经要闻、本田任命新 CEO
7.0 分进其他科技动态、瑞银下调东亚银行目标价 6.7 分进中国股市。规则写在提示词
里，模型没遵守，代码侧没有任何校验。

这里把它变成一条可复算的规则：tradability = 0 的条目，分数封顶 4.0。五个板块
阈值最低 5.7，4.0 过不去。封顶而不是直接判否，是为了让判定、埋点、补位看到
同一个数——三处各写一套「它该不该进」，才是这类缺陷的老病根。

只看明确的 0。字段缺失（模型没给、12-04 之前的旧数据）一律当没有信息，按原分
处理：把 None 当 0 会把所有没标注的条目一起拦掉。
"""

from __future__ import annotations

from typing import Any, Optional

# 封顶值。低于所有板块的准入阈值（当前最低 5.7），高过它的分数才有意义。
CAP = 4.0

# 闸门只对这些板块生效。tech-blog 是工程深度长文，本来就不该有 A 股映射，
# tradability 对它没有意义；它的默认阈值又正好是 4.0，等于封顶值，于是「加了
# 闸门却静默无效」。2026-12-13 审计指出这不是校验缺失，是作用域假设错了：
# 白名单比补一条 WARNING 彻底，将来再加 profile 也不会踩同一个坑。
GATED_PROFILES = (
    "finance-news",
    "china-market",
    "tech-news",
    "ai-hardware",
    "ai-app",
)


def applies_to(profile_id: Optional[str]) -> bool:
    """这个板块是否受闸门约束。"""
    return profile_id in GATED_PROFILES


def capped_score(score: Optional[float], tradability: Optional[int]) -> Optional[float]:
    """tradability = 0 时分数封顶 ``CAP``；其余原样返回。"""
    if score is None:
        return None
    if tradability == 0:
        return min(float(score), CAP)
    return score


def gated(analysis: Any, *, enabled: bool, profile_id: Optional[str] = None) -> bool:
    """这条分析结果是否被 tradability 闸门拦下。

    ``enabled`` 来自 ``processing.tradability_gate``；关掉即回到「只记录、不拦截」。
    ``profile_id`` 不在白名单里的板块一律不受约束。
    """
    if not enabled or analysis is None:
        return False
    if profile_id is not None and not applies_to(profile_id):
        return False
    return getattr(analysis, "tradability", None) == 0
