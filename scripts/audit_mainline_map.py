# -*- coding: utf-8 -*-
"""主线映射表的出表回验：入表有规则，这张脚本管“挂错了怎么发现”。

背景：maintain_mainline_map.py 只管挂上，不管挂错。挂错比不挂更糟——
早报会把不属于这条线的题材当成主线状态展示。本脚本用可算的数据反向校验。

三个指标（2026-12-06 先落能算的，缺口写清楚）：

  A 容量约束（硬指标，不需要涨停名单）
      行挂的题材成员并集 < 该行历史单日最高涨停家数  -> IMPOSSIBLE
      涨停股一定是某个题材的成员，并集不够大就铁定漏挂。这是充分条件，
      不满足说明一定错，满足了也不能说明对。

  B 抽样覆盖（focus_ledger 的 sector 字段）
      当日个股的题材标签落在 mainline_map 题材集合里的比例。
      样本很小（每天 15 只），只看趋势不看绝对值。

  C lianban 题材对账（market_history 的 kpi._themes）
      lianban 自己报的题材涨停家数，其题材名能否在 pool 里找到。
      找不到说明两套命名又在分叉，是漏挂的上游信号。

已知数据缺口（2026-12-06）：
  data/zt_pool/*.json 的 rows 全为 0，逐只涨停名单没有；
  market_history 的 lhb[].sector/theme 全为 null。
  所以现在算不出真正的“漏挂率 = 题材成员当日涨停数 / 矩阵该行家数”，
  等 zt_pool 有数据再接。

用法：
    python scripts/audit_mainline_map.py
    python scripts/audit_mainline_map.py --json
退出码：有 IMPOSSIBLE 行返回 1。
"""

import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')
MH = os.path.join(ROOT, 'data', 'market_history')
FL = os.path.join(ROOT, 'data', 'focus_ledger')
OUT = os.path.join(ROOT, 'log', 'mainline_map_audit.jsonl')


def codes_of(obj):
    out = set()
    for m in (obj or {}).get('members') or []:
        c = str(m.get('code') or '').strip()
        if len(c) == 6:
            out.add(c)
    return out


def main(argv):
    as_json = '--json' in argv
    pool = json.load(io.open(POOL, encoding='utf-8'))
    themes = pool['themes']
    mp = json.load(io.open(MAP, encoding='utf-8'))
    lines = mp['lines']

    snap = json.load(io.open(SNAP, encoding='utf-8'))
    snap_lines = snap.get('lines') or {}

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
    rows.sort(key=lambda r: (r['flag'] != 'IMPOSSIBLE', r['capacity_ratio'] or 9e9))

    # ---------- B 抽样覆盖 ----------
    mapped_names = set()
    for items in lines.values():
        mapped_names.update(items)
    fl_total = 0
    fl_hit = 0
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
                    if s in mapped_names:
                        fl_hit += 1
                    else:
                        fl_miss[s] = fl_miss.get(s, 0) + 1
    fl_rate = (float(fl_hit) / fl_total) if fl_total else None

    # ---------- C lianban 题材对账 ----------
    pool_names = set(themes.keys())
    lb_total = 0
    lb_hit = 0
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
            if n in pool_names:
                lb_hit += 1
            else:
                lb_miss[n] = lb_miss.get(n, 0) + 1
    lb_rate = (float(lb_hit) / lb_total) if lb_total else None

    payload = {
        'updated': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
        'capacity': rows,
        'impossible_lines': impossible,
        'sample_coverage': {
            'source': 'data/focus_ledger/*.jsonl sector',
            'total': fl_total, 'hit': fl_hit,
            'rate': round(fl_rate, 4) if fl_rate is not None else None,
            'top_missed': sorted(fl_miss.items(), key=lambda kv: -kv[1])[:15],
        },
        'lianban_theme_match': {
            'source': 'data/market_history kpi._themes',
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
        print('A. capacity (members of mounted themes vs peak daily limit-ups)')
        print('   %-22s %6s %8s %6s %8s  %s' % ('line', 'themes', 'members', 'peak', 'ratio', 'flag'))
        for r in rows[:24]:
            print('   %-22s %6d %8d %6d %8s  %s' % (
                r['line'], r['themes'], r['members'], r['peak_limit_up'],
                r['capacity_ratio'] if r['capacity_ratio'] is not None else '-', r['flag']))
        print('')
        print('B. sample coverage (focus_ledger sector)')
        print('   %d/%d = %s' % (fl_hit, fl_total,
                                  ('%.1f%%' % (fl_rate * 100)) if fl_rate is not None else 'n/a'))
        if fl_miss:
            print('   top missed:', ', '.join('%s x%d' % (k, v) for k, v in sorted(
                fl_miss.items(), key=lambda kv: -kv[1])[:10]))
        print('')
        print('C. lianban theme name match (kpi._themes vs pool)')
        print('   %d/%d = %s' % (lb_hit, lb_total,
                                  ('%.1f%%' % (lb_rate * 100)) if lb_rate is not None else 'n/a'))
        if lb_miss:
            print('   top missed:', ', '.join('%s x%d' % (k, v) for k, v in sorted(
                lb_miss.items(), key=lambda kv: -kv[1])[:10]))
        print('')
        print('written:', OUT)

    return 1 if impossible else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
