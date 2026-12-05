#!/usr/bin/env python3
"""\u8fde\u677f\u7f51\u9898\u6750 \u2194 \u540c\u82b1\u987a\u6982\u5ff5\u7684\u5bf9\u7167\u8868\uff1a\u53ea\u7edf\u8ba1\u540c\u4e00\u53ea\u7968\u5728\u4e24\u8fb9\u91cd\u590d\u51fa\u73b0\u7684\u6b21\u6570\u3002

\u4e3a\u4ec0\u4e48\u4e0d\u624b\u5199\u6620\u5c04\uff1a\u677f\u5757\u540d\u4e0e\u9898\u6750\u540d\u7ecf\u5e38\u4e0d\u662f\u540c\u4e00\u4e2a\u8bcd\uff082026-12-02 \u628a\u300c\u7535\u5b50\u4fe1\u606f\u51c0\u6d41\u5165 188 \u4ebf\u300d
\u5f53\u6210\u300c\u534e\u4e3a\u6982\u5ff5\u300d\u7684\u8d44\u91d1\u8bc1\u636e\uff09\uff0c\u4f46\u4eba\u5de5\u7f16\u4e00\u4efd\u6620\u5c04\u8868\u4f1a\u5f88\u5feb\u8fc7\u65f6\u3002\u7528\u6210\u5458\u5171\u73b0
\u7b97\u51fa\u6765\u7684\u5bf9\uff0c\u6bcf\u4e00\u6761\u90fd\u80fd\u56de\u5230\u5177\u4f53\u80a1\u7968\u4ee3\u7801\uff0c\u8bfb\u8005\u53ef\u4ee5\u81ea\u5df1\u9a8c\u3002

\u4e24\u4e2a\u8f93\u5165\uff1a
  data/theme_pool/pool.json         \u8fde\u677f\u7f51\u9898\u6750 \u2192 \u6210\u5458\u4ee3\u7801\uff08scripts/build_theme_pool.py \u6293\uff09
  data/stock_concepts.json.gz.b64   \u4ee3\u7801 \u2192 \u540c\u82b1\u987a\u6982\u5ff5\uff08post_market.py --save-concepts \u843d\u76d8\uff09

\u4efb\u4e00\u8fb9\u7f3a\u5931\u5c31\u4e0d\u51fa\u8868\uff0c\u53ea\u8f93\u51fa\u7f3a\u4ec0\u4e48\uff0c\u4e0d\u62ff\u7a7a\u6570\u636e\u51d1\u4e00\u5f20\u7a7a\u8868\u3002

    python scripts/build_theme_crosswalk.py                 # \u5168\u91cf\u9898\u6750\uff0c\u53d6\u524d 200 \u5bf9
    python scripts/build_theme_crosswalk.py --themes \u5c0f\u7c73\u6982\u5ff5,\u65b0\u6750\u6599
    python scripts/build_theme_crosswalk.py --payload payload.json  # \u6ca1\u6709\u7d22\u5f15\u65f6\u4ece\u4e00\u6b21\u8dd1\u6570\u7684 payload \u8bfb
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stock_concepts as sc  # noqa: E402

POOL = Path("data/theme_pool/pool.json")
OUT = Path("data/theme_crosswalk.json")
MIN_HIT = 3
MIN_SHARE = 0.10
TOP = 0  # 0 = 不截；pairs 不截、信息不丢、阈值可回测（见 PROGRESS 15 节）
SAMPLE = 5


def theme_members(pool: Dict[str, Any], only: Iterable[str] = ()) -> Dict[str, Set[str]]:
    """\u9898\u6750 \u2192 \u6210\u5458\u4ee3\u7801\u96c6\u3002\u6ca1\u4ee3\u7801\u7684\u6210\u5458\u8df3\u8fc7\uff1a\u5b83\u4eec\u53c2\u4e0e\u4e0d\u4e86\u5171\u73b0\u3002"""
    keep = {x.strip() for x in only if x.strip()}
    out: Dict[str, Set[str]] = {}
    for name, entry in (pool.get("themes") or {}).items():
        if keep and name not in keep:
            continue
        codes = {str(m.get("code")) for m in (entry or {}).get("members") or [] if m.get("code")}
        if codes:
            out[name] = codes
    return out


def concept_codes(index: Dict[str, Any]) -> Dict[str, Set[str]]:
    """\u540c\u82b1\u987a\u6982\u5ff5 \u2192 \u4ee3\u7801\u96c6\u3002\u7d22\u5f15\u662f code \u2192 {name, concepts} \u7684\u5f62\u5f0f\u3002"""
    out: Dict[str, Set[str]] = {}
    for code, hit in (index or {}).items():
        if not str(code).isdigit() or not isinstance(hit, dict):
            continue
        for concept in hit.get("concepts") or []:
            name = concept if isinstance(concept, str) else str((concept or [""])[0])
            name = name.strip()
            if name:
                out.setdefault(name, set()).add(str(code))
    return out


def rank_pairs(
    themes: Dict[str, Set[str]],
    concepts: Dict[str, Set[str]],
    min_hit: int = MIN_HIT,
    min_share: float = MIN_SHARE,
    top: int = TOP,
) -> List[Dict[str, Any]]:
    """\u9010\u5bf9\u7b97\u5171\u73b0\uff0c\u53cc\u5411\u5360\u6bd4\u90fd\u7559\u7740\uff1a\u53ea\u7ed9\u4e00\u4e2a\u65b9\u5411\uff0c\u6a21\u578b\u4f1a\u628a\u5bbd\u6cdb\u6982\u5ff5\u5f53\u6210\u4e13\u5c5e\u5bf9\u5e94\u3002"""
    pairs: List[Dict[str, Any]] = []
    for theme, members in themes.items():
        if len(members) < min_hit:
            continue
        for concept, codes in concepts.items():
            hit = members & codes
            if len(hit) < min_hit:
                continue
            share = len(hit) / len(members)
            if share < min_share:
                continue
            pairs.append(
                {
                    "theme": theme,
                    "concept": concept,
                    "hit": len(hit),
                    "share": round(share, 3),
                    "rev_share": round(len(hit) / len(codes), 3),
                    "members": len(members),
                    "concept_members": len(codes),
                    "sample": sorted(hit)[:SAMPLE],
                }
            )
    pairs.sort(key=lambda x: (-x["hit"], -x["share"], x["theme"], x["concept"]))
    return pairs[:top] if top else pairs


def load_concept_index(payload_path: str) -> Dict[str, Any]:
    """取到 code → {name, concepts}。

    随仓库的索引是 {meta, stocks}，payload 是 {concepts}，两种外壳都要能读，
    否则把外壳当成股票表，会算出一张空表。
    """
    doc = (
        json.loads(Path(payload_path).read_text(encoding="utf-8"))
        if payload_path
        else sc.load_index()
    )
    if not isinstance(doc, dict):
        return {}
    return doc.get("stocks") or doc.get("concepts") or doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--themes", default="", help="\u9017\u53f7\u5206\u9694\uff0c\u53ea\u7b97\u8fd9\u51e0\u4e2a\u9898\u6750")
    ap.add_argument("--payload", default="", help="\u4ece\u4e00\u6b21\u8dd1\u6570\u7684 payload.json \u8bfb concepts")
    ap.add_argument("--top", type=int, default=TOP)
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    if not POOL.exists():
        print(f"crosswalk: \u7f3a {POOL}\uff0c\u9898\u6750\u4fa7\u65e0\u6570\u636e", file=sys.stderr)
        return 2
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    themes = theme_members(pool, args.themes.split(","))
    index = load_concept_index(args.payload)
    concepts = concept_codes(index)
    print(f"crosswalk: \u9898\u6750 {len(themes)} \u4e2a\uff0c\u6982\u5ff5 {len(concepts)} \u4e2a\uff0c\u80a1\u7968 {len(index)} \u53ea", file=sys.stderr)
    if not concepts:
        print(
            "crosswalk: \u540c\u82b1\u987a\u6982\u5ff5\u7d22\u5f15\u662f\u7a7a\u7684\uff0c\u4e0d\u51fa\u8868\u3002"
            "\u5148\u8dd1\u4e00\u6b21\u5e26 --save-concepts \u7684 post_market.py\uff0c\u6216\u7528 --payload \u6307\u5411\u4e00\u4efd\u8dd1\u6570\u7ed3\u679c",
            file=sys.stderr,
        )
        return 3

    all_pairs = rank_pairs(themes, concepts, top=0)
    pairs = all_pairs[: args.top] if args.top else all_pairs
    # by_theme 按 share 排：模型要的是「这条题材最像哪个板块」，不是全市场最多的那个宽泛标签。
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in all_pairs:
        grouped.setdefault(row["theme"], []).append(row)
    by_theme = {
        t: sorted(rows, key=lambda x: (-x["share"], -x["hit"]))[:10]
        for t, rows in grouped.items()
    }
    tz = timezone(timedelta(hours=8))
    doc = {
        "built_at": datetime.now(tz).isoformat(timespec="seconds"),
        "method": "co-occurrence",
        "note": "同花顺概念与连板网题材是两套命名，同一件事常叫两个名字。hit=重合股票数，share=占题材成员比，rev_share=占该概念成分比。rev_share 低的（专精特新、国企改革这类）是宽泛标签，只说明沾边，不能当赛道归属。",
        "scope": {
            "themes": sorted(themes),
            "concept_source": "同花顺个股概念页",
            "stocks": len(index),
        },
        "sources": {
            "theme": str(POOL),
            "concept": args.payload or "data/stock_concepts.json.gz.b64",
        },
        "thresholds": {"min_hit": MIN_HIT, "min_share": MIN_SHARE, "top": args.top},
        "pair_count": len(all_pairs),
        "by_theme": by_theme,
        "pairs": pairs,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"crosswalk: {len(pairs)} \u5bf9 \u2192 {out}", file=sys.stderr)
    for row in pairs[:10]:
        print(
            f"  {row['theme']} \u2194 {row['concept']}  hit={row['hit']} share={row['share']} rev={row['rev_share']}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
