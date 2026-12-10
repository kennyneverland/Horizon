# -*- coding: utf-8 -*-
"""共振判定的回验：模型说「这条线有新闻在推」，第二天到底有没有接着走。

只读、只记录，不回写任何判定，也不改阈值。理由：单日样本说明不了对错，
先攒够样本再谈调参；而且一旦回写，下一次的判断就不再是当时的判断了。

做法：对每个有模型判定的日期 T，取 T 之后第一个交易日的盘面，
看被判定共振的题材有没有接着走强、被判「不算共振」的题材有没有反而走强。

  · yes 的续强率低 → 模型把无关新闻当成了催化（误报）；
  · no 的续强率高 → 模型漏掉了真催化（漏报）。

输出 data/verify/resonance_<T>.json，并在 stdout 打一行汇总。

用法：
    python scripts/verify_resonance_judge.py --dry-run
    python scripts/verify_resonance_judge.py --min-sample 10
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.processing.theme_key import normalize_theme_name  # noqa: E402

DEFAULT_JUDGE_DIR = REPO_ROOT / "data" / "resonance_judge"
DEFAULT_HISTORY_DIR = REPO_ROOT / "data" / "market_history"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "verify"

# 「接着走强」的口径与 theme_streak 的入选口径一致：家数 ≥2 且占已归类涨停 ≥5%。
# 两边用同一把尺，回验结论才能反哺阈值。
MIN_LIMIT_UP = 2
MIN_SHARE_PCT = 5.0
AGG = {"其他", "其它", "未分类"}


def _load(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _day_facts(doc: Dict[str, Any]) -> Dict[str, Any]:
    """一份 market_history -> {归一化题材名: (家数, 占比)}，以及板块涨幅中位数。"""
    kpi = doc.get("kpi") or {}
    rows = [t for t in (kpi.get("_themes") or []) if isinstance(t, dict) and t.get("name")]
    total = sum(int(t.get("limit_up") or 0) for t in rows)
    facts: Dict[str, Any] = {}
    for t in rows:
        name = str(t["name"])
        if name in AGG:
            continue
        key = normalize_theme_name(name)
        if not key:
            continue
        count = int(t.get("limit_up") or 0)
        facts[key] = {
            "name": name,
            "limit_up": count,
            "share_pct": round(100.0 * count / total, 1) if total else 0.0,
        }
    pcts = [
        float(r["pct"])
        for r in (doc.get("strength_all") or [])
        if isinstance(r, dict) and isinstance(r.get("pct"), (int, float))
    ]
    median = sorted(pcts)[len(pcts) // 2] if pcts else None
    return {"themes": facts, "median": median, "classified": total}


def _board_rel(doc: Dict[str, Any], name: str, median: Optional[float]) -> Optional[float]:
    """板块涨幅相对当日中位数；匹配不到返回 None（不猜）。"""
    key = normalize_theme_name(name)
    best = None
    for row in doc.get("strength_all") or []:
        if not isinstance(row, dict):
            continue
        rname = str(row.get("name") or "")
        if not rname:
            continue
        if normalize_theme_name(rname) == key or rname in name or name in rname:
            if isinstance(row.get("pct"), (int, float)):
                best = float(row["pct"])
                break
    if best is None or median is None:
        return None
    return round(best - median, 2)


def verify_day(
    judge: Dict[str, Any],
    next_doc: Dict[str, Any],
    *,
    min_limit_up: int = MIN_LIMIT_UP,
    min_share_pct: float = MIN_SHARE_PCT,
) -> Dict[str, Any]:
    """单个判定日 vs 次日盘面。"""
    facts = _day_facts(next_doc)
    median = facts["median"]
    rows: List[Dict[str, Any]] = []
    for t in judge.get("themes") or []:
        name = str(t.get("name") or "")
        if not name:
            continue
        key = normalize_theme_name(name)
        nxt = facts["themes"].get(key) or {}
        count = int(nxt.get("limit_up") or 0)
        share = float(nxt.get("share_pct") or 0.0)
        rows.append(
            {
                "name": name,
                "judged": bool(t.get("resonance")),
                "direction": t.get("direction"),
                "next_limit_up": count,
                "next_share_pct": share,
                "next_board_rel": _board_rel(next_doc, name, median),
                "continued": count >= min_limit_up and share >= min_share_pct,
            }
        )

    yes = [r for r in rows if r["judged"]]
    no = [r for r in rows if not r["judged"]]
    return {
        "date": judge.get("date") or "",
        "next_date": next_doc.get("date") or "",
        "rows": rows,
        "counts": {
            "yes": len(yes),
            "yes_continued": sum(1 for r in yes if r["continued"]),
            "no": len(no),
            "no_continued": sum(1 for r in no if r["continued"]),
        },
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge-dir", default=str(DEFAULT_JUDGE_DIR))
    ap.add_argument("--history-dir", default=str(DEFAULT_HISTORY_DIR))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    ap.add_argument("--min-sample", type=int, default=10)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    judge_dir = Path(args.judge_dir)
    history_dir = Path(args.history_dir)
    if not judge_dir.is_dir():
        print(f"没有模型判定目录：{judge_dir}（还没跑过带模型的晚报）")
        return 0

    docs = {}
    for p in sorted(history_dir.glob("*.json")):
        doc = _load(p)
        if doc and doc.get("date"):
            docs[str(doc["date"])] = doc
    days = sorted(docs)

    reports: List[Dict[str, Any]] = []
    for p in sorted(judge_dir.glob("*.json")):
        judge = _load(p)
        if not judge or not judge.get("date"):
            continue
        d = str(judge["date"])
        later = [x for x in days if x > d]
        if not later:
            continue  # 判定日之后还没有盘面，明天再验
        reports.append(verify_day(judge, docs[later[0]]))

    if not reports:
        print("暂无可回验的样本：判定日之后还没有新的 market_history")
        return 0

    tot = {
        "yes": sum(r["counts"]["yes"] for r in reports),
        "yes_continued": sum(r["counts"]["yes_continued"] for r in reports),
        "no": sum(r["counts"]["no"] for r in reports),
        "no_continued": sum(r["counts"]["no_continued"] for r in reports),
    }
    summary = {
        "days": len(reports),
        "yes": tot["yes"],
        "yes_continued": tot["yes_continued"],
        "no": tot["no"],
        "no_continued": tot["no_continued"],
        "yes_hit_rate": round(100.0 * tot["yes_continued"] / tot["yes"], 1) if tot["yes"] else None,
        "no_hit_rate": round(100.0 * tot["no_continued"] / tot["no"], 1) if tot["no"] else None,
        # 样本不够时只记录、不下结论：一条线走强可能只是大盘 beta。
        "enough_sample": tot["yes"] + tot["no"] >= args.min_sample,
        "min_sample": args.min_sample,
    }
    out = {"summary": summary, "days": reports}

    print(
        f"回验 {len(reports)} 天：判共振 {tot['yes']} 条，次日续强 {tot['yes_continued']} 条"
        f"（{summary['yes_hit_rate']}%）；判不共振 {tot['no']} 条，次日反而走强 "
        f"{tot['no_continued']} 条（{summary['no_hit_rate']}%）；"
        f"enough_sample={summary['enough_sample']}"
    )
    if args.dry_run:
        return 0

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"resonance_{reports[-1]['date']}.json"
    target.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
