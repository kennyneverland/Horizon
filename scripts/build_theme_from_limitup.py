#!/usr/bin/env python3
"""\u4ece\u6da8\u505c\u540d\u5355\u81ea\u5efa\u9898\u6750\u5bb6\u6570\uff1a\u4e0d\u4f9d\u8d56 lianban \u7684\u9898\u6750\u5f52\u7c7b\u3002

\u4e3a\u4ec0\u4e48\u8981\u81ea\u5efa\uff1a2026-11-27 \u4e09\u672a\u4fe1\u5b89\u6da8\u505c\uff0c\u4f46 lianban \u7684\u9898\u6750\u699c\u5230
12-03 \u624d\u51fa\u73b0\u300c\u6570\u5b57\u7ecf\u6d4e\u300d\u3002\u9898\u6750\u5f52\u7c7b\u662f\u522b\u4eba\u505a\u7684\uff0c\u7c92\u5ea6\u7c97\u3001\u4f1a\u6ede\u540e\u3002
\n\u8fd9\u91cc\u6362\u4e2a\u65b9\u5411\uff1a\u4ece\u5f53\u65e5\u6da8\u505c\u540d\u5355\u51fa\u53d1\uff0c\u9010\u53ea\u53d6\u5b83\u81ea\u5e26\u7684\u6982\u5ff5\u6807\u7b7e\n\uff08\u540c\u82b1\u987a F10\uff0c\u5df2\u6709\u7d22\u5f15\uff0c\u7f3a\u7684\u73b0\u62d3\uff09\uff0c\u518d\u6309\u6982\u5ff5\u540d\u805a\u5408\u3002\u9898\u6750\u4e0d\u662f\u6211\u4eec
\u9884\u5148\u5b9a\u4e49\u7684\uff0c\u800c\u662f\u5f53\u5929\u4ece\u6570\u636e\u91cc\u6d6e\u73b0\u51fa\u6765\u7684\u3002

\u5b9a\u4f4d\u662f\u6e10\u8fdb\u7684\uff0c\u4e09\u5c42\uff1a
  L1 \u6cdb\u6982\u5ff5\uff08\u6570\u636e\u5b89\u5168\u3001\u4fe1\u521b\uff09\u2014\u2014\u53ea\u77e5\u9053\u662f\u4e2a\u4ec0\u4e48\u5927\u7c7b
  L2 \u9898\u6750\u7ea7\uff08\u91cf\u5b50\u79d1\u6280\uff09\u2014\u2014\u80fd\u8bf4\u51fa\u540d\u5b57\u5c31\u7b97\u6210\u529f
  L3 \u7ec6\u5206\uff08\u6297\u91cf\u5b50\u5bc6\u7801\uff09\u2014\u2014\u9760\u6982\u5ff5\u89e3\u6790\u539f\u6587\u91cc\u7684\u5177\u4f53\u8868\u8ff0
\u672c\u811a\u672c\u53ea\u505a\u805a\u5408\u4e0e\u8ba1\u6570\uff0c\u4e0d\u81ea\u4f5c\u806a\u660e\u5730\u5f3a\u884c\u5206\u7ea7\uff1a\u6bcf\u4e2a\u6982\u5ff5\u90fd\u5e26\u4e0a\u5b83\u7684\u6765\u6e90\u4e2a\u80a1\u4e0e\u7406\u7531\u7247\u6bb5\uff0c
\u5206\u7ea7\u7559\u7ed9\u4e0b\u6e38\uff08\u4eba\u6216\u6a21\u578b\uff09\u53bb\u770b\u539f\u6587\u3002

    python scripts/build_theme_from_limitup.py --date 2026-12-04 --dry-run
    python scripts/build_theme_from_limitup.py --date 2026-12-04 --fetch-missing
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO_ROOT / "scripts"))

import stock_concepts as sc  # noqa: E402

ZT_DIR = REPO_ROOT / "data" / "zt_pool"
OUT_DIR = REPO_ROOT / "data" / "theme_from_limitup"


def _rows(date: str) -> List[Dict[str, Any]]:
    path = ZT_DIR / f"{date}.json"
    if not path.exists():
        raise SystemExit(f"zt_pool \u7f3a\u5f53\u5929\u6587\u4ef6\uff1a{path}")
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [r for r in (doc.get("rows") or []) if isinstance(r, dict) and r.get("code")]


def main() -> int:
    ap = argparse.ArgumentParser(description="\u4ece\u6da8\u505c\u540d\u5355\u81ea\u5efa\u9898\u6750\u5bb6\u6570")
    ap.add_argument("--date", required=True)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--fetch-missing", action="store_true",
                    help="\u7d22\u5f15\u91cc\u6ca1\u6709\u7684\u7968\u73b0\u62d3\uff08\u9650\u901f\uff09")
    ap.add_argument("--sleep", type=float, default=2.3)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rows = _rows(args.date)
    total = len(rows)
    index = sc.load_index()
    stocks = index.get("stocks") or {}

    by_theme: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"stocks": [], "reasons": []})
    covered, fetched, missing = 0, 0, []

    for row in rows:
        code = str(row.get("code")).strip()
        name = str(row.get("name") or "").strip()
        entry = stocks.get(code)
        if entry is None and args.fetch_missing:
            try:
                got_name, concepts = sc.fetch_stock(code)
                entry = {"name": got_name or name, "concepts": concepts}
                stocks[code] = entry
                fetched += 1
                time.sleep(args.sleep)
            except Exception as exc:  # noqa: BLE001 - \u5355\u53ea\u62d3\u4e0d\u5230\u4e0d\u5f71\u54cd\u6574\u5f20\u8868
                print(f"  \u73b0\u62d3\u5931\u8d25 {code} {name}: {exc}", file=sys.stderr)
                entry = None
        if entry is None:
            missing.append({"code": code, "name": name})
            continue
        covered += 1
        for item in entry.get("concepts") or []:
            if not isinstance(item, (list, tuple)) or not item:
                continue
            theme = str(item[0] or "").strip()
            if not theme:
                continue
            reason = str(item[2] or "").strip() if len(item) > 2 else ""
            slot = by_theme[theme]
            slot["stocks"].append(name)
            if reason:
                slot["reasons"].append(reason)

    themes = [
        {
            "name": t,
            "count": len(v["stocks"]),
            "stocks": v["stocks"],
            "reason_sample": v["reasons"][0][:160] if v["reasons"] else "",
        }
        for t, v in by_theme.items()
    ]
    themes.sort(key=lambda x: (-x["count"], x["name"]))

    doc = {
        "date": args.date,
        "source": "zt_pool \u6da8\u505c\u540d\u5355 + \u540c\u82b1\u987a\u4e2a\u80a1\u6982\u5ff5",
        "counts": {
            "limit_up": total,
            "covered": covered,
            "fetched": fetched,
            "missing": len(missing),
            "themes": len(themes),
        },
        "missing": missing[:50],
        "themes": themes,
    }

    print("%s: \u6da8\u505c %d \u53ea\uff0c\u6982\u5ff5\u8986\u76d6 %d\uff08\u73b0\u62d3 %d\uff09\uff0c\u7f3a %d\uff0c\u9898\u6750 %d \u4e2a"
          % (args.date, total, covered, fetched, len(missing), len(themes)))
    for t in themes[:15]:
        print("  %-16s %d  %s" % (t["name"], t["count"], "\u3001".join(t["stocks"][:4])))

    if args.dry_run:
        print("(--dry-run\uff0c\u672a\u5199\u5165)")
        return 0

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.date}.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("-> %s" % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
