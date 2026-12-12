#!/usr/bin/env python3
"""\u4ece\u6da8\u505c\u540d\u5355\u81ea\u5efa\u9898\u6750\u5bb6\u6570\uff1a\u4e0d\u4f9d\u8d56 lianban \u7684\u9898\u6750\u5f52\u7c7b\u3002

\u4e3a\u4ec0\u4e48\u8981\u81ea\u5efa\uff1a2026-11-27 \u4e09\u672a\u4fe1\u5b89\u6da8\u505c\uff0c\u4f46 lianban \u7684\u9898\u6750\u699c\u5230 12-03 \u624d\u51fa\u73b0
\u300c\u6570\u5b57\u7ecf\u6d4e\u300d\u3002\u9898\u6750\u5f52\u7c7b\u662f\u522b\u4eba\u505a\u7684\uff0c\u7c92\u5ea6\u7c97\u3001\u4f1a\u6ede\u540e\u3002\n
\u8fd9\u91cc\u6362\u4e2a\u65b9\u5411\uff1a\u4ece\u5f53\u65e5\u6da8\u505c\u540d\u5355\u51fa\u53d1\uff0c\u9010\u53ea\u53d6\u5b83\u81ea\u5e26\u7684\u9898\u6750\u540d\uff0c\u518d\u6309\u9898\u6750\u540d\u805a\u5408\u3002
\u9898\u6750\u4e0d\u662f\u6211\u4eec\u9884\u5148\u5b9a\u4e49\u7684\uff0c\u800c\u662f\u5f53\u5929\u4ece\u6570\u636e\u91cc\u6d6e\u73b0\u51fa\u6765\u7684\u3002

\u4fe1\u6e90\uff082026-12-06 \u5b9e\u6d4b\u540e\u5b9a\uff09\uff1a\u4e1c\u8d22 F10 \u6838\u5fc3\u9898\u6750\u4e3a\u4e3b\uff080.64s/\u53ea\uff09\uff0c\u540c\u82b1\u987a\u8865\u6f0f\uff082.31s/\u53ea\uff09\u3002
\u7f13\u5b58\u5199 data/concept_cache.json\uff0c\u4e0d\u5199\u56de\u4e3b\u7d22\u5f15\uff1a\u4e3b\u7d22\u5f15\u5728 git \u91cc\uff0c\u6bcf\u6b21\u8dd1\u90fd\u6539\u4f1a\u9020\u51fa\u4e00\u5806\u63d0\u4ea4\u3002

    python scripts/build_theme_from_limitup.py --date 2026-12-04
    python scripts/build_theme_from_limitup.py --date 2026-12-03 --save
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT))

# src/processing/__init__.py 会连带导入 pydantic，本地精简环境没有；
# 这里按文件直接加载，避开包初始化。CI 上有依赖，行为一致。
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "concept_source", REPO_ROOT / "src" / "processing" / "concept_source.py"
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
fetch_eastmoney_raw = _mod.fetch_eastmoney_raw
fetch_primary = _mod.fetch_primary
filter_themes = _mod.filter_themes

ZT_DIR = REPO_ROOT / "data" / "zt_pool"
OUT_DIR = REPO_ROOT / "data" / "theme_from_limitup"
CACHE = REPO_ROOT / "data" / "concept_cache.json"
CST = timezone(timedelta(hours=8))


def load_cache() -> Dict[str, Any]:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_cache(cache: Dict[str, Any]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")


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
    ap.add_argument("--fetch-missing", action="store_true", help="\u7f13\u5b58\u91cc\u6ca1\u6709\u7684\u7968\u73b0\u62d3")
    ap.add_argument("--save", action="store_true", help="\u628a\u65b0\u62d3\u7684\u5199\u56de\u7f13\u5b58")
    ap.add_argument("--sleep", type=float, default=0.3)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rows = _rows(args.date)
    total = len(rows)
    cache = load_cache()

    by_theme: Dict[str, List[str]] = defaultdict(list)
    covered, fetched, failed, dirty = 0, 0, [], False

    for row in rows:
        code = str(row.get("code")).strip()
        name = str(row.get("name") or "").strip()
        themes = (cache.get(code) or {}).get("themes")
        if themes is None and args.fetch_missing:
            try:
                themes = fetch_primary(code)
            except Exception as exc:  # noqa: BLE001
                print(f"  \u73b0\u62d3\u5931\u8d25 {code} {name}: {exc}", file=sys.stderr)
                failed.append({"code": code, "name": name})
                continue
            if themes:
                cache[code] = {
                    "name": name,
                    "themes": themes,
                    "fetched_at": datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S"),
                }
                fetched += 1
                dirty = True
            time.sleep(args.sleep)
        if not themes:
            failed.append({"code": code, "name": name})
            continue
        covered += 1
        for t in filter_themes(themes):
            by_theme[t].append(name)

    if args.save and dirty:
        save_cache(cache)
        print("\u7f13\u5b58\u5df2\u5199\u56de %s" % CACHE.name)

    themes_out = [
        {"name": t, "count": len(v), "stocks": v}
        for t, v in by_theme.items()
    ]
    themes_out.sort(key=lambda x: (-x["count"], x["name"]))

    doc = {
        "date": args.date,
        "source": "zt_pool \u6da8\u505c\u540d\u5355 + \u4e1c\u8d22 F10 \u6838\u5fc3\u9898\u6750",
        "counts": {
            "limit_up": total,
            "covered": covered,
            "fetched": fetched,
            "failed": len(failed),
            "themes": len(themes_out),
        },
        "failed": failed[:50],
        "themes": themes_out,
    }

    print("%s: \u6da8\u505c %d \u53ea\uff0c\u9898\u6750\u8986\u76d6 %d\uff08\u73b0\u62d3 %d\uff09\uff0c\u5931\u8d25 %d\uff0c\u9898\u6750 %d \u4e2a"
          % (args.date, total, covered, fetched, len(failed), len(themes_out)))
    for t in themes_out[:12]:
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
