#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""次日盘面校验：昨天的题材名单，今天的涨停池里兑现了几家。

算在 `src/processing/theme_next_day.py`，本脚本只管取名单、打印、落盘。

三种名单来源（三选一）：

    # 1. 早报被闸门拦掉的条目（12-14 起的正式入口）
    python scripts/check_theme_next_day.py --from-analysis 20261214 --next 2026-12-15

    # 2. 指定题材名
    python scripts/check_theme_next_day.py --themes 量子科技,旅游 --next 2026-12-15

    # 3. 用某日 lianban 归类题材做链路自测（不代表闸门效果）
    python scripts/check_theme_next_day.py --from-history 2026-12-10 --next 2026-12-11

`--prev` 不传时自动取 `data/zt_pool` 里早于 `--next` 的最近一天。
加 `--dump` 落盘 `data/theme_next_day/<next>.json`。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.processing import theme_next_day as tnd  # noqa: E402

ZT_DIR = REPO_ROOT / "data" / "zt_pool"
HISTORY_DIR = REPO_ROOT / "data" / "market_history"
ANALYSIS_DIR = REPO_ROOT / "data" / "analysis"


def _history_themes(day: str) -> list:
    path = HISTORY_DIR / f"{day}.json"
    if not path.exists():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [str(t.get("name") or "") for t in (doc.get("kpi") or {}).get("_themes") or []]


def _prev_day(next_day: str) -> str:
    """zt_pool 里早于 next_day 的最近一天；没有就返回空串（差值为空，不补 0）。"""
    days = sorted(p.stem for p in ZT_DIR.glob("*.json") if p.stem < next_day)
    return days[-1] if days else ""


def main() -> int:
    ap = argparse.ArgumentParser(description="题材次日盘面校验")
    ap.add_argument("--next", required=True, help="兑现日 YYYY-MM-DD（涨停池日期）")
    ap.add_argument("--prev", default="", help="对照日，缺省自动取涨停池里前一天")
    ap.add_argument("--themes", default="", help="题材名，逗号分隔")
    ap.add_argument("--from-history", default="", help="取该日 lianban 归类题材当名单")
    ap.add_argument("--from-analysis", default="", help="取该日早报被拦条目的题材")
    ap.add_argument("--dump", action="store_true", help="落盘 data/theme_next_day/")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    args = ap.parse_args()

    sources = [bool(args.themes), bool(args.from_history), bool(args.from_analysis)]
    if sum(sources) != 1:
        print("题材来源必须三选一：--themes / --from-history / --from-analysis")
        return 2

    if args.themes:
        themes = [t.strip() for t in args.themes.split(",") if t.strip()]
    elif args.from_history:
        themes = _history_themes(args.from_history)
    else:
        themes = tnd.gated_themes(ANALYSIS_DIR / f"{args.from_analysis}.jsonl")
        if not themes:
            print(
                f"{args.from_analysis} 没有「被拦且挂题材」的条目："
                "要么闸门还没上线（12-14 起才有 gated 字段），要么当天一条都没拦。"
            )
            return 1

    prev = args.prev or (args.from_history if args.from_history else _prev_day(args.next))
    result = tnd.check_themes(
        themes,
        args.next,
        prev_date=prev or None,
        zt_dir=ZT_DIR,
        pool_path=REPO_ROOT / "data" / "theme_pool" / "pool.json",
        map_path=REPO_ROOT / "data" / "ths_theme_map.json",
        members_path=REPO_ROOT / "data" / "ths_concept_members.json",
    )

    if args.dump:
        path = tnd.dump(args.next, result, REPO_ROOT / "data" / "theme_next_day")
        if path:
            print(f"已落盘 {path.relative_to(REPO_ROOT)}")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0

    d = result["distribution"]
    print(
        f"{prev or '(无对照日)'} -> {args.next}  题材 {result['themes']}  "
        f"涨停 {result['prev_market_total']}->{result['market_total']}  "
        f"放大 {d['amplified']} / 未放大 {d['flat']} / 不参与 {d['absent']}"
    )
    head = (f"{'题材':<20}{'tier':<13}{'来源':<11}{'板块成员':>8}"
            f"{'lianban':>8}{'比值':>7}{'次日':>5}{'前日':>5}{'差':>4}  判定")
    print(head)
    print("-" * 96)
    for r in result["rows"]:
        lb = r["lianban_members"]
        ratio = r["ratio"]
        prev_m = r["prev_limit_up"]
        delta = r["delta"]
        print(
            f"{r['theme']:<20}{r['tier']:<13}{r['source']:<11}"
            f"{r['board_members']:>8}{lb if lb is not None else '-':>8}"
            f"{ratio if ratio is not None else '-':>7}"
            f"{r['next_limit_up']:>5}{prev_m if prev_m is not None else '-':>5}"
            f"{delta if delta is not None else '-':>4}  {r['verdict_label']}"
        )
    if result["warnings"]:
        print(f"\n需留意 {len(result['warnings'])} 条：")
        for w in result["warnings"]:
            print("  - " + w)
    print(
        "\n口径：板块成员数＝同花顺概念成分（回退题材池时为池成员数）；"
        "lianban 家数＝题材池成员数；比值＝两者相除，同源时留空。"
        "次日/前日家数＝同一批成员分别与两日涨停池求交，可跨日比较。"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
