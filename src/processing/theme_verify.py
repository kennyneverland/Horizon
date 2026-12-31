# -*- coding: utf-8 -*-
"""三态回验：晚报的每条题材，今天到底有没有真增量。

晚报的「明日关注」是一组预判，早报的题材坐标却只能回答「今天有没有新闻提到它」。
两者不是一个问题：一条线今天上了三条新闻，可能全是昨晚那件事的复述；另一条线
今天上了新闻，方向却是相反的（监管、砍单、跌价）。所以这里把「有新闻」拆成三态：

- ``new``    今日有报道，且至少一条带新事实（发布/签约/中标/投产/涨价/获批…）
- ``none``   今日没有报道，或报道全是回顾、盘点、观点、研报复述
- ``adverse``今日有报道，且命中利空词（监管、处罚、砍单、跌价、下修、停产…）

判定只读标题与摘要文本，不调模型、不新发请求——候选新闻在早报打分前已经拿到，
这里只是把它们再对一遍。口径上宁漏不误：没有把握的一律算 ``none``，不把复述
当成增量。
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .theme_key import unescape_markdown_label

logger = logging.getLogger(__name__)

STATE_NEW = "new"
STATE_NONE = "none"
STATE_ADVERSE = "adverse"

STATE_LABELS = {STATE_NEW: "今日有利好新闻", STATE_NONE: "今日新闻中性", STATE_ADVERSE: "今日有利空新闻"}
# 没有任何报道，与有报道但全是复述，是两件事：前者今天没有新闻，后者新闻不偏多空。
LABEL_NO_NEWS = "今日无相关新闻"

# 抓取失败的摘要：正文没拿到，只剩站点提示语。这类文本会撞上利空词表
# （「本文作为讨论」「慎点图片」后面常跟原文里的监管、调查字样），2026-12-08
# 就因此把「通信」误判成利空，并跟着进了早报的观察点。整条不参与判定。
_NOISE_MARKERS = (
    "友情提示", "慎点图片", "来自原文", "本文作为讨论",
    "下面为文章大概的总结", "文章大概的总结", "点击查看全文", "扫码关注",
)


def _is_noise(text: str) -> bool:
    """是否只是一段抓取提示语，而不是新闻正文。"""
    return any(m in text for m in _NOISE_MARKERS)


# 利空：消息本身说明这条线的预期在变差。只收词形明确的，像「风险」「不确定」
# 这类满屏都是的词不进表——它们会让一半的行变成反向。
_ADVERSE_WORDS = (
    "监管", "处罚", "立案", "问询函", "关注函", "警示函", "减持", "清仓",
    "亏损", "预亏", "下修", "退市", "暴跌", "跌停", "砍单", "停产", "召回",
    "诉讼", "调查", "终止", "取消", "失败", "推迟", "延期", "降价", "价格战",
    "低于预期", "不及预期", "下架", "禁售", "违规", "冻结", "商誉减值",
)

# 复述：读起来有内容，但对「今天有什么新事」没有回答。命中这些且没有动作词时，
# 算无增量。
_STALE_WORDS = (
    "回顾", "盘点", "梳理", "解读", "展望", "观点", "研报", "评级", "目标价",
    "一文读懂", "科普", "专访", "对话", "观察", "复盘", "详解", "盘点",
)

# 新事实：动词本身就是事件，或本身就在说「预期被改写」。
# 「超预期」是 2026-12-08 补的：它不是动词，但「CPO 出货量超预期」确实是一条
# 新事实，漏掉会让观察点的利好偏少。反向的「低于预期」「不及预期」在
# _ADVERSE_WORDS 里，且 adverse_hit 先判，不会被这里误读成正向。
_ACTION_WORDS = (
    "发布", "推出", "签约", "中标", "投产", "获批", "批准", "涨价", "提价",
    "扩产", "量产", "开工", "交付", "收购", "并购", "入股", "订单", "落地",
    "开卖", "上市", "首发", "达成", "合作", "成立", "增资", "超预期",
)

_FOLD_RE = re.compile(r"[\s\-_/·、，,。.：:（）()【】\[\]“”\"'！!？?]")

# 题材别名桥：晚报用盘面叫法，新闻用行业叫法，两边字面不同但说的是同一回事。
# 只收高频、含义单一的对子——「AI」这类满屏都是的词不进表，它会让每行都命中。
_THEME_ALIASES: Dict[str, tuple] = {
    "光刻机": ("光刻胶", "光刻设备"),
    "半导体设备": ("光刻机", "刻蚀机", "薄膜沉积", "量测设备"),
    "固态电池": ("半固态电池", "全固态电池", "固态电解质"),
    "人形机器人": ("具身智能", "灵巧手"),
    "机器人": ("人形机器人", "具身智能"),
    "算力": ("智算中心", "算力租赁", "AI服务器"),
    "光模块": ("CPO", "800G光模块", "1.6T光模块"),
    "低空经济": ("eVTOL", "飞行汽车", "低空飞行器"),
    "可控核聚变": ("核聚变", "聚变堆"),
    "创新药": ("ADC", "GLP-1", "双抗"),
    "海上风电": ("海风", "海上风电场"),
    "储能": ("新型储能", "工商业储能", "大储"),
    "国产替代": ("自主可控", "国产化"),
    "数据要素": ("数据交易", "数据资产"),
    "稀土永磁": ("稀土", "钕铁硼"),
    "宠物经济": ("宠物食品", "宠物医疗"),
}




def _fold(text: Any) -> str:
    return _FOLD_RE.sub("", unescape_markdown_label(text)).lower()


def _alias_index() -> Dict[str, tuple]:
    """Bidirectional alias index, keyed on folded text (CPO 和 cpo 是同一个键)。"""
    index: Dict[str, set] = {}
    for key, names in _THEME_ALIASES.items():
        folded_key = _fold(key)
        index.setdefault(folded_key, set()).update(_fold(n) for n in names)
        for name in names:
            index.setdefault(_fold(name), set()).add(folded_key)
    return {k: tuple(sorted(v)) for k, v in index.items()}


_ALIASES = _alias_index()

# 盘面叫法常带一个通用后缀（「机器人概念」「电网概念」），新闻只写词根。
# 不剥掉它，这类题材永远零命中：2026-12-08 早报 9 条线里 7 条 hits=0，
# 当日新闻里明明有 6 条含「机器人」，只是都写「机器人」而不写「机器人概念」。
_THEME_SUFFIXES = ("概念", "板块", "行业", "题材", "产业链", "指数", "主题", "赛道")



def _text(article: Any) -> str:
    """Title plus summary, however the caller hands the article over."""
    if isinstance(article, dict):
        title = article.get("title") or ""
        summary = article.get("summary") or article.get("description") or ""
    else:
        title = getattr(article, "title", "") or ""
        summary = getattr(article, "summary", "") or ""
        if not summary:
            meta = getattr(article, "metadata", None) or {}
            summary = meta.get("summary") or meta.get("description") or ""
    return f"{title} {summary}".strip()


def _title(article: Any) -> str:
    if isinstance(article, dict):
        return str(article.get("title") or "")
    return str(getattr(article, "title", "") or "")


def _theme_keys(theme: str) -> List[str]:
    """Folded forms a headline could use for this theme.

    晚报的题材名常带括号补充（「光刻机（胶）」），而新闻标题只会写「光刻胶」或
    「光刻机」。把括号拆开、两边各算一个键，否则带括号的题材永远对不上。
    """
    raw = str(theme or "")
    base = re.split(r"[（(]", raw)[0]
    keys = [_fold(raw), _fold(base)]
    for inner in re.findall(r"[（(]([^）)]*)[）)]", raw):
        inner = inner.strip()
        if len(inner) >= 2:
            keys.append(_fold(inner))
            keys.append(_fold(base + inner))
        elif len(inner) == 1 and len(base) >= 2:
            # 「光刻机（胶）」：新闻写「光刻胶」——把基名的末字换成括号里的字。
            # 单字本身不成键（误伤太多），但换掉一个字的完整词可以。
            keys.append(_fold(base[:-1] + inner))
    # 先剥通用后缀，再走别名桥：剥完的「机器人」才能在桥里接上「人形机器人」。
    for key in list(keys):
        for suf in _THEME_SUFFIXES:
            if not key.endswith(suf):
                continue
            stem = key[: -len(suf)]
            # 剥完不足两字的不成键；只剩一串英文缩写（「AI概念」→「ai」）的也不成键——
            # 这类词满屏都是，会把不相干的标题全拉进来（同 _THEME_ALIASES 的取舍）。
            if len(stem) >= 2 and not stem.isascii():
                keys.append(stem)
    # 别名桥：只在原词对不上时才需要，但键表里一起给，匹配处不区分来源。
    for key in list(keys):
        for alias in _ALIASES.get(key, ()):
            keys.append(_fold(alias))
    return [k for k in dict.fromkeys(keys) if len(k) >= 2]


def _matches(theme: str, stocks: Sequence[str], text: str) -> bool:
    """Does this article talk about the theme or one of its carriers?"""
    folded = _fold(text)
    if not folded:
        return False
    if any(key in folded for key in _theme_keys(theme)):
        return True
    for name in stocks or ():
        name = _fold(name)
        if len(name) >= 2 and name in folded:
            return True
    return False


def adverse_hit(text: str) -> bool:
    """True when the text carries a word that makes the line worse, not better."""
    body = str(text or "")
    return any(word in body for word in _ADVERSE_WORDS)


def is_increment(text: str) -> bool:
    """True when the text reports something that happened today, not a re-telling."""
    body = str(text or "")
    if not body:
        return False
    if adverse_hit(body):
        return False  # 利空单独归 adverse，不靠增量
    if any(word in body for word in _ACTION_WORDS):
        return True
    # 没有动作词也没有复述词：可能是纯事实短讯，按无增量处理（宁漏不误）。
    return False


def verify_theme(
    theme: str,
    stocks: Optional[Iterable[str]] = None,
    articles: Optional[Iterable[Any]] = None,
) -> Dict[str, Any]:
    """Three-state check for one brief theme.

    Returns ``{state, label, hits, reason}``. ``hits`` carries up to three titles so
    the log can say which story drove the call.
    """
    names = [str(s) for s in (stocks or ()) if str(s).strip()]
    hits: List[Any] = []
    for article in articles or ():
        text = _text(article)
        if _is_noise(text):
            continue
        if _matches(theme, names, text):
            hits.append(article)

    if not hits:
        return {
            "state": STATE_NONE,
            "label": LABEL_NO_NEWS,
            "hits": [],
            "reason": "今日新闻里没有这条线的报道",
        }

    adverse = [a for a in hits if adverse_hit(_text(a))]
    if adverse:
        return {
            "state": STATE_ADVERSE,
            "label": STATE_LABELS[STATE_ADVERSE],
            "hits": [_title(a) for a in adverse[:3]],
            "reason": f"今日 {len(hits)} 条报道中 {len(adverse)} 条为利空",
        }

    increments = [a for a in hits if is_increment(_text(a))]
    if increments:
        return {
            "state": STATE_NEW,
            "label": STATE_LABELS[STATE_NEW],
            "hits": [_title(a) for a in increments[:3]],
            "reason": f"今日 {len(increments)} 条报道带新事实",
        }

    return {
        "state": STATE_NONE,
        "label": STATE_LABELS[STATE_NONE],
        "hits": [_title(a) for a in hits[:3]],
        "reason": f"今日 {len(hits)} 条报道均为复述或观点，无新事实",
    }


def annotate(result: Dict[str, Any], articles: Iterable[Any]) -> Dict[str, Any]:
    """Attach ``verify`` to every row of a ``next_day.cross`` result."""
    corpus = list(articles or ())
    for row in result.get("rows") or []:
        row["verify"] = verify_theme(
            str(row.get("theme") or ""),
            row.get("stocks") or (),
            corpus,
        )
    return result


def summarize(result: Dict[str, Any]) -> Dict[str, int]:
    """Distribution of the three states over the rows, for the log and the dump."""
    dist = {STATE_NEW: 0, STATE_NONE: 0, STATE_ADVERSE: 0}
    for row in result.get("rows") or []:
        state = (row.get("verify") or {}).get("state")
        if state in dist:
            dist[state] += 1
    return dist


def dump(day: str, result: Dict[str, Any], root: Optional[Path] = None) -> Optional[Path]:
    """Write the day's three-state call to ``data/theme_verify/YYYY-MM-DD.json``."""
    try:
        base = Path(root) if root else Path("data") / "theme_verify"
        base.mkdir(parents=True, exist_ok=True)
        payload = {
            "date": day,
            "source_date": result.get("source_date") or "",
            "distribution": summarize(result),
            "rows": [
                {
                    "bucket": row.get("bucket"),
                    "theme": row.get("theme"),
                    "matched": row.get("matched") or [],
                    "state": (row.get("verify") or {}).get("state"),
                    "hits": (row.get("verify") or {}).get("hits") or [],
                    "reason": (row.get("verify") or {}).get("reason"),
                }
                for row in result.get("rows") or []
            ],
        }
        path = base / f"{day}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
    except Exception as exc:  # noqa: BLE001 - 落盘失败不该弄挂早报
        logger.warning("theme_verify dump failed: %s", exc)
        return None

# Feedback-loop checks (C1/C3/C5); re-exported so callers use theme_verify.
from .theme_verify_brief import dedup_against_brief, title_similarity, verify_brief, verify_stock  # noqa: E402,F401
