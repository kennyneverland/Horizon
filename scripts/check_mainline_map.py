# -*- coding: utf-8 -*-
"""校验 data/mainline_map.json 里的题材名是否都还在题材池里。

为什么需要：lianban 一旦给题材改名，映射会静默失效——`MainlineState.for_theme()`
查不到就返回 None，早报里只是不显示主线状态，不报错、不告警。2026-12-06 实测
已有 6 个名字失效，就是静默丢的。

分母用 pool.json 的 themes（759 个），不是 theme_index 的 804 名字全集：后者含已下架
题材，查它看不出失效（那 6 个失效名在索引里仍找得到）。

用法：
    python scripts/check_mainline_map.py           # 人读
    python scripts/check_mainline_map.py --json     # 机器读

退出码：有失效名返回 1，否则 0。
"""

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')


def load():
    m = json.load(io.open(MAP, encoding='utf-8'))
    p = json.load(io.open(POOL, encoding='utf-8'))
    lines = m.get('lines') or {}
    themes = (p.get('themes') or {})
    return m, lines, themes


def main(argv):
    as_json = '--json' in argv
    m, lines, themes = load()
    pool_names = set(themes.keys())

    mounts = 0
    names = set()
    missing = []  # (line, name)
    for line, items in lines.items():
        for name in items or []:
            mounts += 1
            names.add(name)
            if name not in pool_names:
                missing.append((line, name))

    valid = len(names) - len(set(n for _l, n in missing))
    total = len(pool_names)
    cov = (float(valid) / total) if total else 0.0

    # 线名也要校验：题材在池里不等于查得到状态，线名不在矩阵里一样是死的
    snap_lines = set()
    try:
        snap = json.load(io.open(SNAP, encoding='utf-8'))
        snap_lines = set((snap.get('lines') or {}).keys())
    except Exception:  # noqa: BLE001
        pass
    dead_lines = sorted(set(lines.keys()) - snap_lines) if snap_lines else []
    live_names = set()
    for k in (set(lines.keys()) & snap_lines):
        live_names.update(lines[k])
    reach = len(live_names)
    reach_cov = (float(reach) / total) if total else 0.0

    if as_json:
        print(json.dumps({
            'lines': len(lines),
            'mounts': mounts,
            'names': len(names),
            'valid_names': valid,
            'pool_themes': total,
            'coverage': round(cov, 4),
            'reachable': reach,
            'reachable_rate': round(reach_cov, 4),
            'dead_lines': dead_lines,
            'missing': [{'line': l, 'theme': n} for l, n in missing],
        }, ensure_ascii=False, indent=1))
    else:
        print('mainline_map version: %s' % m.get('version'))
        print('lines: %d   mounts: %d   unique names: %d' % (len(lines), mounts, len(names)))
        print('pool themes: %d' % total)
        print('valid names: %d   coverage: %d/%d = %.1f%%' % (valid, valid, total, cov * 100))
        if snap_lines:
            print('lines in matrix: %d   lines NOT in matrix: %d' % (
                len(set(lines.keys()) & snap_lines), len(dead_lines)))
            print('REACHABLE themes: %d/%d = %.1f%%  (only lines the matrix actually has)' % (
                reach, total, reach_cov * 100))
            if dead_lines:
                print('  dead lines (kept on purpose, never resolve): %s' % ', '.join(dead_lines))
        if missing:
            print('')
            print('STALE NAMES (%d) - mapping silently dead:' % len(missing))
            for line, name in missing:
                print('  [%s] %s' % (line, name))
            # 给出可能的改名候选，只提示不自动改
            for _line, name in missing:
                cand = [t for t in pool_names if name[:2] and name[:2] in t and t != name]
                cand = sorted(cand)[:6]
                if cand:
                    print('  -> %s maybe renamed to: %s' % (name, ', '.join(cand)))
        else:
            print('all names present')

    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
