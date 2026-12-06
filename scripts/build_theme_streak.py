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
        print(
            "  %-16s %d 天  最新 %d 家/%.1f%%  峰值 %.1f%%"
            % (
                row["name"],
                row["days"],
                row["latest_limit_up"],
                row["latest_share_pct"],
                row["peak_share_pct"],
            )
        )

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
