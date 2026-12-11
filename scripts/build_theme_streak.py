#!/usr/bin/env python3
"""题材连续强度表：薄封装，算在 src/processing/theme_streak.py。

    python scripts/build_theme_streak.py --dry-run
    python scripts/build_theme_streak.py --window 10

输出 data/theme_streak.json。只读 market_history，不改任何已有文件。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.processing import ths_members  # noqa: E402
from src.processing.theme_streak import (  # noqa: E402
    DEFAULT_MIN_DAYS,
    DEFAULT_MIN_LIMIT_UP,
    DEFAULT_MIN_SHARE_PCT,
    DEFAULT_WINDOW,
    compute_streaks,
    load_history,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="题材连续强度")
    ap.add_argument("--history-dir", default=str(REPO_ROOT / "data" / "market_history"))
    ap.add_argument("--out", default=str(REPO_ROOT / "data" / "theme_streak.json"))
    ap.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    ap.add_argument("--min-days", type=int, default=DEFAULT_MIN_DAYS)
    ap.add_argument("--min-limit-up", type=int, default=DEFAULT_MIN_LIMIT_UP)
    ap.add_argument("--min-share-pct", type=float, default=DEFAULT_MIN_SHARE_PCT)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    docs = load_history(args.history_dir, window=args.window)
    if not docs:
        print("market_history 为空，不生成", file=sys.stderr)
        return 1

    result = compute_streaks(
        docs,
        window=args.window,
        min_days=args.min_days,
        min_limit_up=args.min_limit_up,
        min_share_pct=args.min_share_pct,
        members_doc=ths_members.load_members(),
        theme_map=ths_members.load_theme_map(),
        limit_up_pools=ths_members.load_limit_up_pools(REPO_ROOT / "data" / "zt_pool"),
        dedupe_map=ths_members.load_dedupe(),
        concept_merge=ths_members.load_concept_merge(),
    )

    print(
        "%s: 可用 %d 天（窗口 %d），连续≥%d 天的题材 %d 个，enough_history=%s"
        % (
            result["date"],
            result["days_available"],
            result["window"],
            args.min_days,
            len(result["streaks"]),
            result["enough_history"],
        )
    )
    for row in result["streaks"]:
        rate = row.get("latest_in_concept_rate")
        if row.get("caliber") == "concept":
            head = "  概念 %-10s 成员%3d 只  m=%2d  C=%5.2f%%  A=%5.2f%%  连%d天  %s" % (
                row["name"],
                row.get("concept_members") or 0,
                row["latest_limit_up"],
                rate or 0.0,
                row["latest_share_pct"],
                row["days"],
                row.get("level"),
            )
        else:
            head = "  行业 %-10s 涨停%2d 家  占比%5.1f%%  连%d天  %s" % (
                row["name"],
                row["latest_limit_up"],
                row["latest_share_pct"],
                row["days"],
                row.get("level"),
            )
        print(head)

    if args.dry_run:
        print("(--dry-run，未写入)")
        return 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("-> %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
