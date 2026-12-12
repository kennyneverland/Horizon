"""美股映射表只读校验（第四批第 11 项）。

只做一件事：检查 data/us_movers_map.json 里引用的 A 股题材名，是否都还在
data/theme_pool/pool.json 里。对不上的列出来，不自动改、不写任何数据文件。

为什么需要它：us_movers.py 在映射命中题材名时静默取热度，题材一旦改名或下架，
热度就变成空值，页面上看不出来是「今天美股没动」还是「映射已经失效」。

用法：
    python scripts/check_us_movers_map.py            # 只读校验，失效项打到 stdout
    python scripts/check_us_movers_map.py --strict   # 有失效项时退出码 1

退出码默认恒为 0：这是只读体检，不该让每日流程变红。--strict 留给人工排查用。
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "data" / "us_movers_map.json"
POOL_PATH = ROOT / "data" / "theme_pool" / "pool.json"


def load_json(path: Path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def pool_theme_names(pool) -> set:
    """从 pool.json 提取题材名集合。兼容 dict / list 两种写法。"""
    themes = pool.get("themes") if isinstance(pool, dict) else pool
    names: set = set()
    if isinstance(themes, dict):
        names.update(themes.keys())
    elif isinstance(themes, list):
        for item in themes:
            if isinstance(item, str):
                names.add(item)
            elif isinstance(item, dict):
                for key in ("name", "theme", "title"):
                    val = item.get(key)
                    if val:
                        names.add(val)
                        break
    return names


def main(argv: list) -> int:
    strict = "--strict" in argv

    if not MAP_PATH.exists():
        print(f"映射表不存在：{MAP_PATH}")
        return 0 if not strict else 1
    if not POOL_PATH.exists():
        print(f"题材池不存在：{POOL_PATH}")
        return 0 if not strict else 1

    mapping = load_json(MAP_PATH)
    pool = load_json(POOL_PATH)

    code_map = mapping.get("map") or {}
    names = pool_theme_names(pool)

    # 题材名 -> 引用它的美股代码，便于定位是哪个代码的映射坏了
    refs: dict = {}
    for code, themes in code_map.items():
        if isinstance(themes, str):
            themes = [themes]
        for name in themes or []:
            refs.setdefault(name, []).append(code)

    missing = sorted(n for n in refs if n not in names)
    total_names = len(refs)
    ok_names = total_names - len(missing)

    print(
        f"us_movers_map: {len(code_map)} 个代码, {total_names} 个题材名; "
        f"pool: {len(names)} 个题材 (built_at={pool.get('built_at')})"
    )
    print(f"命中 {ok_names}/{total_names}")

    if not missing:
        print("全部命中，无失效映射")
        return 0

    print(f"失效 {len(missing)} 个（题材名已不在 pool.json）：")
    for name in missing:
        codes = ",".join(sorted(refs[name])[:5])
        print(f"  - {name}  <- {codes}")

    print("::warning::美股映射有失效题材名，热度会静默为空（本脚本只报不改）")
    return 1 if strict else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
