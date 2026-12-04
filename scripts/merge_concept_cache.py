#!/usr/bin/env python3
"""\u628a\u4e00\u6b21\u6293\u53d6\u7684\u6982\u5ff5\u7f13\u5b58\u5408\u5e76\u8fdb\u968f\u4ed3\u5e93\u53d1\u5e03\u7684\u7d22\u5f15\uff08data/stock_concepts.json.gz.b64 \u53ca .p2-.p4\uff09\u3002

\u4e3a\u4ec0\u4e48\u8981\u843d\u76d8\uff1a\u4e00\u53ea\u80a1\u7684\u6982\u5ff5\u9875\u7ea6 2.5 \u79d2\uff0c\u5168\u6c60\u51e0\u5343\u53ea\u5c31\u662f\u51e0\u5c0f\u65f6\u3002\u7f13\u5b58\u53ea\u7559\u5728 .cache\uff08\u4e0d\u5165\u5e93\uff09\uff0c
\u6362\u53f0\u673a\u5668\u6216\u6e05\u4e00\u6b21\u5c31\u5f97\u91cd\u6293\u3002\u5199\u8fdb\u4ed3\u5e93\u91cc\u7684\u7d22\u5f15\u540e\uff0cbuild_theme_crosswalk \u4e0d\u5e26 --payload \u4e5f\u80fd\u91cd\u5efa\u5bf9\u7167\u8868\u3002

    python scripts/merge_concept_cache.py --check   # \u53ea\u62a5\u544a\uff0c\u4e0d\u5199\r
    python scripts/merge_concept_cache.py           # \u5408\u5e76\u5e76\u5199\u5165 4 \u4e2a\u5206\u6bb5
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stock_concepts as sc  # noqa: E402

CACHE = Path(".cache/crosswalk_concepts.json")


def normalise(entry: Any) -> Dict[str, Any]:
    """\u7f13\u5b58\u91cc\u7684\u6982\u5ff5\u9879\u662f [\u540d\u79f0, \u63cf\u8ff0]\uff0c\u7d22\u5f15\u7528\u7684\u662f [\u540d\u79f0, \u5173\u8054\u80a1, \u63cf\u8ff0]\u3002

    \u4e0d\u5bf9\u9f50\u4f1a\u8ba9\u4e0b\u6e38\u53d6 c[2] \u65f6\u62ff\u5230\u4e0d\u662f\u516c\u53f8\u539f\u6587\u7684\u4e1c\u897f\u3002\r
    """
    if not isinstance(entry, dict):
        return {}
    rows: List[List[str]] = []
    for item in entry.get("concepts") or []:
        if isinstance(item, str):
            if item.strip():
                rows.append([item.strip(), "", ""])
        elif isinstance(item, (list, tuple)) and item:
            name = str(item[0] or "").strip()
            desc = str(item[1] or "") if len(item) == 2 else str(item[2] or "")
            if name:
                rows.append([name, "", desc])
    return {"name": entry.get("name") or "", "concepts": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=str(CACHE))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    cache_path = Path(args.cache)
    if not cache_path.exists():
        print(f"merge: \u7f3a {cache_path}\uff0c\u6ca1\u6709\u53ef\u5408\u5e76\u7684\u7f13\u5b58", file=sys.stderr)
        return 2
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    doc = sc.load_index()
    stocks: Dict[str, Any] = dict(doc.get("stocks") or {})
    before = len(stocks)
    added = 0
    for code, entry in cache.items():
        row = normalise(entry)
        if not row.get("concepts"):
            continue
        if code not in stocks:
            added += 1
        stocks[code] = row
    print(
        f"merge: \u7f13\u5b58 {len(cache)} \u53ea\uff0c\u7d22\u5f15\u539f\u6709 {before} \u53ea\uff0c\u5408\u5e76\u540e {len(stocks)} \u53ea\uff08\u65b0\u589e {added}\uff09",
        file=sys.stderr,
    )
    if args.check:
        return 0
    tz = timezone(timedelta(hours=8))
    doc = {
        "meta": {
            "built": datetime.now(tz).strftime("%Y-%m-%dT%H:%M:%S"),
            "stocks": len(stocks),
            "source": "\u540c\u82b1\u987a\u4e2a\u80a1\u6982\u5ff5\u9875",
        },
        "stocks": stocks,
    }
    for path, size in sc.write_index(doc):
        print(f"  {path} {size} \u5b57\u8282", file=sys.stderr)
    back = sc.load_index()
    print(f"\u56de\u8bfb\uff1a{len(back.get('stocks') or {})} \u53ea\uff0cmeta={back.get('meta')}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
