# -*- coding: utf-8 -*-
"""读取晚报落盘的三档题材与被引新闻（``data/focus_themes/<date>.json``）。

早报只读这份 JSON，不去 import 晚报侧的 ``scripts/focus_themes.py``——两侧分属
不同运行环境（早报在 src/，晚报在 scripts/），共用一个文件契约比互相导入稳，
也不会把晚报的抓取依赖拖进早报。

读不到、读坏了都返回空，由调用方决定「没有被引新闻」时怎么办：
- ``load`` 给空字典；
- ``cited_news`` 给空列表——这时去重不生效，但早报照常出。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_ROOT = Path("data") / "focus_themes"


def load(date: str, root: Any = None) -> Dict[str, Any]:
    """读某一天晚报落盘的三档与被引新闻；没有就返回空字典。"""
    if not date:
        return {}
    base = Path(root) if root else DEFAULT_ROOT
    path = base / f"{date}.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cited_news(date: str, root: Any = None) -> List[Dict[str, Any]]:
    """当晚 catalysts 的标题指纹，用来把「晚报自己引过的新闻」从早报证据里剔掉。"""
    return list(load(date, root).get("cited_news") or ())
