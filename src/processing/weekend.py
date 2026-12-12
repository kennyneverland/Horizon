"""周末不出报：早报与晚报共用这一条判定。

2026-12-12 早报先加了闸（``src/main.py``），当天傍晚发现晚报走的是另一条路：
``scripts/post_market.py`` 的休市闸只问「东财涨停池有没有今天的数」。周日问不到
今天的池子就判休市，18:30 照推一份「休市提示」；东财答不上来时更糟，按开市处理，
用周五的盘面写一份周日的报。同一个节奏要求，出报入口有几个就要锁几个。

判定只看墙钟与星期：周六、周日不出；回补与重跑带 ``--allow-weekend`` 放行，与
「手动 dispatch 一律放行」的口径一致——一刀切挡掉会把回补也挡住。
"""

from __future__ import annotations


def weekend_notice(now, *, allow_weekend: bool, noun: str = "报") -> str:
    """周末返回一句提示，否则返回空串。``noun`` 只改称呼：早报「报」、晚报「晚报」。"""
    if allow_weekend or now.isoweekday() < 6:
        return ""
    return f"{now:%Y-%m-%d} 是{'周六' if now.isoweekday() == 6 else '周日'}，不出{noun}"
