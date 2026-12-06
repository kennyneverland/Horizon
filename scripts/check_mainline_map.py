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

    if as_json:
        print(json.dumps({
            'lines': len(lines),
            'mounts': mounts,
            'names': len(names),
            'valid_names': valid,
            'pool_themes': total,
            'coverage': round(cov, 4),
            'missing': [{'line': l, 'theme': n} for l, n in missing],
        }, ensure_ascii=False, indent=1))
    else:
        print('mainline_map version: %s' % m.get('version'))
        print('lines: %d   mounts: %d   unique names: %d' % (len(lines), mounts, len(names)))
        print('pool themes: %d' % total)
        print('valid names: %d   coverage: %d/%d = %.1f%%' % (valid, valid, total, cov * 100))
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
