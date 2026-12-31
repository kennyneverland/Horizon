# -*- coding: utf-8 -*-
"""主线映射表的出表回验：入表有规则，这张脚本管“挂错了怎么发现”。

背景：maintain_mainline_map.py 只管挂上，不管挂错。挂错比不挂更糟——
早报会把不属于这条线的题材当成主线状态展示。本脚本用可算的数据反向校验。

四个指标：

  A 容量约束（不需要涨停名单）
      行挂的题材成员并集 < 该行历史单日最高涨停家数  -> IMPOSSIBLE
      涨停股一定是某个题材的成员，并集不够大就铁定漏挂。

  B 抽样覆盖（focus_ledger 的 sector）
      当日个股的题材标签落在 mainline_map 题材集合里的比例，按中文名归一化。

  C lianban 题材对账（market_history 的 kpi._themes）
      lianban 自报的题材名能否在 pool 里找到，同样先归一化。

  D 真实漏挂率（data/zt_pool 逐只涨停名单，2026-12-06 修好字段后才可用）
      行挂的题材成员 ∩ 当日涨停股  /  矩阵该行当日家数
      explained=0 且该行今日有涨停  -> BLIND（映射一只涨停股都解释不了）

名归一化：去括号、去“概念/板块/指数/行业”后缀。
theme_aliases.json 是英文别名（ai compute -> 算力概念），对中文变体无效，所以不用它。

用法：
    python scripts/audit_mainline_map.py
    python scripts/audit_mainline_map.py --json
    python scripts/audit_mainline_map.py --date 2026-12-04
退出码：有 IMPOSSIBLE 或 BLIND 行返回 1。
"""

import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from src.processing.theme_key import unescape_markdown_label  # noqa: E402
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')
MH = os.path.join(ROOT, 'data', 'market_history')
FL = os.path.join(ROOT, 'data', 'focus_ledger')
ZT = os.path.join(ROOT, 'data', 'zt_pool')
OUT = os.path.join(ROOT, 'log', 'mainline_map_audit.jsonl')

SUFFIX = ('\u6982\u5ff5', '\u677f\u5757', '\u6307\u6570', '\u884c\u4e1a')
_BRACKET = re.compile(r'[\uff08(][^\uff09)]*[\uff09)]')


def norm(name):
    """\u673a\u5668\u4eba\u6982\u5ff5 -> \u673a\u5668\u4eba\uff1bPCB\u6982\u5ff5 -> PCB\uff1b\u6570\u5b57\u7ecf\u6d4e(\u91cf\u5b50\u79d1\u6280) -> \u6570\u5b57\u7ecf\u6d4e\u3002"""
    if not name:
        return ''
    n = _BRACKET.sub('', unescape_markdown_label(name)).strip()
    for s in SUFFIX:
        if n.endswith(s) and len(n) > len(s):
            n = n[:-len(s)]
    return n.strip()


def codes_of(obj):
    out = set()
    for m in (obj or {}).get('members') or []:
        c = str(m.get('code') or '').strip()
        if len(c) == 6:
            out.add(c)
    return out


def load_zt(date):
    p = os.path.join(ZT, date + '.json')
    if not os.path.exists(p):
        return None
    d = json.load(io.open(p, encoding='utf-8'))
    return d.get('rows') or []


def main(argv):
    as_json = '--json' in argv
    date = None
    if '--date' in argv:
        i = argv.index('--date')
        date = argv[i + 1] if i + 1 < len(argv) else None

    pool = json.load(io.open(POOL, encoding='utf-8'))
    themes = pool['themes']
    mp = json.load(io.open(MAP, encoding='utf-8'))
    lines = mp['lines']

    snap = json.load(io.open(SNAP, encoding='utf-8'))
    snap_lines = snap.get('lines') or {}
    # snapshot 的日期是 MM-DD，zt_pool 的文件名是 YYYY-MM-DD，两套要用不同键。
    if not date:
        files = sorted(glob.glob(os.path.join(ZT, '*.json')))
        if files:
            date = os.path.basename(files[-1])[:-5]
        else:
            dates = snap.get('dates') or []
            date = dates[0] if dates else None
    snap_key = date[5:] if (date and len(date) == 10) else date

    # ---------- A 容量约束 ----------
    rows = []
    impossible = []
    for line, mounts in lines.items():
        series = snap_lines.get(line) or {}
        peak = max(series.values()) if series else 0
        acc = set()
        for t in mounts:
            acc |= codes_of(themes.get(t))
        members = len(acc)
        ratio = (float(members) / peak) if peak else None
        flag = 'IMPOSSIBLE' if (peak and members < peak) else ('OK' if peak else 'NO_MATRIX_DATA')
        if flag == 'IMPOSSIBLE':
            impossible.append(line)
        rows.append({
            'line': line, 'themes': len(mounts), 'members': members,
            'peak_limit_up': peak, 'capacity_ratio': round(ratio, 2) if ratio else None,
            'flag': flag,
        })

    # ---------- D 真实漏挂率 ----------
    zt = load_zt(date) if date else None
    blind = []
    d_rows = []
    if zt is not None:
        zt_codes = set()
        for r in zt:
            c = str(r.get('code') or '').strip()
            if len(c) == 6:
                zt_codes.add(c)
        for line, mounts in lines.items():
            today = (snap_lines.get(line) or {}).get(snap_key, 0)
            if not today:
                continue
            acc = set()
            for t in mounts:
                acc |= codes_of(themes.get(t))
            explained = len(acc & zt_codes)
            rate = float(explained) / today if today else None
            flag = 'BLIND' if explained == 0 else ('LOW' if rate is not None and rate < 0.5 else 'OK')
            if flag == 'BLIND':
                blind.append(line)
            d_rows.append({
                'line': line, 'matrix_today': today,
                'explained': explained,
                'rate': round(rate, 3) if rate is not None else None,
                'flag': flag,
            })
        d_rows.sort(key=lambda r: (r['rate'] if r['rate'] is not None else 9, r['line']))

    rows.sort(key=lambda r: (r['flag'] != 'IMPOSSIBLE', r['capacity_ratio'] or 9e9))

    # ---------- B 抽样覆盖（归一化后） ----------
    mapped_norm = set(norm(n) for n in set(x for v in lines.values() for x in v))
    fl_total = fl_hit = 0
    fl_miss = {}
    for p in sorted(glob.glob(os.path.join(FL, '*.jsonl'))):
        for ln in io.open(p, encoding='utf-8'):
            ln = ln.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            for _g, items in (rec.get('lianban') or {}).items():
                for it in items or []:
                    s = it.get('sector')
                    if not s:
                        continue
                    fl_total += 1
                    if norm(s) in mapped_norm:
                        fl_hit += 1
                    else:
                        fl_miss[s] = fl_miss.get(s, 0) + 1
    fl_rate = (float(fl_hit) / fl_total) if fl_total else None

    # ---------- C lianban 题材对账（归一化后） ----------
    pool_norm = set(norm(n) for n in themes.keys())
    lb_total = lb_hit = 0
    lb_miss = {}
    for p in sorted(glob.glob(os.path.join(MH, '*.json'))):
        try:
            d = json.load(io.open(p, encoding='utf-8'))
        except Exception:  # noqa: BLE001
            continue
        for t in ((d.get('kpi') or {}).get('_themes') or []):
            n = t.get('name')
            if not n:
                continue
            lb_total += 1
            if norm(n) in pool_norm:
                lb_hit += 1
            else:
                lb_miss[n] = lb_miss.get(n, 0) + 1
    lb_rate = (float(lb_hit) / lb_total) if lb_total else None

    payload = {
        'updated': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
        'date': date,
        'capacity': rows,
        'impossible_lines': impossible,
        'leak_rate': {
            'source': 'data/zt_pool/%s.json' % date,
            'zt_rows': len(zt) if zt is not None else None,
            'rows': d_rows,
            'blind_lines': blind,
        },
        'sample_coverage': {
            'source': 'data/focus_ledger/*.jsonl sector, normalized',
            'total': fl_total, 'hit': fl_hit,
            'rate': round(fl_rate, 4) if fl_rate is not None else None,
            'top_missed': sorted(fl_miss.items(), key=lambda kv: -kv[1])[:15],
        },
        'lianban_theme_match': {
            'source': 'data/market_history kpi._themes, normalized',
            'total': lb_total, 'hit': lb_hit,
            'rate': round(lb_rate, 4) if lb_rate is not None else None,
            'top_missed': sorted(lb_miss.items(), key=lambda kv: -kv[1])[:15],
        },
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, 'a', encoding='utf-8', newline='') as f:
        f.write(json.dumps(payload, ensure_ascii=False) + '\n')

    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print('date: %s   zt_pool rows: %s' % (date, len(zt) if zt is not None else 'n/a'))
        print('')
        print('D. leak rate (mounted members hitting that day limit-ups / matrix count)')
        if d_rows:
            print('   %-22s %6s %9s %6s  %s' % ('line', 'matrix', 'explained', 'rate', 'flag'))
            for r in d_rows:
                print('   %-22s %6d %9d %6s  %s' % (
                    r['line'], r['matrix_today'], r['explained'],
                    r['rate'] if r['rate'] is not None else '-', r['flag']))
        else:
            print('   no zt_pool file for this date')
        print('')
        print('A. capacity (members vs peak daily limit-ups)')
        for r in rows:
            print('   %-22s members=%4d peak=%3d ratio=%s %s' % (
                r['line'], r['members'], r['peak_limit_up'],
                r['capacity_ratio'] if r['capacity_ratio'] is not None else '-', r['flag']))
        print('')
        print('B. sample coverage (normalized): %d/%d = %s' % (
            fl_hit, fl_total, ('%.1f%%' % (fl_rate * 100)) if fl_rate is not None else 'n/a'))
        if fl_miss:
            print('   top missed:', ', '.join('%s x%d' % (k, v) for k, v in sorted(
                fl_miss.items(), key=lambda kv: -kv[1])[:10]))
        print('')
        print('C. lianban theme match (normalized): %d/%d = %s' % (
            lb_hit, lb_total, ('%.1f%%' % (lb_rate * 100)) if lb_rate is not None else 'n/a'))
        if lb_miss:
            print('   top missed:', ', '.join('%s x%d' % (k, v) for k, v in sorted(
                lb_miss.items(), key=lambda kv: -kv[1])[:10]))
        print('')
        print('written:', OUT)

    return 1 if (impossible or blind) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
