#!/usr/bin/env python3
"""生成题材池抓取的优先级名单。

池内 700 多个题材，每晚 120 个配额，轮一遍要 6 晚。但晚报的补涨候选只从
矩阵内的题材取（_pullback_candidates 按当日主线名去池里找），矩阵外那些
抓了也用不上。把矩阵内约 170 个排到最前，一轮从 6 晚压到 1.5 晚。

两个来源：
  1. data/mainline_map.json 的 lines：晚报各条主线各自挂的池内题材；
  2. 最近 N 天 data/market_history/*.json 的 kpi._themes：当日涨停题材。

匹配口径直接用 build_theme_pool._key()，与抓取端同源——另写一份归一化
就会出现「生成时认为命中、排队时匹配不上」这类只在跨文件时才暴露的错。

用法：
  python scripts/build_priority_themes.py
  python scripts/build_priority_themes.py --days 3 --out data/priority_themes.json

落盘：data/priority_themes.json
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_theme_pool import _key  # noqa: E402  归一化口径与抓取端同一份

MAP_DEFAULT = ROOT / "data" / "mainline_map.json"
HISTORY_GLOB = str(ROOT / "data" / "market_history" / "*.json")
OUT_DEFAULT = ROOT / "data" / "priority_themes.json"


def _mainline_themes(path: Path) -> List[str]:
    """mainline_map.json 里各条主线各自挂的池内题材名。"""
    doc = json.loads(path.read_text(encoding="utf-8"))
    lines = doc.get("lines") or {}
    out: List[str] = []
    if isinstance(lines, dict):
        for names in lines.values():
            for n in names or []:
                if isinstance(n, str) and n.strip():
                    out.append(n.strip())
    return out


def _history_themes(paths: List[str]) -> List[str]:
    """market_history 里 kpi._themes 的题材名，即当日真在涨的那几条线。"""
    out: List[str] = []
    for p in paths:
        doc = json.loads(Path(p).read_text(encoding="utf-8"))
        for t in (doc.get("kpi") or {}).get("_themes") or []:
            if isinstance(t, dict):
                n = str(t.get("name") or "").strip()
                if n:
                    out.append(n)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="生成题材池抓取的优先级名单")
    ap.add_argument("--map", default=str(MAP_DEFAULT))
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--days", type=int, default=1, help="取最近 N 天的 market_history，默认 1")
    args = ap.parse_args()

    names: List[str] = []
    src: Dict[str, Any] = {}

    mp = Path(args.map)
    if mp.exists():
        got = _mainline_themes(mp)
        names.extend(got)
        try:
            shown = str(mp.resolve().relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            shown = mp.name
        src["mainline_map"] = {"path": shown, "themes": len(got)}
    else:
        print(f"priority: {mp} 不存在，跳过矩阵行", file=sys.stderr)

    paths = sorted(glob.glob(HISTORY_GLOB))
    if paths:
        picked = paths[-max(1, args.days):]
        got = _history_themes(picked)
        names.extend(got)
        src["market_history"] = {
            "files": [Path(p).name for p in picked],
            "themes": len(got),
        }
    else:
        print("priority: data/market_history 为空，只按矩阵行排", file=sys.stderr)

    seen: set = set()
    uniq: List[str] = []
    for n in names:
        k = _key(n)
        if k and k not in seen:
            seen.add(k)
            uniq.append(n)

    if not uniq:
        print("priority: 两个来源都为空，不生成名单", file=sys.stderr)
        return 1

    doc = {
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "source": src,
        "count": len(uniq),
        "themes": uniq,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"priority: {len(uniq)} themes -> {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
