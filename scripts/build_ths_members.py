#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按同花顺概念名补成分表，合并进 data/ths_concept_members.json。

    uv run --with thsdk python scripts/build_ths_members.py 人形机器人
    uv run --with thsdk python scripts/build_ths_members.py 人形机器人 --dry-run
    uv run --with thsdk python scripts/build_ths_members.py 白酒 --block-id 48259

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
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT = REPO_ROOT / "data" / "ths_concept_members.json"
MARKET = {"USHA": "SH", "USZA": "SZ", "USTM": "BJ"}
PAGE = 100


def _norm_row(item) -> tuple[str, str, str]:
    """thsdk 2.0.2 返回 DataFrame、2.0.3 返回 SecuritiesResult(securities=[SecurityCandidate])，
    两种都把 code/name/market 摊平成 (6 位代码, 名称, 市场前缀)。"""
    if isinstance(item, dict):
        code = item.get("code") or item.get("code_display") or ""
        name = item.get("name") or ""
        mkt = item.get("market") or item.get("market_display") or ""
    else:
        name = getattr(item, "name", None) or ""
        # SecurityItem 只给 full_code（如 USZA002346），市场前缀与代码从这里拆。
        raw = getattr(item, "full_code", None) or getattr(item, "ths_code", None) or ""
        if raw:
            raw = str(raw).strip()
            mkt, code = raw[:4], raw[4:]
        else:
            code = getattr(item, "code_display", None) or getattr(item, "code", None) or ""
            mkt = getattr(item, "market_display", None) or getattr(item, "market", None) or ""
    return str(code).strip(), str(name).strip(), str(mkt).strip()


def _page(res) -> tuple[list, int]:
    """取一页成分股，返回 (原始条目列表, 总数)。"""
    if res is None:
        return [], 0
    secs = getattr(res, "securities", None)
    if secs is not None:
        return list(secs), int(getattr(res, "total_count", 0) or 0)
    if hasattr(res, "empty") and res.empty:
        return [], 0
    if hasattr(res, "to_dict"):
        try:
            return list(res.to_dict("records")), len(res)
        except TypeError:
            return [], 0
    return [], 0


def fetch(thsdk, concept: str, block_id: int = 0) -> list[dict]:
    if block_id:
        # 行业板块（URFI881xxx）在 ResolveBlock 里没有身份：2026-12-12 实测 resolve_block
        # 对 白酒 / 零售 / 小家电 / 影视院线 / 旅游及酒店 / 电力 一律返回 query_failed，
        # 而概念（URFI885/886）正常。所以行业块只能按内部数字 id 直取；id 由
        # block_memberships(种子股) 反查、再按 ths_block_catalog 的 URFI 码对齐得到。
        print(f"{concept}: 按 block_id={block_id} 直取（跳过名称解析）")
    else:
        block = thsdk.resolve_block(name=concept)
        # thsdk 2.0.2 返回 dict、2.0.3 返回 Block 对象，两种都要能吃。
        block_id = block.get("id") if isinstance(block, dict) else getattr(block, "id", None)
        if not block_id:
            raise SystemExit(f"未找到同花顺概念：{concept}")

    rows: list = []
    start = 0
    total = None
    while True:
        page, n_total = _page(thsdk.block_constituents(block_id, start=start, count=PAGE))
        if not page:
            break
        rows.extend(page)
        if total is None:
            total = n_total
        if len(page) < PAGE or (total and len(rows) >= total):
            break
        start += PAGE

    # 分页会重叠，按代码去重；只留 A 股（沪/深/北），剔掉混进来的基金与港美股。
    seen: set[str] = set()
    members: list[dict] = []
    for r in rows:
        code, name, mkt = _norm_row(r)
        suffix = MARKET.get(mkt)
        if not code or not suffix:
            continue
        full = f"{code}.{suffix}"
        if full in seen:
            continue
        seen.add(full)
        members.append({"code": full, "name": name, "strength": None, "desc": ""})
    print(f"{concept}: block={block_id} 原始 {len(rows)} 行 -> 去重后 {len(members)} 只")
    return members


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def upsert_concept(doc: dict, concept: str, members: list, stamp: str) -> dict:
    """写入一个概念块，并让顶层 fetched_at 跟随最新的那一块。

    为什么每块要自己记日期：成员表是「一次抓一个概念」攒出来的，顶层
    fetched_at 只有一个值，补录时不同步刷新就会出现「字段说 12-11、实际
    12-12 补过」这种不可信的记录（2026-12-12 盘点时正是这样）。每块自带
    fetched_at 之后，顶层只作汇总，永远等于最新那一块，不需要人工维护。
    """
    concepts = doc.setdefault("concepts", {})
    old = concepts.get(concept) or {}
    concepts[concept] = {
        "ths_name": concept,
        "member_count": len(members),
        "fetched_at": stamp,
        "members": members,
    }
    doc["source"] = doc.get("source") or "ths_ifind"
    stamps = [c.get("fetched_at") or "" for c in concepts.values()]
    latest = max([s for s in stamps if s] or [doc.get("fetched_at") or ""])
    if latest:
        doc["fetched_at"] = latest
    return old


def main() -> int:
    ap = argparse.ArgumentParser(description="补同花顺概念成分表")
    ap.add_argument("concept", help="同花顺概念名，如 人形机器人")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--fetched-at", default="")
    ap.add_argument("--block-id", type=int, default=0, help="行业板块内部数字 id；给定时跳过名称解析")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import thsdk  # 延迟导入：--help 时不需要装

    thsdk.auth()
    members = fetch(thsdk, args.concept, args.block_id)
    if not members:
        raise SystemExit("成员为空，不写入")

    out = Path(args.out)
    doc = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"schema": 1, "concepts": {}}
    old = upsert_concept(doc, args.concept, members, args.fetched_at or _today())
    concepts = doc["concepts"]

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
