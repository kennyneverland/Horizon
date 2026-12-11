#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓同花顺概念/行业热榜，落盘并对照成员表列出缺口。

    uv run python scripts/fetch_ths_hot_list.py
    uv run python scripts/fetch_ths_hot_list.py --dry-run
    uv run python scripts/fetch_ths_hot_list.py --top 20

只读成员表，不写成员表。要补某个概念走：
    uv run --with thsdk python scripts/build_ths_members.py 乳业
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.processing import ths_hot_list as hl  # noqa: E402
from src.processing import ths_members as tm  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="抓同花顺热榜并对照成员表")
    ap.add_argument("--top", type=int, default=10, help="对照前 N 名，默认 10")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不落盘")
    ap.add_argument("--out", default="", help="指定落盘路径")
    args = ap.parse_args()

    concept = hl.fetch_hot_list("concept")
    industry = hl.fetch_hot_list("industry")
    snap = hl.build_snapshot(concept, industry)
    print(f"抓取 {snap['fetched_at']}  概念 {len(concept)} 条  行业 {len(industry)} 条")

    for kind in hl.HOT_TYPES:
        print(f"\n── {kind} 前 {args.top} ──")
        for r in (snap.get(kind) or [])[: args.top]:
            print(
                "  %2s %-16s %-13s %-6s 涨幅%7.2f 热度%-10s 涨停%s"
                % (
                    r.get("order"),
                    r.get("name"),
                    r.get("hot_tag") or "（首次）",
                    r.get("presence"),
                    r.get("change_pct") if r.get("change_pct") is not None else 0.0,
                    r.get("heat"),
                    r.get("limit_up_count"),
                )
            )

    members = tm.load_members()
    print("\n── 概念榜与成员表比对 ──")
    for kind in hl.HOT_TYPES:
        cmp = hl.compare_with_members(snap, members, kind=kind, top_n=args.top)
        print(
            f"{kind}: 已覆盖 {cmp['covered_n']} / 缺 {cmp['missing_n']}"
        )
        for r in cmp["covered"]:
            print(f"  有 {r['name']}（{r.get('member_count')} 只）")
        for r in cmp["missing"]:
            print(f"  缺 {r['name']}  order={r.get('order')}  {r.get('hot_tag') or '首次'}")

    if args.dry_run:
        print("\n(--dry-run) 未落盘")
        return 0

    out = hl.save_snapshot(snap, Path(args.out) if args.out else None)
    print(f"\n-> {out} ({out.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
