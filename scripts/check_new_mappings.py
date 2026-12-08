#!/usr/bin/env python3
"""apply 之后，只看本次变更的行有没有挂错。

audit_mainline_map.py 看全表，这里看增量。为什么要分开：
既有的 BLIND 是历史账（2026-12-08 实测有一条：数字经济(量子科技)
当日 6 家涨停，挂的“量子科技”一个都解释不了）。全表阻塞会让这个检查
一上线就永远红，跟没有一样；而只管新行，才是它该干的事。

用法：
    python scripts/check_new_mappings.py \\
        --before /tmp/map_before.json --after data/mainline_map.json --audit /tmp/audit.json

退出码：变更行里有 BLIND 或 IMPOSSIBLE 返 1；否则 0。
"""

from __future__ import annotations

import argparse
import json
import sys


def _lines(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return (json.load(fh) or {}).get("lines") or {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="只检查新挂的行有没有挂错")
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--audit", required=True)
    args = ap.parse_args(argv)

    before = _lines(args.before)
    after = _lines(args.after)
    changed = sorted(k for k in after if before.get(k) != after.get(k))

    with open(args.audit, encoding="utf-8") as fh:
        audit = json.load(fh) or {}
    blind = set((audit.get("leak_rate") or {}).get("blind_lines") or [])
    impossible = set(audit.get("impossible_lines") or [])

    print("changed lines: %s" % (changed or "(none)"))
    print("blind: %s" % (sorted(blind) or "(none)"))
    print("impossible: %s" % (sorted(impossible) or "(none)"))

    if not changed:
        print("no mapping changed, nothing to audit")
        return 0

    bad = [k for k in changed if k in blind or k in impossible]
    if bad:
        print("::error::新挂的映射经不起当日涨停反验：%s" % ", ".join(bad))
        return 1

    print("every changed line explains at least one of today's limit-ups")
    return 0


if __name__ == "__main__":
    sys.exit(main())
