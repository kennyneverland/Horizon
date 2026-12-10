# -*- coding: utf-8 -*-
"""回放：同花顺概念成员 vs 当日涨停，按共振口径 v2 判定并看形状。

只读，不写任何 data 产物（除非 --write）。
输出三套口径：
  m  同花顺概念当日涨停家数
  C  概念内涨停率 = m / 成分股数（主判据，分母固定）
  A  占全市场涨停 = m / 当日全市场涨停（仅 M >= 60 时可比）
以及 v2 判定档位，和东财 F10 同名题材家数作对照（该日无文件记「无数据」，
不得当作 0 家，否则会把数据缺口误读成"东财没挂这个题材"）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from src.processing.ths_members import (  # noqa: E402
    concept_stats,
    judge,
    limit_up_code_set,
    load_members,
    load_theme_map,
    resolve_concept,
)

sys.stdout.reconfigure(encoding="utf-8")

ZT_DIR = Path("data/zt_pool")
THEME_DIR = Path("data/theme_from_limitup")

LEVEL_CN = {"resonance": "共振", "watch": "观察", "none": "不共振"}


def load_json(p: Path):
    if not p.exists():
        return None
    with p.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def eastmoney_theme(date: str, theme_name: str):
    """返回 (count, stocks, has_data)。has_data=False 表示该日无题材文件。"""
    doc = load_json(THEME_DIR / f"{date}.json")
    if not doc:
        return 0, [], False
    for t in doc.get("themes") or []:
        if t.get("name") == theme_name:
            return int(t.get("count") or 0), list(t.get("stocks") or []), True
    return 0, [], True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="量子科技", help="lianban/东财题材名")
    ap.add_argument("--write", default="", help="把回放结果写到该路径")
    args = ap.parse_args()

    members_doc = load_members()
    theme_map = load_theme_map()
    concept = resolve_concept(args.theme, theme_map)
    if not concept:
        print(f"[跳过] 题材 {args.theme} 未在同花顺概念映射表中")
        return 0

    dates = sorted(p.stem for p in ZT_DIR.glob("*.json"))
    out = []
    n_members = members_doc["concepts"][concept]["member_count"]
    print(f"题材 {args.theme} -> 同花顺概念 {concept}（成员 {n_members} 只）")
    print(f"{'日期':<12}{'全市场':>6}{'m':>4}{'C':>8}{'A':>8}{'判定':>7}{'东财':>7}")

    for date in dates:
        zt = load_json(ZT_DIR / f"{date}.json")
        if not zt:
            continue
        rows = zt.get("rows") or []
        codes = limit_up_code_set(rows)
        if not codes:
            continue
        st = concept_stats(concept, members_doc, codes)
        verdict = judge(st)
        em_count, em_stocks, has_data = eastmoney_theme(date, args.theme)
        total = len(codes)
        a_cell = f"{st['market_share']*100:.2f}%" + ("" if st["market_share_comparable"] else "*")

        print(
            f"{date:<12}{total:>6}{st['matched']:>4}"
            f"{st['in_concept_rate']*100:>7.2f}%{a_cell:>8}"
            f"{LEVEL_CN[verdict['level']]:>7}"
            f"{(str(em_count) if has_data else '无数据'):>7}"
        )

        em_names = set(em_stocks)
        ths_names = set(st["matched_names"])
        out.append({
            "date": date,
            "market_total": total,
            "ths": st,
            "verdict": verdict,
            "eastmoney": {"count": em_count, "has_data": has_data, "stocks": sorted(em_names)},
            "ths_only": sorted(ths_names - em_names) if has_data else [],
            "eastmoney_only": sorted(em_names - ths_names) if has_data else [],
        })

    print("\n* 表示当日全市场涨停 < 60，A 口径分母偏小，仅作参考不参与判定")
    print("\n判定依据：")
    for rec in out:
        print(f"  {rec['date']} {LEVEL_CN[rec['verdict']['level']]:<4} {rec['verdict']['reason']}")

    if args.write:
        Path(args.write).parent.mkdir(parents=True, exist_ok=True)
        with open(args.write, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"\n写入 {args.write}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
