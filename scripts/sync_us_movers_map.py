# -*- coding: utf-8 -*-
"""美股映射随池更新（第四批第 12 项）。

检查 data/us_movers_map.json 引用的 A 股题材名是否仍在 data/theme_pool/pool.json：
- 仍在池内且未 retired：正常；
- 不在池内、但有同义/概念重合候选：标「疑似改名」，列出候选供人工确认；
- 不在池内且无候选，或池内已 retired：标「下架」并标红。

默认只读，不改任何文件；人工确认后，用 --apply decisions.json 写回。
decisions.json 格式：
    {"旧题材名": {"action": "rename", "to": "新题材名"},
     "另一旧题材名": {"action": "drop"}}

用法：
    python scripts/sync_us_movers_map.py
    python scripts/sync_us_movers_map.py --json
    python scripts/sync_us_movers_map.py --strict
    python scripts/sync_us_movers_map.py --apply decisions.json
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "data" / "us_movers_map.json"
POOL_PATH = ROOT / "data" / "theme_pool" / "pool.json"
NAME_CROSSWALK_PATH = ROOT / "data" / "theme_name_crosswalk.json"
THEME_CROSSWALK_PATH = ROOT / "data" / "theme_crosswalk.json"


def load_json(path: Path) -> Any:
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _pool_sets(pool: Any) -> Tuple[set, set]:
    """返回 (active, retired)。兼容 dict/list 两种 pool 写法。"""
    themes = pool.get("themes") if isinstance(pool, dict) else pool
    active: set = set()
    retired: set = set()
    if isinstance(themes, dict):
        for name, entry in themes.items():
            if isinstance(entry, dict) and entry.get("retired"):
                retired.add(str(name))
            else:
                active.add(str(name))
    elif isinstance(themes, list):
        for item in themes:
            if isinstance(item, str):
                active.add(item)
            elif isinstance(item, dict):
                name = next((item.get(k) for k in ("name", "theme", "title") if item.get(k)), "")
                if not name:
                    continue
                if item.get("retired"):
                    retired.add(str(name))
                else:
                    active.add(str(name))
    return active, retired


def _mapping_refs(mapping: Dict[str, Any]) -> Dict[str, List[str]]:
    """题材名 -> 引用它的美股代码。"""
    refs: Dict[str, List[str]] = {}
    for code, themes in (mapping.get("map") or {}).items():
        if isinstance(themes, str):
            themes = [themes]
        for name in themes or []:
            refs.setdefault(str(name), []).append(str(code))
    return refs


def _name_candidates(missing: str, active: set, crosswalk: Dict[str, Any]) -> List[Dict[str, Any]]:
    """名称包含关系：改名后旧名与新名往往只差「概念/产业」等后缀。"""
    out: List[Dict[str, Any]] = []
    for row in crosswalk.get("contains") or []:
        if not isinstance(row, dict):
            continue
        short = str(row.get("short") or "").strip()
        long = str(row.get("long") or "").strip()
        if not short or not long:
            continue
        other = ""
        if missing == short and long in active:
            other = long
        elif missing == long and short in active:
            other = short
        if other:
            out.append(
                {
                    "name": other,
                    "reason": f"名称包含：{short} ↔ {long}",
                    "source": "theme_name_crosswalk",
                }
            )
    return out


def _concept_candidates(
    missing: str, active: set, theme_crosswalk: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """同花顺概念与池内题材重合：旧名若正好是概念名，给重合度最高的题材。"""
    found: List[Tuple[float, int, str]] = []
    for theme, rows in (theme_crosswalk.get("by_theme") or {}).items():
        if theme not in active:
            continue
        for row in rows or []:
            if not isinstance(row, dict) or str(row.get("concept") or "").strip() != missing:
                continue
            try:
                share = float(row.get("share") or 0)
                hit = int(row.get("hit") or 0)
            except (TypeError, ValueError):
                continue
            if share >= 0.3:
                found.append((share, hit, str(theme)))
    found.sort(key=lambda x: (-x[0], -x[1], x[2]))
    out: List[Dict[str, Any]] = []
    for share, hit, theme in found[:3]:
        out.append(
            {
                "name": theme,
                "reason": f"概念重合：{missing} 与 {theme} 重合 {hit} 只，占题材成员 {share:.0%}",
                "source": "theme_crosswalk",
                "share": round(share, 3),
                "hit": hit,
            }
        )
    return out


def _candidates(
    missing: str,
    active: set,
    name_crosswalk: Dict[str, Any],
    theme_crosswalk: Dict[str, Any],
) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for cand in _name_candidates(missing, active, name_crosswalk) + _concept_candidates(
        missing, active, theme_crosswalk
    ):
        name = cand["name"]
        if name not in merged:
            merged[name] = cand
        else:
            # 同名候选保留第一条，补充第二条的证据，不重复列名。
            old = merged[name]
            if cand.get("reason") and cand["reason"] not in str(old.get("reason") or ""):
                old["reason"] = f"{old.get('reason')}；{cand['reason']}"
    return list(merged.values())


def build_report(
    mapping: Dict[str, Any],
    pool: Any,
    name_crosswalk: Optional[Dict[str, Any]] = None,
    theme_crosswalk: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """生成只读报告，不修改输入。"""
    active, retired = _pool_sets(pool)
    refs = _mapping_refs(mapping)
    stale: List[Dict[str, Any]] = []
    for name in sorted(refs):
        if name in active:
            continue
        if name in retired:
            stale.append(
                {
                    "theme": name,
                    "codes": sorted(refs[name]),
                    "status": "retired",
                    "red": True,
                    "reason": "池内已标记 retired（下架）",
                    "candidates": [],
                }
            )
            continue
        cands = _candidates(
            name,
            active,
            name_crosswalk or {},
            theme_crosswalk or {},
        )
        stale.append(
            {
                "theme": name,
                "codes": sorted(refs[name]),
                "status": "rename_candidate" if cands else "retired",
                "red": not cands,
                "reason": "疑似改名，需人工确认" if cands else "无同义候选，疑似下架",
                "candidates": cands,
            }
        )
    return {
        "codes": len(mapping.get("map") or {}),
        "mapped_themes": len(refs),
        "pool_active": len(active),
        "pool_retired": len(retired),
        "stale_count": len(stale),
        "ok_names": len(refs) - len(stale),
        "ok": not stale,
        "stale": stale,
    }


def apply_decisions(
    mapping: Dict[str, Any],
    report: Dict[str, Any],
    decisions: Dict[str, Any],
    active: set,
    date_str: str,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], int]:
    """按人工确认写回。只接受报告里的失效题材，目标必须是池内 active 题材。"""
    if not isinstance(decisions, dict):
        raise ValueError("decisions 必须是 {旧题材名: {action, to?}} 的对象")
    stale_names = {x["theme"] for x in report.get("stale") or []}
    changes: Dict[str, Optional[str]] = {}
    applied: List[Dict[str, Any]] = []
    for old, decision in decisions.items():
        old = str(old)
        if old not in stale_names:
            raise ValueError(f"decision 指向的题材当前未失效，拒绝写回：{old}")
        if not isinstance(decision, dict):
            raise ValueError(f"decision 格式错误：{old}")
        action = str(decision.get("action") or "").strip().lower()
        if action == "drop":
            changes[old] = None
            applied.append({"from": old, "action": "drop"})
        elif action == "rename":
            to = str(decision.get("to") or "").strip()
            if not to or to not in active:
                raise ValueError(f"改名目标不在池内 active 题材：{old} -> {to or '（空）'}")
            if to == old:
                raise ValueError(f"改名目标不能等于旧名：{old}")
            changes[old] = to
            applied.append({"from": old, "action": "rename", "to": to})
        else:
            raise ValueError(f"未知 action（只支持 rename / drop）：{old}")

    if not changes:
        return mapping, [], len(stale_names)

    code_map = mapping.get("map") or {}
    new_map: Dict[str, List[str]] = {}
    for code, themes in code_map.items():
        if isinstance(themes, str):
            themes = [themes]
        out: List[str] = []
        for name in themes or []:
            name = str(name)
            if name in changes:
                target = changes[name]
                if target is None:
                    continue
                name = target
            if name not in out:
                out.append(name)
        if out:
            new_map[code] = out

    new_mapping = dict(mapping)
    new_mapping["map"] = new_map
    new_mapping["updated"] = date_str
    remaining = len(stale_names) - len(changes)
    return new_mapping, applied, remaining


def _print_report(report: Dict[str, Any]) -> None:
    print(
        f"us_movers_map: {report['codes']} 个代码, {report['mapped_themes']} 个题材名; "
        f"pool: {report['pool_active']} 个 active（retired {report['pool_retired']}）"
    )
    print(f"命中 {report['ok_names']}/{report['mapped_themes']}")
    if report["ok"]:
        print("全部命中，无失效映射")
        return
    print(f"失效 {report['stale_count']} 个：")
    for row in report["stale"]:
        mark = "【下架】" if row["red"] else "【疑似改名】"
        codes = ",".join(row["codes"][:5])
        print(f"  {mark} {row['theme']}  <- {codes}")
        if row["red"]:
            print(f"      原因：{row['reason']}")
        for cand in row["candidates"]:
            print(f"      候选：{cand['name']}（{cand['reason']}）")
    print("::warning::美股映射有失效题材名，热度会静默为空；确认后用 --apply 写回")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="美股映射随题材池更新：只读报告，人工确认后写回")
    parser.add_argument("--map", dest="map_path", default=str(MAP_PATH))
    parser.add_argument("--pool", dest="pool_path", default=str(POOL_PATH))
    parser.add_argument("--name-crosswalk", dest="name_crosswalk_path", default=str(NAME_CROSSWALK_PATH))
    parser.add_argument("--theme-crosswalk", dest="theme_crosswalk_path", default=str(THEME_CROSSWALK_PATH))
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    parser.add_argument("--strict", action="store_true", help="有失效项时退出码 1")
    parser.add_argument("--apply", metavar="DECISIONS.json", help="按人工确认文件写回映射表")
    parser.add_argument("--date", default="", help="写回后的 updated 日期（默认今天 YYYY-MM-DD）")
    args = parser.parse_args(argv)

    map_path = Path(args.map_path)
    pool_path = Path(args.pool_path)
    if not map_path.exists():
        print(f"映射表不存在：{map_path}")
        return 0 if not args.strict else 1
    if not pool_path.exists():
        print(f"题材池不存在：{pool_path}")
        return 0 if not args.strict else 1

    mapping = load_json(map_path)
    pool = load_json(pool_path)
    name_cw = load_json(Path(args.name_crosswalk_path)) if Path(args.name_crosswalk_path).exists() else {}
    theme_cw = load_json(Path(args.theme_crosswalk_path)) if Path(args.theme_crosswalk_path).exists() else {}
    report = build_report(mapping, pool, name_cw, theme_cw)

    if not args.apply:
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            _print_report(report)
        return 1 if args.strict and not report["ok"] else 0

    decisions = load_json(Path(args.apply))
    active, _ = _pool_sets(pool)
    date_str = args.date or date.today().isoformat()
    try:
        new_mapping, applied, remaining = apply_decisions(
            mapping, report, decisions, active, date_str
        )
    except ValueError as exc:
        print(f"写回被拒绝：{exc}", file=sys.stderr)
        return 2
    if not applied:
        print("没有可应用的确认项，映射表未改动")
        return 0
    with io.open(map_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(new_mapping, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已写回 {len(applied)} 项，剩余失效 {remaining} 项：")
    for item in applied:
        if item["action"] == "rename":
            print(f"  - {item['from']} -> {item['to']}")
        else:
            print(f"  - {item['from']}（删除）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
