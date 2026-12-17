"""早报候选池全量存档：筛掉的几百条也要留下来。

``morning_history`` 落的是入报的 33 条，筛掉的那些当天就没了。但「新闻与盘面
共振」问的是另一个方向的问题——某个题材过去几天有没有新闻、连续几天在发酵。
一个题材完全可能每天各有两条新闻、条条都不够格进 33 条，累积起来却是最硬的
证据。用「今天什么最重要」的横向榜单去回答「这个题材有没有」，是逻辑错配。

所以这里单独存一份全量候选：只存抓取源自带的事实字段（标题、来源、时间、链接、
原文摘要前 400 字），不存模型生成的背景/影响——摘要一旦落盘就成了二手事实，
后面所有判断都建在模型输出上，出了问题回不到原文。

``score`` 是筛选阶段的既有产物，不是为落盘新生成的，一并记下：日后算回查命中率
时，才能区分「有新闻但分低没进榜」和「根本没有新闻」。

保留 14 个自然日：主线矩阵的 10 天按交易日算，新闻按自然日产生，周末照样有新闻
（PQC 案例里卫报报道就落在周六），按 10 个自然日清会先把周末删掉。

只写不读，不参与当天任何判定；写不进去不影响出报。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, List, Optional

from .analysis_log import (
    _evidence_of,
    _profile_of,
    _raw_score_of,
    _score_of,
    _source_label,
    _tags_of,
    _tradability_of,
    _tradability_strict_of,
)

logger = logging.getLogger(__name__)

CST = timezone(timedelta(hours=8))

# 原文摘要截断长度。只给关键词回查用，不给读者看；正文动辄几千字，量级差一个
# 数量级，匹配也用不上。
EXCERPT_LIMIT = 400

# 保留自然日数，约等于 10 个交易日（与主线矩阵同跨度，但计数单位不同）。
KEEP_DAYS = 14


def _excerpt_of(item: Any) -> str:
    """抓取源自带的正文/摘要前 N 字。没有就留空，不用模型补。"""
    content = getattr(item, "content", None)
    if not content:
        return ""
    text = " ".join(str(content).split())
    return text[:EXCERPT_LIMIT]


def _published_of(item: Any) -> str:
    value = getattr(item, "published_at", None)
    if value is None:
        return ""
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)


def _row_of(item: Any) -> dict:
    return {
        "id": str(getattr(item, "id", "") or ""),
        "title": str(getattr(item, "title", "") or ""),
        "url": str(getattr(item, "url", "") or ""),
        "source": _source_label(item),
        "profile": _profile_of(item, "unclassified"),
        "author": str(getattr(item, "author", "") or ""),
        "published_at": _published_of(item),
        "score": _score_of(item),
        # 加权前的分，回查只用它。score 里有题材加权，而过热线不加权，
        # 拿 score 算命中率会把“新闻有但被降权”算成“新闻弱”。
        "score_raw": _raw_score_of(item),
        # 筛选判定用到的三个模型字段。此前它们只活在内存里：同一批条目，
        # 判定时看过 tradability，落盘后却查不到，被拦下的原因无从复盘。
        # 它们与 score 同类，是判定输入而非「模型生成的背景/影响」，
        # 存下来不会把二手结论混进事实字段。
        "tradability": _tradability_of(item),
        "tradability_strict": _tradability_strict_of(item),
        "evidence": _evidence_of(item),
        "tags": _tags_of(item),
        "excerpt": _excerpt_of(item),
    }


def prune_news_pool(out_dir: Path, *, today: str, keep_days: int = KEEP_DAYS) -> int:
    """删掉超出保留期的日档，返回删了几个。按文件名日期算，不押 mtime。"""
    try:
        cutoff = datetime.strptime(today, "%Y-%m-%d").date() - timedelta(days=keep_days)
    except ValueError:
        return 0
    removed = 0
    for path in Path(out_dir).glob("*.json"):
        try:
            day = datetime.strptime(path.stem, "%Y-%m-%d").date()
        except ValueError:
            continue
        if day < cutoff:
            try:
                path.unlink()
                removed += 1
            except OSError as exc:
                logger.warning("News pool: 删不掉 %s（%s）", path.name, exc)
    return removed


def write_news_pool(
    items: Iterable[Any],
    out_dir: Path,
    *,
    today: Optional[str] = None,
    analyzed: Optional[int] = None,
    console: Any = None,
    keep_days: int = KEEP_DAYS,
) -> Optional[Path]:
    """写当天一份全量候选，返回路径；写不进去返回 ``None``，不影响出报。"""
    items = list(items)
    if not items:
        return None
    day = today or datetime.now(CST).strftime("%Y-%m-%d")
    rows: List[dict] = [_row_of(item) for item in items]
    with_excerpt = sum(1 for row in rows if row["excerpt"])
    doc = {
        "date": day,
        "counts": {
            "analyzed": analyzed,
            "pool": len(rows),
            "with_excerpt": with_excerpt,
        },
        "items": rows,
    }
    path = Path(out_dir) / f"{day}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as exc:
        logger.warning("News pool: 写不进去（%s），这一天缺档", exc)
        return None
    pruned = prune_news_pool(out_dir, today=day, keep_days=keep_days)
    if console is not None:
        extra = f"，清掉 {pruned} 份过期档" if pruned else ""
        console.print(
            f"  News pool: {len(rows)} 条候选，{with_excerpt} 条带原文摘要 -> {path}{extra}"
        )
    return path
