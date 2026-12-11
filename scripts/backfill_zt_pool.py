#!/usr/bin/env python3
"""\u56de\u8865\u5386\u53f2\u6da8\u505c\u6c60\u3002\n
\u6536\u76d8\u590d\u76d8\u53ea\u4f1a\u843d\u5f53\u5929\u7684\u6da8\u505c\u540d\u5355\uff0c\u8fc7\u4e86\u90a3\u5929\u5c31\u6ca1\u4e86\u3002\u4f46\u505a\u9898\u6750\u8fde\u7eed\u6027\u9700\u8981\u524d\u51e0\u5929\u7684\n\u540d\u5355\uff0c\u800c\u4e1c\u8d22\u6da8\u505c\u6c60\u63a5\u53e3\u5e26 date \u53c2\u6570\uff0c\u5386\u53f2\u53ef\u4ee5\u62c9\u3002\n
    python scripts/backfill_zt_pool.py --dates 2026-11-27 2026-11-30 2026-12-02

\u5b57\u6bb5\u6620\u5c04\u7528 src/processing/zt_pool.py\uff0c\u548c\u6536\u76d8\u590d\u76d8\u540c\u4e00\u4efd\u3002
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    # src/processing/__init__.py \u4f1a\u8fde\u5e26\u5bfc\u5165 pydantic\uff0c\u672c\u5730\u7cbe\u7b80\u73af\u5883\u6ca1\u6709\uff1b
    # \u6309\u6587\u4ef6\u76f4\u63a5\u52a0\u8f7d\uff0c\u907f\u5f00\u5305\u521d\u59cb\u5316\u3002CI \u4e0a\u6709\u4f9d\u8d56\uff0c\u884c\u4e3a\u4e00\u81f4\u3002
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


em = _load("eastmoney", "src/processing/eastmoney.py")
zt_pool = _load("zt_pool", "src/processing/zt_pool.py")


def main() -> int:
    ap = argparse.ArgumentParser(description="\u56de\u8865\u5386\u53f2\u6da8\u505c\u6c60")
    ap.add_argument("--dates", nargs="+", required=True)
    ap.add_argument("--out-dir", default=str(REPO_ROOT / "data" / "zt_pool"))
    ap.add_argument("--overwrite", action="store_true", help="\u5df2\u6709\u6587\u4ef6\u4e5f\u91cd\u5199")
    args = ap.parse_args()

    out = Path(args.out_dir)
    for date in args.dates:
        path = out / f"{date}.json"
        if path.exists() and not args.overwrite:
            print(f"{date}: \u5df2\u5b58\u5728\uff0c\u8df3\u8fc7")
            continue
        try:
            got = em.pool("ZT", date)
        except Exception as exc:  # noqa: BLE001
            print(f"{date}: \u62c9\u53d6\u5931\u8d25 {exc}", file=sys.stderr)
            continue
        rows = got.get("rows") or []
        count = int(got.get("count") or 0)
        n = zt_pool.save(rows, date, out, source="eastmoney")
        flag = "" if n == count else f"  \u26a0 \u62ff\u5230 {len(rows)} \u884c\uff0c\u5e94\u6709 {count}"
        print(f"{date}: \u6da8\u505c {count} \u53ea\uff0c\u5199\u5165 {n} \u6761{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
