# -*- coding: utf-8 -*-
"""回放：同花顺概念成员 vs 当日涨停，批量回验共振判定（命中／误报／漏报）。

只读行情与成员表；除 ``--write`` 外不写任何 data 产物。

用法::

    python scripts\\replay_ths_members.py                     # 全部概念，最近 20 个交易日
    python scripts\\replay_ths_members.py --theme 量子科技      # 只跑一个题材（旧用法）
    python scripts\\replay_ths_members.py --days 30 --horizon 5
    python scripts\\replay_ths_members.py --write ""            # 只打印，不落盘

三张表的定义见 ``docs/DECISION_2026-12-11_resonance_caliber.md`` 第五节，
本脚本把「判定线」固定为家数口径，避免宽窄概念混在一起比：

- 命中：当日判共振，T+1 ~ T+H 内至少 1 天 ``m >= M_FLOOR``（8 家）
- 误报：当日判共振，次日 ``m <= M_FLOOR / 2``（4 家，即腰斩）
- 漏报：当日判「不共振」（C < 5%，页面上完全不出现），
  T+1 ~ T+H 内出现 ``m >= M_FLOOR * 1.5``（12 家）
- 观察后走强：当日判「观察」（已在观察区提示读者），后续达到漏报线。
  单列记录，**不计入漏报**——读者当天已经看见它了，不算被漏掉。

宽概念（成分股数 > ``N_MAX_FOR_C``）C 口径不适用，不进三张表，只在第五节
记录窗口内的 m 与 C 峰值，避免把「分母太大导致永远不达标」误算成漏报。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date as Date
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

sys.path.insert(0, ".")
from src.processing.ths_members import (  # noqa: E402
    C_RESONANCE,
    C_WATCH,
    M_FLOOR,
    N_MAX_FOR_C,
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
REPLAY_DIR = Path("data/resonance_replay")

LEVEL_CN = {"resonance": "共振", "watch": "观察", "none": "不共振"}

# 三条线的家数口径（与 DECISION 第五节一致，改这里必须同步文档）
BAR_HIT = M_FLOOR                     # 命中线：8 家
BAR_FALSE = M_FLOOR // 2              # 误报线：次日 <= 4 家
BAR_MISS = int(M_FLOOR * 1.5)         # 漏报线：12 家


def load_json(p: Path):
    if not p.exists():
        return None
    with p.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def eastmoney_theme(date: str, theme_name: str):
    """返回 (count, stocks, has_data, listed)。

    has_data=False 表示该日没有题材文件，记「无数据」；
    listed=False 表示有文件但里面没有这个题材，记「未列」。
    两者都不能当作「0 家涨停」，否则会把数据缺口读成「东财认为没票涨停」。
    """
    doc = load_json(THEME_DIR / f"{date}.json")
    if not doc:
        return 0, [], False, False
    for t in doc.get("themes") or []:
        if t.get("name") == theme_name:
            return int(t.get("count") or 0), list(t.get("stocks") or []), True, True
    return 0, [], True, False


def trading_days(start: str, end: str) -> List[str]:
    """工作日序列（不做节假日判断）。

    窗口内没有法定节假日，按周一至周五枚举即可；某日没有 zt_pool 时标记
    「无数据」，但保留位置——跳过位置会把 12-04 的次日错认成 12-07。
    """
    cur = Date.fromisoformat(start)
    stop = Date.fromisoformat(end)
    out: List[str] = []
    while cur <= stop:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def load_pools(days: Sequence[str]) -> Dict[str, Optional[Set[str]]]:
    """逐日读涨停池；缺文件的日记 None，与「0 家涨停」区分。"""
    pools: Dict[str, Optional[Set[str]]] = {}
    for d in days:
        doc = load_json(ZT_DIR / f"{d}.json")
        if not doc:
            pools[d] = None
            continue
        pools[d] = limit_up_code_set(doc.get("rows") or []) or None
    return pools


def member_codes(block: Dict[str, Any]) -> Set[str]:
    """概念成分股 6 位代码集合。"""
    codes: Set[str] = set()
    for m in block.get("members") or []:
        c = str(m.get("code") or "").strip().upper()
        for suffix in (".SH", ".SZ", ".BJ"):
            if c.endswith(suffix):
                c = c[: -len(suffix)]
                break
        if c:
            codes.add(c)
    return codes


def evaluate(
    concept: str,
    theme_name: str,
    members_doc: Dict[str, Any],
    days: Sequence[str],
    pools: Dict[str, Optional[Set[str]]],
    horizon: int,
) -> Dict[str, Any]:
    """算一个概念在整个窗口内的逐日记录。"""
    block = (members_doc.get("concepts") or {}).get(concept) or {}
    n_members = int(block.get("member_count") or len(block.get("members") or []))
    wide = n_members > N_MAX_FOR_C
    codes_in_concept = member_codes(block)

    records: List[Dict[str, Any]] = []
    for i, d in enumerate(days):
        codes = pools.get(d)
        if not codes:
            records.append({"date": d, "has_data": False})
            continue
        st = concept_stats(concept, members_doc, codes)
        verdict = judge(st)
        # 后续日按「有数据的交易日」凑满 horizon 个：缺 zt_pool 的日子不占名额，
        # 否则 12-01 缺数据会把 11-30 的验证视野挤掉一天、误判成 incomplete。
        following: List[str] = []
        for x in days[i + 1 :]:
            if len(following) >= horizon:
                break
            if pools.get(x):
                following.append(x)
        following_data = following
        next_date = following_data[0] if following_data else None
        next_m = len(pools[next_date] & codes_in_concept) if next_date else None
        max_next = None
        max_next_date = None
        for x in following_data:
            v = len(pools[x] & codes_in_concept)
            if max_next is None or v > max_next:
                max_next, max_next_date = v, x
        records.append(
            {
                "date": d,
                "has_data": True,
                "market_total": st["market_total"],
                "m": st["matched"],
                "n": st["member_count"],
                "c": round(st["in_concept_rate"], 6),
                "a": round(st["market_share"], 6),
                "a_comparable": st["market_share_comparable"],
                "level": verdict["level"],
                "reason": verdict["reason"],
                "matched_names": list(st["matched_names"]),
                "wide": wide,
                "following": following,
                "following_with_data": following_data,
                "complete": len(following_data) >= horizon,
                "max_next_m": max_next,
                "max_next_date": max_next_date,
                "next_m": next_m,
                "next_date": next_date,
            }
        )

    return {
        "concept": concept,
        "theme": theme_name,
        "n_members": n_members,
        "wide": wide,
        "records": records,
        "eastmoney_compare": [],
    }


def classify(rec: Dict[str, Any]) -> Dict[str, bool]:
    """给一条日记录打三张表的标记。"""
    blank = {"hit": False, "false_alarm": False, "miss": False, "watch_strong": False}
    if not rec.get("has_data") or rec.get("wide"):
        return blank
    level = rec["level"]
    hit = level == "resonance" and rec["max_next_m"] is not None and rec["max_next_m"] >= BAR_HIT
    false_alarm = (
        level == "resonance" and rec["next_m"] is not None and rec["next_m"] <= BAR_FALSE
    )
    miss = level == "none" and rec["max_next_m"] is not None and rec["max_next_m"] >= BAR_MISS
    watch_strong = (
        level == "watch" and rec["max_next_m"] is not None and rec["max_next_m"] >= BAR_MISS
    )
    return {"hit": hit, "false_alarm": false_alarm, "miss": miss, "watch_strong": watch_strong}


def summarize(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for item in items:
        if item["wide"]:
            continue
        usable = [r for r in item["records"] if r.get("has_data") and r.get("complete")]
        reso = [r for r in usable if r["level"] == "resonance"]
        none = [r for r in usable if r["level"] == "none"]
        # 观察档单独统计：它既不进漏报（读者已经看见），也不能当不存在——
        # 「观察后走强率」高说明 5% 观察线挡掉的是真启动，是共振线该不该降的
        # 唯一直接证据。漏报率只统计不共振日，看不到这一段。
        watch = [r for r in usable if r["level"] == "watch"]
        hits = [r for r in reso if classify(r)["hit"]]
        fas = [r for r in reso if classify(r)["false_alarm"]]
        misses = [r for r in none if classify(r)["miss"]]
        watch_strong = [r for r in watch if classify(r)["watch_strong"]]
        rows.append(
            {
                "concept": item["concept"],
                "n_members": item["n_members"],
                "resonance_days": len(reso),
                "hit": len(hits),
                "false_alarm": len(fas),
                "none_days": len(none),
                "miss": len(misses),
                "watch_days": len(watch),
                "watch_strong": len(watch_strong),
                "watch_strong_rate": (len(watch_strong) / len(watch)) if watch else None,
                "hit_rate": (len(hits) / len(reso)) if reso else None,
                "false_rate": (len(fas) / len(reso)) if reso else None,
                "miss_rate": (len(misses) / len(none)) if none else None,
            }
        )
    return rows


def pct(v: Optional[float]) -> str:
    return "—" if v is None else f"{v*100:.0f}%"


def render_md(
    days: Sequence[str],
    horizon: int,
    items: Sequence[Dict[str, Any]],
    summary: Sequence[Dict[str, Any]],
    pools: Dict[str, Optional[Set[str]]],
) -> str:
    """三张表 + 宽概念 + 东财对照 + 汇总，Markdown 形态，同时用于 stdout 与落盘。"""
    lines: List[str] = []
    concepts = [i for i in items if not i["wide"]]
    wide = [i for i in items if i["wide"]]
    lines.append(f"# 共振回验 {days[0]} ~ {days[-1]}")
    lines.append("")
    lines.append(
        f"判定日 {len(days)} 个（缺数据日保留位置但不参与统计）· 回验视野 T+{horizon} · "
        f"命中线 m≥{BAR_HIT} · 误报线 次日 m≤{BAR_FALSE} · 漏报线 m≥{BAR_MISS}"
    )
    lines.append("")
    lines.append("概念：" + "、".join(f"{i['concept']}(N={i['n_members']})" for i in items))
    lines.append("")

    # 一、命中
    lines.append(f"## 一、命中（共振后 T+1~T+{horizon} 内 m 回到 {BAR_HIT} 家及以上）")
    lines.append("")
    lines.append("| 概念 | 判定日 | m | C | 后续最高 m | 最高 m 出现日 |")
    lines.append("|---|---|---|---|---|---|")
    n_hit = 0
    for item in concepts:
        for r in item["records"]:
            if r.get("has_data") and classify(r)["hit"]:
                n_hit += 1
                lines.append(
                    f"| {item['concept']} | {r['date']} | {r['m']} | {r['c']*100:.2f}% | "
                    f"{r['max_next_m']} | {r['max_next_date'] or '—'} |"
                )
    if not n_hit:
        lines.append("| — | — | — | — | — | 窗口内无命中样本 |")
    lines.append("")

    # 二、误报
    lines.append(f"## 二、误报（共振后次日 m 腰斩到 {BAR_FALSE} 家及以下）")
    lines.append("")
    lines.append("| 概念 | 判定日 | m | C | 次日 | 次日 m | 变化 |")
    lines.append("|---|---|---|---|---|---|---|")
    n_fa = 0
    for item in concepts:
        for r in item["records"]:
            if r.get("has_data") and classify(r)["false_alarm"]:
                n_fa += 1
                lines.append(
                    f"| {item['concept']} | {r['date']} | {r['m']} | {r['c']*100:.2f}% | "
                    f"{r['next_date']} | {r['next_m']} | {r['next_m'] - r['m']:+d} |"
                )
    if not n_fa:
        lines.append("| — | — | — | — | — | — | 窗口内无误报样本 |")
    lines.append("")

    # 三、漏报
    lines.append(
        f"## 三、漏报（当日完全不出现，后续 T+1~T+{horizon} 内 m 冲到 {BAR_MISS} 家及以上）"
    )
    lines.append("")
    lines.append("| 概念 | 日期 | 当日 m | 当日 C | 后续最高 m | 最高 m 出现日 |")
    lines.append("|---|---|---|---|---|---|")
    n_miss = 0
    for item in concepts:
        for r in item["records"]:
            if r.get("has_data") and classify(r)["miss"]:
                n_miss += 1
                lines.append(
                    f"| {item['concept']} | {r['date']} | {r['m']} | {r['c']*100:.2f}% | "
                    f"{r['max_next_m']} | {r['max_next_date'] or '—'} |"
                )
    if not n_miss:
        lines.append("| — | — | — | — | — | 窗口内无漏报样本 |")
    lines.append("")

    # 四、观察后走强
    lines.append("## 四、观察后走强（已在观察区提示，不计漏报）")
    lines.append("")
    lines.append("| 概念 | 日期 | 当日 m | 当日 C | 后续最高 m |")
    lines.append("|---|---|---|---|---|")
    n_w = 0
    for item in concepts:
        for r in item["records"]:
            if r.get("has_data") and classify(r)["watch_strong"]:
                n_w += 1
                lines.append(
                    f"| {item['concept']} | {r['date']} | {r['m']} | {r['c']*100:.2f}% | {r['max_next_m']} |"
                )
    if not n_w:
        lines.append("| — | — | — | — | 窗口内无此类样本 |")
    lines.append("")

    # 五、宽概念
    lines.append(f"## 五、宽概念（N > {N_MAX_FOR_C}，C 口径不适用，不判定）")
    lines.append("")
    if wide:
        lines.append("| 概念 | N | 窗口内最高 m | 最高 C | 说明 |")
        lines.append("|---|---|---|---|---|")
        for item in wide:
            rows = [r for r in item["records"] if r.get("has_data")]
            best = max(rows, key=lambda r: r["c"]) if rows else None
            need = int(item["n_members"] * C_RESONANCE) + 1
            if best:
                lines.append(
                    f"| {item['concept']} | {item['n_members']} | {best['m']} | {best['c']*100:.2f}% | "
                    f"最高 C 在 {best['date']}；C≥10% 需 {need} 家同日涨停 |"
                )
            else:
                lines.append(f"| {item['concept']} | {item['n_members']} | — | — | 窗口内无数据 |")
    else:
        lines.append("（无）")
    lines.append("")

    # 六、东财对照
    lines.append("## 六、东财 F10 对照（仅限有数据的日子，缺日不当作 0 家）")
    lines.append("")
    cmp_rows = []
    for item in items:
        for row in item.get("eastmoney_compare") or []:
            cmp_rows.append((item["concept"], row))
    if cmp_rows:
        lines.append("| 概念 | 日期 | 东财家数 | 同花顺 m | 仅同花顺 | 仅东财 |")
        lines.append("|---|---|---|---|---|---|")
        for concept, row in cmp_rows:
            em_cell = str(row["eastmoney_count"]) if row.get("eastmoney_listed") else "未列"
            lines.append(
                f"| {concept} | {row['date']} | {em_cell} | {row['ths_m']} | "
                f"{'、'.join(row['ths_only']) or '—'} | {'、'.join(row['eastmoney_only']) or '—'} |"
            )
    else:
        lines.append("（窗口内无东财题材文件，跨库对照不可用）")
    lines.append("")

    # 七、汇总
    lines.append("## 七、汇总（只统计回验视野完整的判定日）")
    lines.append("")
    lines.append(
        "| 概念 | 共振日 | 命中 | 误报 | 不共振日 | 漏报 | 观察日 | 观察后走强 | 走强率 "
        "| 命中率 | 误报率 | 漏报率 |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in summary:
        lines.append(
            f"| {s['concept']} | {s['resonance_days']} | {s['hit']} | {s['false_alarm']} | "
            f"{s['none_days']} | {s['miss']} | {s.get('watch_days', 0)} | "
            f"{s.get('watch_strong', 0)} | {pct(s.get('watch_strong_rate'))} | "
            f"{pct(s['hit_rate'])} | {pct(s['false_rate'])} | "
            f"{pct(s['miss_rate'])} |"
        )
    if not summary:
        lines.append("| — | — | — | — | — | — | — | — | — | — | — | 无可判定概念 |")
    lines.append("")

    # 八、口径与缺口
    lines.append("## 八、口径与缺口")
    lines.append("")
    lines.append("- 命中率、误报率分母＝共振日数；漏报率分母＝不共振日数。")
    lines.append("- 观察日不计入漏报：当天已在观察区出现，读者没有被蒙住。")
    lines.append(
        "- 观察后走强率＝观察日里后续冲到漏报线的比例。它高说明观察线挡掉的是真启动，"
        "是「共振线该不该降」的直接证据；漏报率只统计不共振日，看不到这一段。"
    )
    lines.append(
        f"- 窗口末尾回验视野不足 T+{horizon} 的判定日不进汇总，避免把「还没到验证时点」算成未命中。"
    )
    missing = [d for d in days if not pools.get(d)]
    if missing:
        lines.append(f"- 缺 zt_pool 的交易日：{'、'.join(missing)}（保留位置，不计入统计）。")
    else:
        lines.append("- 窗口内每个交易日都有 zt_pool。")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="", help="只跑一个 lianban/东财题材名；留空跑全部概念")
    ap.add_argument("--days", type=int, default=20, help="判定日窗口（最近 N 个交易日），默认 20")
    ap.add_argument("--horizon", type=int, default=5, help="回验视野 T+H，默认 5")
    ap.add_argument("--write", default=str(REPLAY_DIR), help="落盘目录；传空串只打印")
    ap.add_argument("--start", default="", help="窗口起点 YYYY-MM-DD，默认按 zt_pool 最早日")
    ap.add_argument("--end", default="", help="窗口终点 YYYY-MM-DD，默认按 zt_pool 最晚日")
    args = ap.parse_args()

    members_doc = load_members()
    theme_map = load_theme_map()

    # 概念 -> lianban 题材名（取 map 里第一个指向它的名字，仅用于东财对照）
    theme_of: Dict[str, str] = {}
    for theme, concept in theme_map.items():
        theme_of.setdefault(concept, theme)

    if args.theme:
        concept = resolve_concept(args.theme, theme_map)
        if not concept:
            print(f"[跳过] 题材 {args.theme} 未在同花顺概念映射表中")
            return 0
        targets = [concept]
        theme_of[concept] = args.theme
    else:
        targets = sorted((members_doc.get("concepts") or {}).keys())
        if not targets:
            print("[跳过] 成员表为空，先跑 scripts\\build_ths_members.py")
            return 0

    all_dates = sorted(p.stem for p in ZT_DIR.glob("*.json"))
    if not all_dates:
        print("[跳过] data/zt_pool 为空")
        return 0
    days = trading_days(args.start or all_dates[0], args.end or all_dates[-1])
    if args.days and len(days) > args.days:
        days = days[-args.days :]
    pools = load_pools(days)

    items = [
        evaluate(c, theme_of.get(c, c), members_doc, days, pools, args.horizon) for c in targets
    ]

    # 东财对照：只在有 theme_from_limitup 文件的日子，按映射表里的题材名查
    for item in items:
        for rec in item["records"]:
            if not rec.get("has_data"):
                continue
            cnt, stocks, has, listed = eastmoney_theme(rec["date"], item["theme"])
            if not has:
                continue
            em_names = set(stocks) if listed else set()
            ths_names = set(rec.get("matched_names") or [])
            item["eastmoney_compare"].append(
                {
                    "date": rec["date"],
                    "eastmoney_count": cnt,
                    "eastmoney_listed": listed,
                    "ths_m": rec["m"],
                    "ths_only": sorted(ths_names - em_names),
                    "eastmoney_only": sorted(em_names - ths_names),
                }
            )

    summary = summarize(items)
    md = render_md(days, args.horizon, items, summary, pools)
    print(md)

    if args.write:
        out_dir = Path(args.write)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = days[-1]
        doc = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "window": {"start": days[0], "end": days[-1], "days": len(days)},
            "horizon": args.horizon,
            "bars": {"hit": BAR_HIT, "false_alarm": BAR_FALSE, "miss": BAR_MISS},
            "caliber": {
                "c_resonance": C_RESONANCE,
                "c_watch": C_WATCH,
                "n_max_for_c": N_MAX_FOR_C,
            },
            "missing_days": [d for d in days if not pools.get(d)],
            "items": items,
            "summary": summary,
        }
        jp = out_dir / f"{stem}.json"
        with jp.open("w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        mp = out_dir / f"{stem}.md"
        with mp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(md)
        print(f"写入 {jp} ({jp.stat().st_size} B) · {mp} ({mp.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
