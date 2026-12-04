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

logger = logging.getLogger(__name__)

STATE_NEW = "new"
STATE_NONE = "none"
STATE_ADVERSE = "adverse"

STATE_LABELS = {STATE_NEW: "增量", STATE_NONE: "无新消息", STATE_ADVERSE: "反向"}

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

# 新事实：动词本身就是事件。
_ACTION_WORDS = (
    "发布", "推出", "签约", "中标", "投产", "获批", "批准", "涨价", "提价",
    "扩产", "量产", "开工", "交付", "收购", "并购", "入股", "订单", "落地",
    "开卖", "上市", "首发", "达成", "合作", "成立", "获批", "增资", "投产",
)

_FOLD_RE = re.compile(r"[\s\-_/·、，,。.：:（）()【】\[\]“”\"'！!？?]")


def _fold(text: Any) -> str:
    return _FOLD_RE.sub("", str(text or "")).lower()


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
    keys = [_fold(raw), _fold(re.split(r"[（(]", raw)[0])]
    for inner in re.findall(r"[（(]([^）)]*)[）)]", raw):
        keys.append(_fold(inner))
    return [k for k in keys if len(k) >= 2]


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
        if _matches(theme, names, _text(article)):
            hits.append(article)

    if not hits:
        return {
            "state": STATE_NONE,
            "label": STATE_LABELS[STATE_NONE],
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
