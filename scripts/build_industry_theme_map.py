#!/usr/bin/env python3
"""\u4e1c\u8d22\u884c\u4e1a \u2194 \u8fde\u677f\u7f51\u9898\u6750\u5bf9\u7167\u8868\uff1a\u590d\u7528 crosswalk \u7684\u6210\u5458\u5171\u73b0\u7b97\u6cd5\u3002

\u4e3a\u4ec0\u4e48\u8981\u8fd9\u4e00\u5c42\uff1a\u8d44\u91d1\u9762\u677f\u7ed9\u7684\u677f\u5757\u540d\u6709\u4e00\u534a\u662f\u884c\u4e1a\u8bed\u4e49\uff08\u7164\u70ad\u884c\u4e1a\u3001\u5bb6\u7535\u884c\u4e1a\uff09\uff0c\u540c\u82b1\u987a\u6982\u5ff5\u5c42
\u5929\u7136\u5bf9\u4e0d\u4e0a\u3002\u884c\u4e1a\u5c42\u7528\u5df2\u6709\u7684 log/industry_em.json\uff085383 \u53ea\u5168\u8986\u76d6\uff09\uff0c
\u4e0d\u6d88\u8017\u4efb\u4f55\u6293\u53d6\u914d\u989d\u3002

\u8f93\u5165\uff1a
  data/theme_pool/pool.json   \u9898\u6750 \u2192 \u6210\u5458\u4ee3\u7801
  log/industry_em.json        \u4ee3\u7801 \u2192 {em: \u4e09\u7ea7\u884c\u4e1a, csrc: \u8bc1\u76d1\u4f1a\u884c\u4e1a}

\u884c\u4e1a\u540d\u6309 "-" \u62c6\u6bb5\uff0c\u4e00\u7ea7\u5230\u4e09\u7ea7\u90fd\u6536\uff0c\u540c\u540d\u5408\u5e76\u4ee3\u7801\u96c6\u5408\u3002\u9608\u503c\u4e0e crosswalk \u5b8c\u5168\u540c\u4e00\u5957\n\uff08MIN_HIT=3\u3001MIN_SHARE=0.10\uff09\uff0c\u4e0d\u65b0\u589e\u53c2\u6570\u3002

    python scripts/build_industry_theme_map.py
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_theme_crosswalk as btc  # noqa: E402

POOL = Path("data/theme_pool/pool.json")
IND = Path("log/industry_em.json")
OUT = Path("data/industry_theme_map.json")
TOP_PER_INDUSTRY = 10
DEPTH = 3


def industry_groups(ind: Dict[str, Any], depth: int = DEPTH) -> Dict[str, Set[str]]:
    """\u884c\u4e1a\u540d \u2192 \u4ee3\u7801\u96c6\u3002em \u4e0e csrc \u90fd\u53d6\uff0c\u6309 \"-\" \u5207\u524d depth \u6bb5\u3002"""
    groups: Dict[str, Set[str]] = {}
    for code, v in (ind or {}).items():
        if not isinstance(v, dict):
            continue
        c = str(code).strip()
        if len(c) != 6 or not c.isdigit():
            continue
        for field in ("em", "csrc"):
            val = v.get(field)
            if not isinstance(val, str) or not val.strip():
                continue
            parts = [p.strip() for p in val.split("-") if p.strip()]
            for d in range(1, min(depth, len(parts)) + 1):
                groups.setdefault("-".join(parts[:d]), set()).add(c)
    return groups


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--depth", type=int, default=DEPTH)
    args = ap.parse_args()

    if not POOL.exists():
        print(f"industry: \u7f3a {POOL}\uff0c\u9898\u6750\u4fa7\u65e0\u6570\u636e", file=sys.stderr)
        return 3
    if not IND.exists():
        print(f"industry: \u7f3a {IND}\uff0c\u884c\u4e1a\u4fa7\u65e0\u6570\u636e", file=sys.stderr)
        return 3

    pool = json.loads(POOL.read_text(encoding="utf-8"))
    themes = btc.theme_members(pool)
    ind = json.loads(IND.read_text(encoding="utf-8"))
    groups = industry_groups(ind, args.depth)
    print(
        f"industry: \u884c\u4e1a\u540d {len(groups)} \u4e2a\uff0c\u9898\u6750 {len(themes)} \u4e2a",
        file=sys.stderr,
    )
    if not groups:
        print("industry: \u884c\u4e1a\u7d22\u5f15\u662f\u7a7a\u7684\uff0c\u4e0d\u51fa\u8868\u3002", file=sys.stderr)
        return 3
    if not themes:
        print("industry: \u9898\u6750\u4fa7\u65e0\u6570\u636e\uff0c\u4e0d\u51fa\u8868\u3002", file=sys.stderr)
        return 3

    pairs = btc.rank_pairs(themes, groups, top=0)
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in pairs:
        grouped.setdefault(row["concept"], []).append(row)
    by_industry = {
        name: sorted(rows, key=lambda x: (-x["share"], -x["hit"]))[:TOP_PER_INDUSTRY]
        for name, rows in grouped.items()
    }
    tz = timezone(timedelta(hours=8))
    doc = {
        "built_at": datetime.now(tz).isoformat(timespec="seconds"),
        "method": "co-occurrence",
        "note": "\u4e1c\u8d22\u884c\u4e1a\u4e0e\u8fde\u677f\u7f51\u9898\u6750\u662f\u4e24\u5957\u547d\u540d\u3002hit=\u91cd\u5408\u80a1\u7968\u6570\uff0cshare=\u5360\u9898\u6750\u6210\u5458\u6bd4\uff0crev_share=\u5360\u8be5\u884c\u4e1a\u6210\u5458\u6bd4\u3002\u4e00\u7ea7\u884c\u4e1a\u6210\u5458\u591a\uff0crev_share \u5929\u7136\u504f\u4f4e\uff0c\u770b share \u4e0e rev_share \u7ec4\u5408\u3002",
        "scope": {
            "industries": len(groups),
            "themes": len(themes),
            "mapped_industries": len(by_industry),
        },
        "sources": {"theme": str(POOL), "industry": str(IND)},
        "thresholds": {"min_hit": btc.MIN_HIT, "min_share": btc.MIN_SHARE, "depth": args.depth},
        "pair_count": len(pairs),
        "by_industry": by_industry,
        "pairs": pairs,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"industry: {len(pairs)} \u5bf9\uff0c{len(by_industry)} \u4e2a\u884c\u4e1a\u540d\u6709\u6620\u5c04 \u2192 {out}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
