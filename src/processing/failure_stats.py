# -*- coding: utf-8 -*-
"""S 级数据源故障按日聚合与连续 3 日告警（docs/FAILURE_GRADING.md）。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

STATS_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "failure_stats.json"


def _source_of(err: Any) -> str:
    text = str(err or "").strip()
    if not text:
        return ""
    head = text.split(":", 1)[0].strip()
    return head[:60]


def record_and_check(date: str, errors: List[Any], path: Path = STATS_PATH) -> List[str]:
    sources: Dict[str, int] = {}
    for e in errors or []:
        s = _source_of(e)
        if s:
            sources[s] = sources.get(s, 0) + 1
    doc: Dict[str, Any]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        doc = {"days": []}
    days = [d for d in doc.get("days") or [] if isinstance(d, dict) and d.get("date") != date]
    days.append({"date": date, "sources": sources, "error_count": len(errors or [])})
    days.sort(key=lambda d: str(d.get("date") or ""))
    days = days[-60:]
    warnings: List[str] = []
    for src in sorted(sources):
        streak = 0
        for d in reversed(days):
            if src in (d.get("sources") or {}):
                streak += 1
            else:
                break
        if streak >= 3:
            warnings.append(f"SOURCE_FAIL {src} 连续 {streak} 日")
    out = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "days": days,
        "warnings": warnings,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return warnings
