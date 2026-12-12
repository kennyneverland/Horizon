#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""巡检 ths_theme_map.json 的 map 键是否还在 lianban 题材池里。

背景：map 收的是「题材名全集」，不限于当天有页面的题材，所以已下线题材
（如 国产芯片，题材页 /ticai/gcxp-c95b.html 已消失）的映射会留在表里，
供新闻侧与主线矩阵做名字解析。这类条目没有成员池，不能参与次日盘面校验。

判据（三条，逐条硬判）：
  1. map 的键在 pool.json 题材表里            -> 正常；
  2. 不在，但 alias 指向 pool.json 里的名字    -> 叫法差异（机场 -> 航空机场），正常；
  3. 其余必须在 width_note.cover 标 tier=suspended 或 insufficient -> 否则报错。
     两档都不进主读数：suspended 是已下线，insufficient 是 lianban 侧样本不足
     （含根本没有这个叫法）。前者靠名字解析续命，后者只能当板块口径的旁证。
另外校验 alias 表自身：目标不能为空、不能指向自己、必须在 pool.json 里。

    python scripts/check_theme_map_keys.py
    python scripts/check_theme_map_keys.py --quiet   # 只在异常时输出
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MAP_PATH = REPO / "data" / "ths_theme_map.json"
POOL_PATH = REPO / "data" / "theme_pool" / "pool.json"


def _pool_names(pool_path=None):
    pool = json.loads(Path(pool_path or POOL_PATH).read_text(encoding="utf-8"))
    return set((pool.get("themes") or {}).keys())


def audit(map_path=None, pool_path=None):
    """返回 (rows, names, alias)。

    rows 只列不在题材池里的 map 键，每项 {theme, tier, ok, via, target}：
    via="alias" 表示靠 alias 归一到当期叫法，属叫法差异、不是下线。
    """
    doc = json.loads(Path(map_path or MAP_PATH).read_text(encoding="utf-8"))
    names = _pool_names(pool_path)
    cover = (doc.get("width_note") or {}).get("cover") or {}
    alias = doc.get("alias") or {}
    rows = []
    for theme in doc.get("map") or {}:
        if theme in names:
            continue
        tier = (cover.get(theme) or {}).get("tier")
        target = alias.get(theme)
        if target and target in names:
            rows.append(
                {"theme": theme, "tier": tier, "ok": True,
                 "via": "alias", "target": target}
            )
            continue
        rows.append(
            {"theme": theme, "tier": tier, "ok": tier in ("suspended", "insufficient"),
             "via": None, "target": target}
        )
    return rows, names, alias


def alias_issues(names, alias):
    """alias 表自身的缺陷：空值、指向自己、目标不在题材池。"""
    out = []
    for key, val in (alias or {}).items():
        if not val or val == key:
            out.append(f"{key} -> {val!r}（空值或指向自己）")
        elif val not in names:
            out.append(f"{key} -> {val}（目标不在题材池）")
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    quiet = "--quiet" in argv
    rows, names, alias = audit()
    bad_alias = alias_issues(names, alias)
    bad = [r for r in rows if not r["ok"]]

    if not quiet:
        if rows:
            print(f"map 里有 {len(rows)} 个键不在题材池（已下线或改名）：")
            for r in rows:
                if r["ok"] and r["via"] == "alias":
                    mark = f"OK  alias -> {r['target']}"
                elif r["ok"]:
                    mark = f"OK  已标 {r['tier']}"
                else:
                    mark = "!! 未标 suspended/insufficient"
                print(f"  {r['theme']:<14} tier={r['tier'] or '(空)':<12} {mark}")
        else:
            print("OK: map 全部键都在题材池里")
        if alias:
            print(f"alias {len(alias)} 条：{alias}")

    if bad_alias:
        print(f"\nalias 表有问题：")
        for line in bad_alias:
            print("  " + line)
    if bad:
        print(f"\n{len(bad)} 个 map 键既不在题材池、也没有 alias、也没标 suspended，"
              f"会静默进次日校验：{[r['theme'] for r in bad]}")
        print("请在 width_note.cover.<题材>.tier 补 suspended/insufficient 并写明原因，"
              "或在 alias 里补当期叫法。")
    if bad or bad_alias:
        return 1
    if not quiet and rows:
        print("\n其余条目均已标 suspended 或已由 alias 归一，仅作名字解析，不进校验。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
