# -*- coding: utf-8 -*-
"""反哺核验：晚报三档题材与个股，用次日新闻逐条回验。

theme_verify 里的 verify_theme 回答「这条线今天有没有真增量」。这里再往前一步，
回答读者真正想知道的那句：「昨晚说的主线，今天还成不成立」，并守住三条约束：

- C1 证据独立：核验只引当天新闻，晚报当晚自己引用过的那批先剔掉；
- C5 个股不复述：个股只看有没有新增催化／风险，不重述晚报的推荐理由；
- C3 结论可反驳：每条结论必须带一句推翻条件；写不出推翻条件，说明只是在复述。

单独成模块、由 theme_verify 末尾转发导入，是为了让「题材三态词表」与「反哺结论
规则」各占一处，改一个不碰另一个。两个模块之间没有模块级互相导入，谁先被导入都
能跑（theme_verify 对这里的引用在文件末尾，这里对 theme_verify 的引用在函数内部）。
"""
from __future__ import annotations

import difflib
from typing import Any, Dict, Iterable, List, Tuple


def _tv():
    """Lazy handle to theme_verify, so neither module imports the other at load time."""
    from . import theme_verify

    return theme_verify


def title_similarity(left: Any, right: Any) -> float:
    """两段标题的字面相似度（0～1）。折叠空白与标点后再比，避免格式差异误判。"""
    fold = _tv()._fold
    a, b = fold(left), fold(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def dedup_against_brief(
    articles: Iterable[Any],
    brief_news: Iterable[Any],
    threshold: float = 0.8,
) -> Tuple[List[Any], List[Dict[str, Any]]]:
    """剔除晚报当晚已经引用过的新闻（C1／C6）。

    ``brief_news`` 取自 ``data/focus_themes/<date>.json`` 的 ``cited_news``，元素是
    ``{time, title, source}``。catalysts 条目里没有 URL，只能按标题指纹比对。

    返回 ``(kept, dropped)``：``kept`` 才是可用作独立证据的新闻；``dropped`` 每项
    ``{title, brief_title, similarity}``，供日志说明「为什么这条不算增量」。
    """
    titles = [
        str(item.get("title") if isinstance(item, dict) else item or "").strip()
        for item in (brief_news or ())
    ]
    titles = [t for t in titles if t]
    title_of = _tv()._title
    kept: List[Any] = []
    dropped: List[Dict[str, Any]] = []
    for article in articles or ():
        title = title_of(article)
        if not title:
            kept.append(article)
            continue
        best, best_title = 0.0, ""
        for candidate in titles:
            score = title_similarity(title, candidate)
            if score > best:
                best, best_title = score, candidate
        if best >= threshold:
            dropped.append(
                {
                    "title": title,
                    "brief_title": best_title,
                    "similarity": round(best, 3),
                }
            )
        else:
            kept.append(article)
    return kept, dropped


def verify_stock(name: str, articles: Iterable[Any]) -> Dict[str, Any]:
    """个股级核验：今天这只票有没有新增催化或新增风险。

    只按票名匹配、不带题材，避免一只票被整条线的新闻带着一起判成「有增量」
    （C5：不复述晚报的推荐理由，只回答新增了什么）。
    """
    row = _tv().verify_theme("", [name], articles)
    row["name"] = str(name or "")
    return row


# 结论与推翻条件：写不出推翻条件的那一档，说明这个判断本身不可反驳。
_CONCLUSIONS: Dict[str, Tuple[str, str]] = {
    "new": ("", "若明日出现监管、砍单、跌价等反向消息，则此判断需修正"),
    "adverse": ("", "若随后出现中标、订单、获批等新增事实，则此判断需修正"),
    "none": ("", "若连续两个交易日仍无新增事实，则按题材降温处理"),
}

# 块尾一次性印出的推翻条件，按三态顺序列，不随当天行情变。
FALSIFY_NOTE = (
    "观察点：今日有利好新闻，需明日仍有后续；"
    "今日有利空新闻，若随后出现中标、订单、获批等新增事实，说明已被消化；"
    "今日新闻中性，连续两日则按题材降温处理。"
)


def conclusion_of(state: Any) -> str:
    """三态 → 一句结论（事实口径，不再给判断）。未知态给空串，不编结论。"""
    return _CONCLUSIONS.get(str(state or ""), ("", ""))[0]


def falsify_of(state: Any) -> str:
    """三态 → 对应的推翻条件。未知态给空串。"""
    return _CONCLUSIONS.get(str(state or ""), ("", ""))[1]


def decorate(block: str) -> str:
    """在已渲染的题材坐标块上补「结论」与「推翻条件」（C3）。

    ``next_day.render_matrix`` 只负责把三态标签印出来；结论与推翻条件属于判定层，
    放在这里才不会两处各写一套。只改带〔〕标记的行，不动其他文字；一个标记都没
    命中就原样返回，所以关掉三态回验时这段代码等于不存在。
    """
    text = str(block or "")
    if not text.strip():
        return block
    hit = False
    for state, label in dict(_tv().STATE_LABELS, no_news=_tv().LABEL_NO_NEWS).items():
        marker = "〔" + label + "〕"
        if marker in text:
            text = text.replace(
                marker, "〔" + label + "〕"
            )
            hit = True
    if not hit:
        return text
    return text.rstrip() + "\n\n" + FALSIFY_NOTE + "\n"


def verify_brief(
    brief: Dict[str, Any],
    articles: Iterable[Any],
    *,
    dedup: bool = True,
) -> Dict[str, Any]:
    """对前一日晚报的三档题材与个股做整体回验。

    ``brief`` 是 ``focus_themes.load(date)`` 的结果。返回
    ``{source_date, cited_news, dropped, rows}``，每行含
    ``bucket/theme/state/label/conclusion/falsify/reason/evidence/stocks``。

    证据先用 ``dedup_against_brief`` 过滤掉晚报自己引用过的那批——不做这一步，
    早报就会拿晚报的话证明晚报对（C1／C6）。
    """
    corpus = list(articles or ())
    cited = list(brief.get("cited_news") or ())
    dropped: List[Dict[str, Any]] = []
    if dedup and cited:
        corpus, dropped = dedup_against_brief(corpus, cited)

    rows: List[Dict[str, Any]] = []
    for bucket, items in (brief.get("buckets") or {}).items():
        for item in items or ():
            theme = str(item.get("theme") or "")
            stocks = [str(s) for s in (item.get("stocks") or ()) if str(s).strip()]
            result = _tv().verify_theme(theme, stocks, corpus)
            conclusion, falsify = _CONCLUSIONS.get(result["state"], ("", ""))
            stock_rows = []
            for name in stocks:
                one = verify_stock(name, corpus)
                stock_rows.append(
                    {
                        "name": name,
                        "state": one["state"],
                        "label": one["label"],
                        "reason": one["reason"],
                        "hits": one["hits"],
                    }
                )
            rows.append(
                {
                    "bucket": bucket,
                    "theme": theme,
                    "role": item.get("role") or "",
                    "state": result["state"],
                    "label": result["label"],
                    "conclusion": conclusion,
                    "falsify": falsify,
                    "reason": result["reason"],
                    "evidence": result["hits"],
                    "stocks": stock_rows,
                }
            )
    return {
        "source_date": brief.get("date") or "",
        "cited_news": len(cited),
        "dropped": dropped,
        "rows": rows,
    }
