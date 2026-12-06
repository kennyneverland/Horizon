"""题材名归一化：一份实现，三处共用。

``market_history`` 里的题材名逐日会变：「数字经济」一天、「数字经济(量子科技)」
又一天，指同一个东西。不归一化就会当成两个题材，连续强度直接断掉。

本模块从 ``scripts/post_market.py`` 的 ``_norm_theme`` 提出来，行为一字未改；
post_market 与 ``theme_streak`` 现在导入同一个函数，不再各写一份。

注意与 ``build_theme_pool._key`` 的区别：后者只去空白与 XD/ST 前缀，服务于
「同一个人名字的不同写法」；本函数去括号内容与「概念/板块/指数」后缀，服务于
「同一个题材的不同写法」。两者不能合并。
"""

from __future__ import annotations

import re

THEME_NOISE_RE = re.compile(r"[（(][^）)]*[）)]|概念|板块|指数")


def normalize_theme_name(name: object) -> str:
    """去括号内容与「概念/板块/指数」后缀，再去空白。

    「数字经济(量子科技)」与「数字经济」都得到「数字经济」；
    「华为概念」得到「华为」；「芯片」不变。
    """
    return THEME_NOISE_RE.sub("", str(name or "")).replace(" ", "").strip()
