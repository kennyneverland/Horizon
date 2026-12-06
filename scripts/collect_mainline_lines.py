# -*- coding: utf-8 -*-
"""累积 lianban 主线矩阵用过的行名，用于校准 mainline_map 的线名。

为什么需要：矩阵的「行=题材」用的是 lianban 自己的一套主线大类名，与题材库的
759 个题材名是两套命名。2026-12-04 那 16 行里只有 PCB／机器人／数字经济 3 个
能对上题材库。mainline_map 的线名必须落在 lianban 实际会用的词上，否则
for_theme() 永远查不到。

输入：data/mainline_snapshot.json（存 10 天矩阵，lines = {行名: {日期: 涨停家数}}）
输出：log/mainline_lines_history.json（幂等累积，可重复跑）

用法：
    python scripts/collect_mainline_lines.py            # 追加并打印统计
    python scripts/collect_mainline_lines.py --report    # 只看统计不写
"""

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')
OUT = os.path.join(ROOT, 'log', 'mainline_lines_history.json')
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')


def load_history():
    if os.path.exists(OUT):
        try:
            return json.load(io.open(OUT, encoding='utf-8'))
        except Exception:  # noqa: BLE001
            pass
    return {'dates': [], 'lines': {}}


def main(argv):
    report_only = '--report' in argv
    snap = json.load(io.open(SNAP, encoding='utf-8'))
    dates = list(snap.get('dates') or [])
    lines = snap.get('lines') or {}

    hist = load_history()
    before = len(hist['dates'])
    added_dates = 0
    added_rows = 0

    for date in dates:
        if date not in hist['dates']:
            hist['dates'].append(date)
            added_dates += 1
        for name, series in lines.items():
            cnt = series.get(date)
            if cnt is None:
                continue
            rec = hist['lines'].setdefault(name, {})
            if date not in rec:
                rec[date] = cnt
                added_rows += 1

    hist['dates'] = sorted(set(hist['dates']))
    for name in hist['lines']:
        hist['lines'][name] = dict(sorted(hist['lines'][name].items()))

    if not report_only:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        payload = {
            'updated': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
            'dates': hist['dates'],
            'day_count': len(hist['dates']),
            'line_count': len(hist['lines']),
            'lines': hist['lines'],
        }
        io.open(OUT, 'w', encoding='utf-8', newline='').write(
            json.dumps(payload, ensure_ascii=False, indent=1) + '\n')

    # 统计
    cur = json.load(io.open(MAP, encoding='utf-8'))
    map_lines = set((cur.get('lines') or {}).keys())
    total = len(hist['dates'])
    print('days: %d (was %d, +%d)   rows added: %d' % (
        total, before, added_dates, added_rows))
    print('distinct line names seen: %d' % len(hist['lines']))
    print('')
    print('%-24s %6s %6s  %s' % ('line name', 'days', 'in_map', 'note'))
    ranked = sorted(hist['lines'].items(), key=lambda x: -len(x[1]))
    for name, rec in ranked:
        hot = sum(1 for v in rec.values() if v)
        print('%-24s %3d/%d %6s  hot_days=%d' % (
            name, len(rec), total, 'Y' if name in map_lines else '-', hot))

    seen = set(hist['lines'].keys())
    print('')
    print('map lines never seen in matrix (%d): %s' % (
        len(map_lines - seen), sorted(map_lines - seen)))
    unmapped = sorted(seen - map_lines)
    print('matrix rows with NO mapping (%d): %s' % (len(unmapped), unmapped))
    if unmapped:
        print('  -> 新增行先跑：python scripts/suggest_line_themes.py <行名>')
    # 首次出现的行名（相对上次运行）单独提示，用于发现矩阵扩容
    fresh = [n for n, rec in hist['lines'].items() if len(rec) == 1]
    if fresh:
        print('FIRST SEEN this run (%d): %s' % (len(fresh), fresh))

    if not report_only:
        print('written:', OUT)


if __name__ == '__main__':
    main(sys.argv[1:])
