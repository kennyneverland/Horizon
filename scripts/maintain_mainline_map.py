# -*- coding: utf-8 -*-
"""每日维护：发现矩阵新行名 → 按规则自动决定挂哪些题材 → 写入正式表。

设计原则（2026-12-06 用户拍定）：不靠人眼看像不像，靠可复现的规则。

入表规则：
  R0  行名带括号时，括号内与括号外都当别名参与字面匹配
      （数字经济(量子科技) → 别名 数字经济 / 量子科技）
  R1  别名 == 题材名                          -> 挂，conf 1.00
  R2  别名 ⊂ 题材名（军工 ⊂ 军工电子）           -> 挂，conf 0.90
  R3  线的成员落在该题材里的比例 >= 0.60        -> 挂，conf = 该比例
  R4  比例 0.30~0.60                           -> 挂但打 low_conf，进观察名单
  R5  其余                                    -> 不挂

R3 的方向是「线的成员有多少在该题材里」，不是反过来：
  固态电池线 40 家全在电池化学品里 -> 1.00，挂上（对）
  算力线 100 家里只有 20 家在 VPN 里 -> 0.20，不挂（对）
反向算会把 VPN 抬到 1.00（VPN 全在算力里），这是 2026-12-06 实测踩到的假阳性。
也不能用并集指纹：线挂了 30 个题材时并集会膨胀，任何小题材都能被覆盖 100%。

线的成员来源：池里有同名题材（或别名）就用它，否则用该线已挂题材的成员并集。
两者都没有时（池里无此名且无已挂题材）只能靠 R1/R2 字面命中，脚本会提示。

用法：
  python scripts/maintain_mainline_map.py            # dry-run，只打印
  python scripts/maintain_mainline_map.py --apply    # 写回 data/mainline_map.json
  python scripts/maintain_mainline_map.py --line 固态电池   # 测某个假设的新行名
"""

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')
HIST = os.path.join(ROOT, 'log', 'mainline_lines_history.json')
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
PEND = os.path.join(ROOT, 'log', 'mainline_map_pending.json')

OV_STRONG = 0.60
OV_WEAK = 0.30


def aliases(line):
    """行名及其括号内/外变体，长名在前。"""
    out = [line]
    for lp, rp in (('(', ')'), ('（', '）')):
        if lp in line and rp in line:
            head, tail = line.split(lp, 1)
            inner = tail.rsplit(rp, 1)[0]
            for piece in (head.strip(), inner.strip()):
                if piece and piece not in out:
                    out.append(piece)
    return out


def codes_of(obj):
    out = set()
    for m in (obj or {}).get('members') or []:
        c = str(m.get('code') or '').strip()
        if len(c) == 6:
            out.add(c)
    return out


def line_members(line, themes, anchored):
    """线自身的成员指纹：优先同名/别名题材，其次已挂题材并集。"""
    for al in aliases(line):
        if al in themes:
            c = codes_of(themes.get(al))
            if c:
                return c, 'pool:' + al
    acc = set()
    for t in anchored:
        acc |= codes_of(themes.get(t))
    return acc, ('anchored' if acc else 'none')


def decide(line, name, themes, lc, alts):
    """返回 (conf, rule) 或 (0, None)。"""
    for al in alts:
        if al == name:
            return 1.0, 'R1_exact'
    for al in alts:
        if al in name:
            return 0.90, 'R2_contains'
    if not lc:
        return 0.0, None
    tc = codes_of(themes.get(name))
    if not tc:
        return 0.0, None
    ratio = len(tc & lc) / float(len(lc))
    if ratio >= OV_STRONG:
        return round(ratio, 3), 'R3_members'
    if ratio >= OV_WEAK:
        return round(ratio, 3), 'R4_low_conf'
    return 0.0, None


def run_for_line(line, themes, taken, anchored):
    lc, src = line_members(line, themes, anchored)
    alts = aliases(line)
    rows = []
    for name in themes:
        if name in taken:
            continue
        conf, rule = decide(line, name, themes, lc, alts)
        if not conf:
            continue
        rows.append({'theme': name, 'conf': conf, 'rule': rule})
    rows.sort(key=lambda r: (-r['conf'], r['theme']))
    return rows, src, len(lc)


def main(argv):
    apply_ = '--apply' in argv
    one = None
    if '--line' in argv:
        i = argv.index('--line')
        one = argv[i + 1] if i + 1 < len(argv) else None

    pool = json.load(io.open(POOL, encoding='utf-8'))
    cur = json.load(io.open(MAP, encoding='utf-8'))
    themes = pool['themes']
    lines = cur['lines']

    taken = set()
    for items in lines.values():
        taken.update(items)

    if one:
        anchored = set(lines.get(one) or [])
        rows, src, n = run_for_line(one, themes, taken, anchored)
        print('=== %s   aliases=%s   fingerprint=%s(%d codes)   candidates %d' % (
            one, aliases(one), src, n, len(rows)))
        if src == 'none':
            print('    [池中无同名/别名题材、表里也无已挂题材，只能靠 R1/R2 字面命中]')
        for r in rows[:30]:
            print('  %.2f  %-20s %s' % (r['conf'], r['theme'], r['rule']))
        return 0

    snap = json.load(io.open(SNAP, encoding='utf-8'))
    hist = {'dates': [], 'lines': {}}
    if os.path.exists(HIST):
        try:
            h = json.load(io.open(HIST, encoding='utf-8'))
            hist = {'dates': h.get('dates') or [], 'lines': h.get('lines') or {}}
        except Exception:  # noqa: BLE001
            pass
    for d in snap.get('dates') or []:
        if d not in hist['dates']:
            hist['dates'].append(d)
        for name, series in (snap.get('lines') or {}).items():
            if d in series:
                hist['lines'].setdefault(name, {}).setdefault(d, series[d])

    unmapped = sorted(set(hist['lines'].keys()) - set(lines.keys()))
    print('matrix rows: %d   mapped lines: %d   unmapped rows: %d' % (
        len(hist['lines']), len(lines), len(unmapped)))

    pending = []
    total_new = 0
    for line in unmapped:
        anchored = set(lines.get(line) or [])
        rows, src, n = run_for_line(line, themes, taken, anchored)
        strong = [r for r in rows if r['rule'] in ('R1_exact', 'R2_contains', 'R3_members')]
        weak = [r for r in rows if r['rule'] == 'R4_low_conf']
        hot = sum(1 for v in hist['lines'].get(line, {}).values() if v)
        print('')
        print('--- %-22s hot %d/%d  fp=%s(%d)  strong %d  weak %d' % (
            line, hot, len(hist['lines'].get(line, {})), src, n, len(strong), len(weak)))
        for r in strong[:10]:
            print('      %.2f  %-18s %s' % (r['conf'], r['theme'], r['rule']))
        if weak:
            print('      weak: %s' % ', '.join('%s %.2f' % (r['theme'], r['conf']) for r in weak[:8]))
        if apply_ and strong:
            lines[line] = [r['theme'] for r in strong]
            taken.update(lines[line])
            total_new += len(strong)
        pending.append({'line': line, 'hot_days': hot, 'fingerprint': src,
                        'strong': strong, 'weak': weak})

    os.makedirs(os.path.dirname(PEND), exist_ok=True)
    io.open(PEND, 'w', encoding='utf-8', newline='').write(json.dumps({
        'updated': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
        'snapshot_built': snap.get('built'),
        'unmapped': unmapped,
        'rows': pending,
    }, ensure_ascii=False, indent=1) + '\n')

    if apply_ and total_new:
        io.open(MAP, 'w', encoding='utf-8', newline='').write(
            json.dumps(cur, ensure_ascii=False, indent=2) + '\n')
        print('')
        print('APPLIED: +%d themes' % total_new)
    elif not apply_:
        print('')
        print('dry-run, data/mainline_map.json untouched')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
