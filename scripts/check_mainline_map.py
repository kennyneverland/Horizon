# -*- coding: utf-8 -*-
"""校验 data/mainline_map.json 里的题材名是否都还在题材池里，并给出两个覆盖率。

为什么需要：lianban 一旦给题材改名，映射会静默失效——`MainlineState.for_theme()`
查不到就返回 None，早报里只是不显示主线状态，不报错、不告警。2026-12-06 实测
已有 6 个名字失效，就是静默丢的。

分母用 pool.json 的 themes（759 个），不是 theme_index 的 804 名字全集：后者含已下架
题材，查它看不出失效（那 6 个失效名在索引里仍找得到）。

两个覆盖率（2026-12-06 拆开，之前只报一个数会误导）：
  reachable_now   当期可达 = 矩阵当前各行挂的题材 / 759，说明今天能查多少
  reachable_all   累计可达 = 表里全部行名挂的题材 / 759，说明这套机制长期能覆盖多少
矩阵的行名每天按热度重排（实测过 16 行也出现过 17 行，光伏/电源被挤掉过），
所以累计可达才是判断要不要扩数据源的依据，它随 log/mainline_lines_history.json 增长。

dead line 拆两类：
  dormant    曾出现在矩阵里、现被挤掉，映射保留，回来直接复用
  preseeded  从未在矩阵出现，提前建好（如低空经济）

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
HIST = os.path.join(ROOT, 'log', 'mainline_lines_history.json')


def _resolved_count():
    """How many themes today's resolution reaches, or None if it failed.

    This is the number the digest actually acts on. The stored map is still
    worth auditing - a stale name in it is a real defect - but reporting only
    the stored figure made the script say 7.9% while production used 13.0%.
    """
    try:
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from src.processing.mainline_resolve import load_effective_map
    except Exception:  # noqa: BLE001 - a missing package is not an audit failure
        return None
    effective = load_effective_map()
    if effective is None:
        return None
    return sum(len(v) for v in (effective.get("lines") or {}).values())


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

    hist_lines = set()
    try:
        h = json.load(io.open(HIST, encoding='utf-8'))
        hist_lines = set((h.get('lines') or {}).keys())
    except Exception:  # noqa: BLE001
        pass

    dead_lines = sorted(set(lines.keys()) - snap_lines) if snap_lines else []
    dormant = sorted(set(dead_lines) & hist_lines)
    preseeded = sorted(set(dead_lines) - hist_lines)

    live_names = set()
    for k in (set(lines.keys()) & snap_lines):
        live_names.update(lines[k])
    reach_now = len(live_names)
    reach_now_cov = (float(reach_now) / total) if total else 0.0

    if as_json:
        print(json.dumps({
            'lines': len(lines),
            'mounts': mounts,
            'names': len(names),
            'valid_names': valid,
            'pool_themes': total,
            'coverage': round(cov, 4),
            'reachable_now': reach_now,
            'reachable_now_rate': round(reach_now_cov, 4),
            'reachable_all': valid,
            'reachable_all_rate': round(cov, 4),
            'dead_lines': dead_lines,
            'dormant_lines': dormant,
            'preseeded_lines': preseeded,
            'history_lines': len(hist_lines),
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
            print('REACHABLE now  : %d/%d = %.1f%%  (lines the matrix has today)' % (
                reach_now, total, reach_now_cov * 100))
            print('REACHABLE all  : %d/%d = %.1f%%  (every mapped line incl. dormant/preseeded)' % (
                valid, total, cov * 100))
            if dormant:
                print('  dormant (was in matrix, squeezed out, mapping kept): %s' % ', '.join(dormant))
            if preseeded:
                print('  preseeded (never in matrix yet): %s' % ', '.join(preseeded))
            print('  history lines tracked: %d' % len(hist_lines))
            resolved = _resolved_count()
            if resolved is not None:
                print('RESOLVED now   : %d/%d = %.1f%%  (what the digest actually uses)' % (
                    resolved, total, resolved / total * 100 if total else 0.0))
        if missing:
            print('')
            print('STALE NAMES (%d) - mapping silently dead:' % len(missing))
            for line, name in missing:
                print('  [%s] %s' % (line, name))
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
