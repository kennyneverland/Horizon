# -*- coding: utf-8 -*-
"""每日维护：发现矩阵新行名 → 按规则自动决定挂哪些题材 → 写入正式表。

设计原则（2026-12-06 用户拍定）：不靠人眼看像不像，靠可复现的规则。

判定不在这里：全部交给 src/processing/mainline_resolve.py 的 edges_for_row，
本脚本只负责编排（算占用、写表、留观察名单）。2026-12-09 之前这里自有一套
R1~R4，和运行时的 name/alias/prior 分层对不上：同一行「地产链(房地产)」，
这里判 4 条，运行时靠别名表能挂 5 条，写进表的边和早报实际用的边不同源。

edges_for_row 的分层（强到弱）：
  name     主名归一后相等                      conf 1.00
  alias    data/mainline_alias.json 人工确认    conf 1.00
  inner    行名括号内是一个题材                  conf 0.95
  contains 行名是题材名的一部分（核电→核能核电）  conf 0.90
  members  线的成员落在该题材里的比例            conf = 该比例
tier >= 1 视为 strong 写表；tier 0（比例 0.30~0.60）只进观察名单。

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
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.processing.mainline_resolve import (  # noqa: E402
    edges_for_row, line_fingerprint, load_aliases, row_keys,
)

SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')
HIST = os.path.join(ROOT, 'log', 'mainline_lines_history.json')
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
PEND = os.path.join(ROOT, 'log', 'mainline_map_pending.json')

def run_for_line(line, themes, taken, anchored, aliases_doc):
    """该行能挂的题材，去掉已被别的行占用的那些。

    判定交给 edges_for_row，这里只做编排：维护占用集合、把结果摊成打印用的
    形状。占用是全局状态（一个题材只能挂一行），所以过滤留在这一层。
    """
    fingerprint, src = line_fingerprint(line, themes)
    prior = {'lines': {line: sorted(anchored)}} if anchored else None
    rows = [
        {'theme': r['theme'], 'conf': r['conf'], 'rule': r['via'], 'tier': r['tier']}
        for r in edges_for_row(line, themes, aliases_doc, prior)
        if r['theme'] not in taken
    ]
    return rows, src, len(fingerprint)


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
    aliases_doc = load_aliases(os.path.join(ROOT, 'data', 'mainline_alias.json'))
    if not aliases_doc:
        print('[warn] data/mainline_alias.json 读不到，人工确认的边这次不参与判定')

    taken = set()
    for items in lines.values():
        taken.update(items)

    if one:
        anchored = set(lines.get(one) or [])
        rows, src, n = run_for_line(one, themes, taken, anchored, aliases_doc)
        print('=== %s   keys=%s   fingerprint=%s(%d codes)   candidates %d' % (
            one, row_keys(one), src, n, len(rows)))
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
        rows, src, n = run_for_line(line, themes, taken, anchored, aliases_doc)
        strong = [r for r in rows if r['tier'] >= 1]
        weak = [r for r in rows if r['tier'] == 0]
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
