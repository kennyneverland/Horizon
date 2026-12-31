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

import html
import re

THEME_NOISE_RE = re.compile(r"[（(][^）)]*[）)]|概念|板块|指数")

# 与 src/ai/summarizer.py::_escape_markdown 的转义字符集保持一一对应：
# html.escape(quote=True) 管 & < > " '，_MARKDOWN_SPECIAL 给下列 ASCII 标点前加反斜杠，
# _MARKDOWN_BLOCK_START 给行首块标记加反斜杠。改一处必须同时改另一处。
_MD_ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()<>#!|])")
_MD_BLOCK_START_RE = re.compile(r"(?m)^( {0,3})\\(>|[-+] |\d+[.)] )")


def unescape_markdown_label(value: object) -> str:
    """把 markdown 正文里的题材名还原成原始名（_escape_markdown 的逆操作）。

    正文题材标题经 `summarizer._escape_markdown` 输出：`html.escape(quote=True)` 把
    `& < > " '` 变成实体，再给 ASCII 标点前加反斜杠、行首块标记加反斜杠。任何从正文
    或渲染文本读回题材名再参与匹配的地方都先过这里，否则 `飞行汽车\\(eVTOL\\)`
    对不上原始名 `飞行汽车(eVTOL)`（2026-12-31 资金承载覆盖率实测）。
    """
    s = str(value or "")
    s = _MD_BLOCK_START_RE.sub(r"\1\2", s)
    s = _MD_ESCAPE_RE.sub(r"\1", s)
    return html.unescape(s)


def normalize_theme_label(name: object) -> str:
    """正文标题里读出的题材名 → 原始题材名（反转义 + 去首尾空白，不改括号/后缀语义）。"""
    return unescape_markdown_label(name).strip()


# 「其他」是 lianban 的聚合项，不是题材：算连续强度、算次日兑现都没有意义。
# 定义放在这里，theme_streak 与 theme_next_day 共用一份，避免两处各写一个集合后
# 慢慢不一致（一个加了「其它」，另一个没加）。
AGGREGATE_THEME_NAMES = frozenset({"其他", "其它", "未分类"})


def normalize_theme_name(name: object) -> str:
    """去括号内容与「概念/板块/指数」后缀，再去空白。

    「数字经济(量子科技)」与「数字经济」都得到「数字经济」；
    「华为概念」得到「华为」；「芯片」不变。
    先做 markdown 反转义：同一份实现服务所有按题材名匹配的入口，正文读回的名字
    与落盘原始名得到同一个键，不再各写一份。
    """
    text = unescape_markdown_label(name)
    return THEME_NOISE_RE.sub("", text).replace(" ", "").strip()
