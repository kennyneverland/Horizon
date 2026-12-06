# -*- coding: utf-8 -*-
"""给定一个 lianban 主线行名，从题材池里推荐可挂的题材。

为什么需要：矩阵行名会随行情变化（新增「固态电池」「低空经济」这类行）。
align_mainline_lines.py 的关键词是写死的，接不住新行名。这里给一个可重复的
推荐器，新行名出现时跑一次，人只做减法。

三层信号：
  1. 字面包含：行名在题材名里（华为→华为欧拉），或题材名在行名里
  2. 2-gram 重叠：处理「创新药」对「生物医药」这类近似词
  3. 成员重合：拿该行已挂题材的成员并集当语义指纹，找重合度高的未挂题材
     （华为→鸿蒙概念，字面一个共享字都没有，但成员高度重合）

用法：
    python scripts/suggest_line_themes.py 华为
    python scripts/suggest_line_themes.py --unmapped    # 扫矩阵里有、表里无的行
"""

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')


def grams(s):
    return set(s[i:i + 2] for i in range(max(0, len(s) - 1)))


def literal_score(line, theme):
    if line == theme:
        return 1.0
    if line in theme:
        return 0.90
    if theme in line:
        return 0.85
    a, b = grams(line), grams(theme)
    if not a or not b:
        return 0.0
    j = len(a & b) / float(len(a | b))
    return round(j * 0.8, 3) if j >= 0.34 else 0.0


def codes_of(theme_obj):
    out = set()
    for m in (theme_obj or {}).get('members') or []:
        c = str(m.get('code') or '').strip()
        if len(c) == 6:
            out.add(c)
    return out


def suggest(line, themes, taken, anchored):
    """anchored: 已挂到该线的题材名，用于算成员指纹。"""
    fingerprint = set()
    for name in anchored:
        fingerprint |= codes_of(themes.get(name))
    # 新行名常常本身就是题材名（固态电池、稀土永磁），此时用它自己的成员当指纹
    if not fingerprint and line in themes:
        fingerprint = codes_of(themes.get(line))

    rows = []
    for name, obj in themes.items():
        if name in taken:
            continue
        lit = literal_score(line, name)
        ov = 0.0
        if fingerprint:
            c = codes_of(obj)
            if c:
                ov = len(c & fingerprint) / float(len(c))
        score = max(lit, ov * 0.9)
        if score <= 0:
            continue
        rows.append((round(score, 3), name, lit, round(ov, 3), obj.get('total')))
    rows.sort(key=lambda x: -x[0])
    return rows


def main(argv):
    pool = json.load(io.open(POOL, encoding='utf-8'))
    cur = json.load(io.open(MAP, encoding='utf-8'))
    themes = pool['themes']
    lines = cur['lines']

    taken = set()
    for items in lines.values():
        taken.update(items)

    if '--unmapped' in argv:
        snap = json.load(io.open(SNAP, encoding='utf-8'))
        snap_lines = set(snap['lines'].keys())
        targets = sorted(snap_lines - set(lines.keys()))
        print('matrix rows with no mapping:', targets)
        return

    names = [a for a in argv if not a.startswith('-')]
    if not names:
        print('usage: suggest_line_themes.py <line> [...]  |  --unmapped')
        return

    for line in names:
        anchored = set(lines.get(line) or [])
        rows = suggest(line, themes, taken, anchored)
        print('=== %s   already mapped: %d   suggestions: %d' % (line, len(anchored), len(rows)))
        for score, name, lit, ov, mem in rows[:25]:
            tag = 'lit' if lit >= ov * 0.9 else 'members'
            print('  %.2f  %-18s (%s, mem=%s)' % (score, name, tag, mem))
        print('')


if __name__ == '__main__':
    main(sys.argv[1:])
