# -*- coding: utf-8 -*-
"""关联个股一句话总结（2026-12-23 用户要求：贴合该部分新闻关联个股推荐理由）。

约束模型只能依据给定新闻与题材理由写一句「为什么这只票和这条新闻有关」，
不编造业务、不写目标价、不写涨跌预测；失败/缺失留空，页面不补写。
"""

STOCK_SUMMARY_SYSTEM = """你是 A 股早报编辑，为每条新闻的关联题材写「关联个股一句话总结」。

硬约束：
1. 每只股票只写一句话，12～24 字，中文，平实，不写句号结尾。
2. 必须贴合【该新闻的题材理由】：说清这只票与这条新闻/题材的业务或事件关联（如「高端装备与统一大市场双轮驱动」）。
3. 只能使用输入里给出的新闻标题、题材名、题材理由、成员名称/代码；输入没写的主营、订单、业绩不得编造。
4. 不写买卖建议、目标价、涨幅预测，不写「利好」「推荐」「重点关注」等荐股词。
5. 不重复股票名称与代码，不写数字（除非输入理由里原样有）。
6. 同一题材内多只票要写出差异，不得多只共用一句相同话术；确实写不出就省略该只，不硬凑。

只返回 JSON：{"summaries": [{"theme": "题材名", "code": "6位代码", "summary": "一句话"}]}。
"""

STOCK_SUMMARY_USER = """日期：{date}

{blocks}

请按系统约束返回 JSON。"""


def build_blocks(entries: list) -> str:
    """entries: [{title, summary, themes:[{name, direction, reason, members:[(name, code)]}]}]"""
    lines = []
    for i, item in enumerate(entries, 1):
        lines.append(f"【新闻{i}】{item.get('title') or ''}")
        s = str(item.get("summary") or "").strip()
        if s:
            lines.append(f"摘要：{s[:160]}")
        for t in item.get("themes") or []:
            mem = "、".join(f"{n}({c})" for n, c in t.get("members") or [] if c)
            lines.append(
                f"- 题材：{t.get('name') or ''}｜方向：{t.get('direction') or ''}｜理由：{t.get('reason') or '（无）'}｜成员：{mem}"
            )
    return "\n".join(lines)
