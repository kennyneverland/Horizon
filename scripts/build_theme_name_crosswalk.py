"""三源题材名对照表（第四批第 16 项）。

连板网、同花顺、东财各有一套命名，同一件事常叫三个名字。本脚本只做
**名称层面**的对照，产出可查的表，供映射与改名时参考；不做归属判定，
也不改任何已有数据文件。

三个来源：
- theme : data/theme_pool/pool.json 的题材名
- ths   : data/ths_block_catalog.json 的 industry + concept
- em    : log/industry_em.json 的行业名（代码 -> 行业名，取 values 去重）

共现证据不在这里重算：东财×连板网看 data/industry_theme_map.json，
同花顺×连板网看 data/theme_crosswalk.json，本表只标名称关系。

用法：
    python scripts/build_theme_name_crosswalk.py
    python scripts/build_theme_name_crosswalk.py --write   # 落 data/theme_name_crosswalk.json
"""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT / "data" / "theme_pool" / "pool.json"
CATALOG = ROOT / "data" / "ths_block_catalog.json"
EM = ROOT / "log" / "industry_em.json"
OUT = ROOT / "data" / "theme_name_crosswalk.json"

CST = timezone(timedelta(hours=8))
# 包含关系只在长度差不超过这个值时记：差得太多，「制造业」包含半个市场，没有指向性。
MAX_LEN_GAP = 3


def load(path: Path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def theme_names(pool) -> set:
    themes = pool.get("themes") if isinstance(pool, dict) else pool
    out: set = set()
    if isinstance(themes, dict):
        out.update(themes.keys())
    elif isinstance(themes, list):
        for item in themes:
            if isinstance(item, str):
                out.add(item)
            elif isinstance(item, dict):
                for k in ("name", "theme", "title"):
                    if item.get(k):
                        out.add(item[k])
                        break
    return {n.strip() for n in out if n and n.strip()}


def ths_names(catalog) -> set:
    out: set = set()
    for key in ("industry", "concept"):
        for item in catalog.get(key) or []:
            if isinstance(item, dict) and item.get("name"):
                out.add(item["name"].strip())
            elif isinstance(item, str):
                out.add(item.strip())
    return {n for n in out if n}


def em_names(data) -> set:
    vals = data.values() if isinstance(data, dict) else data
    out = set()
    for v in vals:
        if isinstance(v, str) and v.strip():
            out.add(v.strip())
        elif isinstance(v, dict):
            # 东财行业是三级连写（如“金融-银行-股份制与城商行”），按 - 拆开各取一级
            raw = v.get("em") or v.get("industry") or v.get("name") or v.get("行业")
            if raw:
                for part in str(raw).split("-"):
                    part = part.strip()
                    if part:
                        out.add(part)
    return out


def main(argv: list) -> int:
    write = "--write" in argv
    for p in (POOL, CATALOG, EM):
        if not p.exists():
            print(f"缺少输入：{p}")
            return 1

    theme = theme_names(load(POOL))
    ths = ths_names(load(CATALOG))
    em = em_names(load(EM))

    srcs = {"theme": theme, "ths": ths, "em": em}
    pairs = [("theme", "ths"), ("theme", "em"), ("ths", "em")]

    # 1) 跨源字面同名
    same = []
    for a, b in pairs:
        for name in sorted(srcs[a] & srcs[b]):
            same.append({"name": name, "in": [a, b], "relation": "same"})

    # 2) 跨源包含关系（短名被长名包含）
    contains = []
    for a, b in pairs:
        for short in srcs[a]:
            if len(short) < 2:
                continue
            for long in srcs[b]:
                if short == long or short not in long:
                    continue
                gap = len(long) - len(short)
                if 0 < gap <= MAX_LEN_GAP:
                    contains.append(
                        {"short": short, "short_src": a,
                         "long": long, "long_src": b, "relation": "contains"}
                    )

    # 3) 只在一边出现的名字，按源统计（改名时最需要看的清单）
    only = {k: sorted(v - set().union(*[s for kk, s in srcs.items() if kk != k]))
            for k, v in srcs.items()}

    result = {
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "method": "name-level",
        "note": (
            "只做名称层对照：same 为跨源字面同名，contains 为一源名被另一源名包含"
            "（长度差<=%d），only_in_* 为该源独有、另两源都没有的名字。"
            "归属证据不在这里重算——东财×连板网看 data/industry_theme_map.json，"
            "同花顺×连板网看 data/theme_crosswalk.json。东财那侧取 industry_em.json 的 em 字段按 - 拆开的各级行业名，因此同一个三级名会同时出现一级与二级。" % MAX_LEN_GAP
        ),
        "sources": {"theme": "data/theme_pool/pool.json",
                    "ths": "data/ths_block_catalog.json",
                    "em": "log/industry_em.json"},
        "counts": {k: len(v) for k, v in srcs.items()},
        "same": same,
        "contains": contains,
        "only_in_theme": only["theme"],
        "only_in_ths": only["ths"],
        "only_in_em": only["em"],
    }

    print(f"命名条数: theme {len(theme)} / ths {len(ths)} / em {len(em)}")
    print(f"跨源同名: {len(same)} 对; 包含关系: {len(contains)} 对")
    print(f"独有: theme {len(only['theme'])} / ths {len(only['ths'])} / em {len(only['em'])}")
    if same:
        print("同名样例:", "、".join(x["name"] for x in same[:8]))
    if contains:
        print("包含样例:", "；".join(f"{x['short']}⊂{x['long']}" for x in contains[:5]))

    if write:
        with io.open(OUT, "w", encoding="utf-8", newline="") as f:
            f.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        print(f"已写入 {OUT.relative_to(ROOT)} ({OUT.stat().st_size} 字节)")
    else:
        print("未写盘（加 --write 落盘）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
