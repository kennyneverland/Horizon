# -*- coding: utf-8 -*-
"""关联个股一句话总结（2026-12-23 用户要求：贴合该部分新闻关联个股推荐理由；
晚间补充：与盘面指标合并，同时提示机会与风险）。

一句话 = 与这条新闻/题材的业务或事件关联 + 基于题材盘面指标与个股盘面指标的机会/风险。
失败/缺失留空，页面不补写。
"""

STOCK_SUMMARY_SYSTEM = """你是 A 股早报编辑，为每条新闻的关联题材写「关联个股一句话总结」。

每只股票只写一句话（16～40 字，中文，不写句号结尾），同时包含两层意思：
1. 关联：贴合这条新闻的题材理由，说清这只票与这条新闻/题材在业务或事件上的关系（如「高端装备与统一大市场双轮驱动」）。
2. 机会或风险：结合给出的题材盘面指标与个股盘面指标，点出当下的机会或风险，必须落到具体指标上。

盘面指标用法：
- 题材盘面：板块昨日涨跌幅、今日 09:45 涨跌幅、昨日是否进主线及连续天数、昨日主力净额、过去 5 日主力净额。
- 个股盘面：昨日涨跌幅、今日 09:45 涨跌幅、60 日涨幅、是否创 60 日新高或距 60 日高点、前日主力净额、前5日主力净额（同花顺口径，亿元）、成员备注（如「近 10 日走弱」）。
- 可以写「近 10 日走弱」「创 60 日新高后回落」「距 60 日高点仍有空间」「主力连续流出」「板块主线延续」这类盘面表述；成员备注里有「近 10 日走弱」的必须体现这一风险，不得只说利好。
- 盘面走弱、高位、资金流出、涨幅已大要明说风险；低位企稳、资金流入、板块主线延续可说明机会，但不得预测涨幅。

硬约束：
1. 只能使用输入里给出的新闻标题、题材名、方向、理由、成员名称与盘面数据；输入没写的主营、订单、业绩不得编造。
2. 不得编造任何数字；引用指标数字必须与输入一致，输入标「—」的指标不得提及。
3. 不写买卖建议、目标价、涨幅预测，不用「买入」「卖出」「推荐」「重点关注」「利好」「牛股」等词。
4. 不重复股票名称与代码，不写「台账」「口径」「样本」「验证」等内部词。
5. 同一题材内多只票要写出差异，不得多只共用一句相同话术；确实写不出就省略该只，不硬凑。

只返回 JSON：{"summaries": [{"theme": "题材名", "code": "6位代码", "summary": "一句话"}]}。
"""

STOCK_SUMMARY_USER = """日期：{date}

{blocks}

请按系统约束返回 JSON。"""


def build_blocks(entries: list) -> str:
    """entries: [{title, summary, themes:[{name, direction, reason, board, members:[{name, code, note, metrics}]}]}]"""
    lines = []
    for i, item in enumerate(entries, 1):
        lines.append(f"【新闻{i}】{item.get('title') or ''}")
        s = str(item.get("summary") or "").strip()
        if s:
            lines.append(f"摘要：{s[:160]}")
        for t in item.get("themes") or []:
            lines.append(
                f"- 题材：{t.get('name') or ''}｜方向：{t.get('direction') or ''}｜理由：{t.get('reason') or '（无）'}"
            )
            board = str(t.get("board") or "").strip()
            if board:
                lines.append(f"  题材盘面：{board}")
            for m in t.get("members") or []:
                meta = []
                if m.get("note"):
                    meta.append(f"备注：{m['note']}")
                if m.get("metrics"):
                    meta.append(f"盘面：{m['metrics']}")
                lines.append(
                    f"  · {m.get('name') or ''}({m.get('code') or ''})" + ("｜" + "｜".join(meta) if meta else "")
                )
    return "\n".join(lines)
