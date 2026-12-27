"""落盘 AI 去重与同事件折叠的原始输出，供事后回放与新闻板块评估。

2026-12-27：12-18～25 回放时发现 AI 去重的原始输出没有落盘，被合并/保留的
明细无法逐条复原，只能按标题 token 粗聚事件。这里把每次去重调用的输入摘要、
模型原始返回、解析结果、最终保留与被并走的条目 id 写进
``data/dedup_trace/<YYYYMMDD>.json``，同一天多次调用按 passes 追加。

写失败只打 WARNING，绝不拖垮出报。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

TRACE_DIR = Path("data/dedup_trace")
CST = timezone(timedelta(hours=8))


def _day(today: Optional[str] = None) -> str:
    return today or datetime.now(CST).strftime("%Y%m%d")


def _item_summary(item: Any, index: int) -> Dict[str, Any]:
    processing = getattr(item, "processing", None)
    analysis = getattr(processing, "analysis", None) if processing else None
    classification = getattr(processing, "classification", None) if processing else None
    profile = getattr(classification, "profile", None) if classification else None
    meta = getattr(item, "metadata", None) or {}
    source = meta.get("feed_name") or meta.get("source_name") or meta.get("gn_query") or ""
    return {
        "index": index,
        "id": getattr(item, "id", None),
        "title": getattr(item, "title", None),
        "profile": profile,
        "score": getattr(analysis, "score", None) if analysis else None,
        "event_key": getattr(analysis, "event_key", None) if analysis else None,
        "source": source,
    }


def _ids(items: Iterable[Any]) -> List[Any]:
    return [getattr(item, "id", None) for item in items]


def write_dedup_trace(
    stage: str,
    *,
    items: List[Any],
    kept: Optional[List[Any]] = None,
    dropped: Optional[List[Any]] = None,
    raw_response: Optional[str] = None,
    parsed: Optional[Any] = None,
    note: Optional[str] = None,
    cross_profile: bool = False,
    day: Optional[str] = None,
    trace_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Append one dedup pass to ``data/dedup_trace/<day>.json``."""
    try:
        target_dir = Path(trace_dir) if trace_dir is not None else TRACE_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / f"{_day(day)}.json"
        if path.exists():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                doc = {}
        else:
            doc = {}
        if not isinstance(doc, dict):
            doc = {}
        passes = doc.get("passes")
        if not isinstance(passes, list):
            passes = []
        record: Dict[str, Any] = {
            "stage": stage,
            "cross_profile": bool(cross_profile),
            "at": datetime.now(CST).isoformat(timespec="seconds"),
            "input": [_item_summary(item, i) for i, item in enumerate(items)],
            "kept_ids": _ids(kept) if kept is not None else None,
            "dropped_ids": _ids(dropped) if dropped is not None else None,
        }
        if dropped:
            record["dropped"] = [_item_summary(item, i) for i, item in enumerate(dropped)]
        if raw_response is not None:
            record["raw_response"] = raw_response
        if parsed is not None:
            record["parsed"] = parsed
        if note:
            record["note"] = note
        passes.append(record)
        doc = {"date": _day(day), "passes": passes}
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        return path
    except Exception as exc:  # noqa: BLE001 - 落盘失败不拖垮出报
        logger.warning("dedup trace write failed: %s", exc)
        return None
