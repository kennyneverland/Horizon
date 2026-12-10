#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按同花顺概念名补成分表，合并进 data/ths_concept_members.json。

    uv run --with thsdk python scripts/build_ths_members.py 人形机器人
    uv run --with thsdk python scripts/build_ths_members.py 人形机器人 --dry-run

替代原来的一次性 `_build_ths_members.py`（那个靠 iFinD 选股 CSV 手工导出，
一次只能进一个概念）。本脚本走 thsdk 板块成分股接口，可反复跑、按概念增量合并，
不覆盖已有概念块。

两处与量子科技那批数据的差异，写在这里免得以后当成 bug：

1. `desc` 留空。量子科技的 `desc` 来自 iFinD 选股 CSV 的「概念解析」列，
   thsdk 的板块成分股接口只给代码与名称，没有逐票解析原文。
   `desc` 只服务于呈现层三档标注（当前 `strength` 全空、未参与任何统计），
   留空不影响 C 口径计算。
2. 成员数是同花顺板块口径，宽窄差异极大（量子科技 117、人形机器人 507、
   机器人概念 1245）。C = m/N 对宽概念会低到 1% 以下，所以
   `ths_members.N_MAX_FOR_C` 会挡住过宽的概念，不让它走 C 口径。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT = REPO_ROOT / "data" / "ths_concept_members.json"
MARKET = {"USHA": "SH", "USZA": "SZ", "USTM": "BJ"}
PAGE = 100


def fetch(thsdk, concept: str) -> list[dict]:
    block = thsdk.resolve_block(name=concept)
    block_id = block.get("id") if isinstance(block, dict) else None
    if not block_id:
        raise SystemExit(f"未找到同花顺概念：{concept}")

    rows: list[dict] = []
    start = 0
    while True:
        df = thsdk.block_constituents(block_id, start=start, count=PAGE)
        if df is None or df.empty:
            break
        rows.extend(df.to_dict("records"))
        if len(df) < PAGE:
            break
        start += PAGE

    # 分页会重叠，按代码去重；只留 A 股（沪/深/北），剔掉混进来的基金与港美股。
    seen: set[str] = set()
    members: list[dict] = []
    for r in rows:
        code = str(r.get("code") or "").strip()
        name = str(r.get("name") or "").strip()
        suffix = MARKET.get(str(r.get("market") or "").strip())
        if not code or not suffix:
            continue
        full = f"{code}.{suffix}"
        if full in seen:
            continue
        seen.add(full)
        members.append({"code": full, "name": name, "strength": None, "desc": ""})
    print(f"{concept}: block={block_id} 原始 {len(rows)} 行 -> 去重后 {len(members)} 只")
    return members


def main() -> int:
    ap = argparse.ArgumentParser(description="补同花顺概念成分表")
    ap.add_argument("concept", help="同花顺概念名，如 人形机器人")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--fetched-at", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import thsdk  # 延迟导入：--help 时不需要装

    thsdk.auth()
    members = fetch(thsdk, args.concept)
    if not members:
        raise SystemExit("成员为空，不写入")

    out = Path(args.out)
    doc = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"schema": 1, "concepts": {}}
    concepts = doc.setdefault("concepts", {})
    old = concepts.get(args.concept) or {}
    concepts[args.concept] = {
        "ths_name": args.concept,
        "member_count": len(members),
        "members": members,
    }
    doc["source"] = doc.get("source") or "ths_ifind"
    if args.fetched_at:
        doc["fetched_at"] = args.fetched_at

    if args.dry_run:
        print(f"(--dry-run) 概念数 {len(concepts)}，未写入")
        return 0

    out.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"概念数 {len(concepts)}：{', '.join(concepts)}")
    if old:
        print(f"覆盖已有块：{args.concept}（旧 {old.get('member_count')} 只）")
    print(f"-> {out} ({out.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
