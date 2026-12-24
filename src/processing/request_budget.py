# -*- coding: utf-8 -*-
"""请求预算计数器：按来源记录请求数，超预算即停。

口径（2026-12-22 修正）：约束的是「一趟抓取」（一个进程 / 一个出口 IP）
最多 40 次 lianban 请求，不是「每日 40 页」——定时任务每趟都是新 runner、
新出口 IP，计数器每趟从 0 开始。计数写入 ``data/request_budget.json``，每次
请求前先 consume；达到上限抛 ``BudgetExceeded``，调用方应停止抓取而不是
继续撞 429。

2026-12-24 修正（第 68/69 号 theme-pool 失败）：旧版按北京自然日重置，而计数
文件又被提交回仓库，同一自然日的第二趟直接读到 40/40 被拦。现按「趟」区分
（Actions 用 GITHUB_RUN_ID，本地用进程号）：同一趟内累计，换趟即从 0 开始；
自然日变化同样清零。文件里保留 date / run_id，只反映最近一趟的计数。
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

DEFAULT_PATH = Path("data/request_budget.json")


class BudgetExceeded(RuntimeError):
    """本趟请求预算已用完。"""


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def _run_id() -> str:
    """本趟的标识：Actions 用 GITHUB_RUN_ID，本地用进程号（一次运行一个进程）。"""
    return os.environ.get("GITHUB_RUN_ID") or f"local-{os.getpid()}"


def _fresh() -> Dict[str, Any]:
    return {"date": _today(), "run_id": _run_id(), "sources": {}}


def _load(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return _fresh()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _fresh()
    if not isinstance(doc, dict):
        return _fresh()
    if doc.get("date") != _today() or doc.get("run_id") != _run_id():
        return _fresh()
    if not isinstance(doc.get("sources"), dict):
        doc["sources"] = {}
    return doc


def consume(
    source: str,
    limit: int,
    *,
    path: Optional[Path] = None,
    note: str = "",
) -> Dict[str, Any]:
    """消耗一次请求预算；超限时抛 ``BudgetExceeded``，不写计数。"""
    p = Path(path) if path else DEFAULT_PATH
    doc = _load(p)
    row = doc["sources"].get(source) or {}
    count = int(row.get("count") or 0)
    if limit > 0 and count >= limit:
        logger.warning("请求预算用尽：%s 本趟 %d/%d，停止请求", source, count, limit)
        raise BudgetExceeded(f"{source} 本趟请求预算已用尽（{count}/{limit}）")
    count += 1
    doc["sources"][source] = {
        "count": count,
        "limit": int(limit),
        "updated_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "note": note,
    }
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    logger.info("请求预算：%s 本趟 %d/%d", source, count, limit)
    return doc["sources"][source]


def snapshot(source: str, *, path: Optional[Path] = None) -> Dict[str, Any]:
    p = Path(path) if path else DEFAULT_PATH
    doc = _load(p)
    return dict(doc["sources"].get(source) or {"count": 0, "limit": 0})
