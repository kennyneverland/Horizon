# -*- coding: utf-8 -*-
"""主营闸门回看三项指标（PROGRESS §18）：carrier 占推荐票比例、涨停漏判率、资金承载标注覆盖率。

口径（2026-12-19 首次计算）：
- 推荐票：`log/gate_shadow.jsonl` 当日出现过的去重代码（与 `data/morning_history` 当日最终上版
  股票代码逐一核对一致：12-18 均为 129 只）。票级判档：任一主题 benefit → benefit；
  否则任一主题 carrier → carrier；否则 drop。另给行级（推荐票×题材对）口径作对照。
- 涨停漏判：`data/zt_pool/<date>.json` 当日涨停/连板票中，在 `pool.json` 有题材映射的票；
  用 `src.ai.gate_shadow.classify` 按池内全部所属题材判档，票级为 drop 的计为漏判。
- 资金承载标注：carrier 行中带「主营无对应，属资金承载」的行数 / carrier 行总数；
  当前全仓未实现该标注，扫描 morning_history / gate_shadow / outputs 统计实际带标注行数。
"""
import collections
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
from src.ai import gate_shadow as gs  # noqa: E402

LABEL = '主营无对应，属资金承载'

def stock_tier(tiers):
    if 'benefit' in tiers:
        return 'benefit'
    if 'carrier' in tiers:
        return 'carrier'
    if 'drop' in tiers:
        return 'drop'
    return 'unknown'

def main():
    pool, prof, ind, terms = gs.build()
    cmap = collections.defaultdict(list)
    for th, e in pool.items():
        for m in e.get('members') or []:
            cmap[str(m.get('code'))].append(th)
    tops_cache = {}

    def theme_tops(th):
        if th not in tops_cache:
            ms = [str(m.get('code')) for m in ((pool.get(th) or {}).get('members') or [])]
            tops_cache[th] = gs.tops(ms, ind)
        return tops_cache[th]

    rows = [json.loads(x) for x in io.open('log/gate_shadow.jsonl', encoding='utf-8') if x.strip()]
    by_date = collections.defaultdict(list)
    for r in rows:
        by_date[r.get('date')].append(r)

    # 扫描文本中是否出现资金承载标注
    label_hits = 0
    scan_files = []
    for d in ('data/morning_history', 'outputs'):
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                p = os.path.join(d, fn)
                if os.path.isfile(p):
                    try:
                        txt = io.open(p, encoding='utf-8', errors='ignore').read()
                    except Exception:
                        continue
                    c = txt.count(LABEL)
                    if c:
                        label_hits += c
                        scan_files.append({'path': p, 'hits': c})

    days = []
    for date in sorted(by_date):
        rs = by_date[date]
        code_tiers = collections.defaultdict(list)
        for r in rs:
            code_tiers[str(r['code'])].append(r.get('tier'))
        rec_codes = sorted(code_tiers)
        st = {c: stock_tier(code_tiers[c]) for c in rec_codes}
        c_cnt = sum(1 for c in rec_codes if st[c] == 'carrier')
        row_total = len(rs)
        row_carrier = sum(1 for r in rs if r.get('tier') == 'carrier')
        any_carrier = sum(1 for c in rec_codes if 'carrier' in code_tiers[c])
        rec = {
            'date': date,
            'rec_codes': len(rec_codes),
            'tier_counts_stock': dict(collections.Counter(st.values())),
            'carrier_stock': c_cnt,
            'carrier_ratio_stock_pct': round(100.0 * c_cnt / len(rec_codes), 2) if rec_codes else None,
            'carrier_ratio_row_pct': round(100.0 * row_carrier / row_total, 2) if row_total else None,
            'any_carrier_stock': any_carrier,
            'carrier_rows': row_carrier,
        }
        days.append(rec)

    zt_days = []
    for date in sorted(by_date):
        zp = os.path.join('data', 'zt_pool', date + '.json')
        if not os.path.exists(zp):
            continue
        zt = json.load(io.open(zp, encoding='utf-8'))
        zt_rows = zt.get('rows') if isinstance(zt, dict) else zt
        zt_codes = []
        for x in zt_rows or []:
            c = str(x.get('code') or x.get('ticker') or '')
            if len(c) == 6 and c.isdigit() and c not in zt_codes:
                zt_codes.append(c)
        in_pool = [c for c in zt_codes if cmap.get(c)]
        drop_codes = []
        detail = collections.Counter()
        for c in in_pool:
            tiers = [gs.classify(th, c, prof, ind, terms, theme_tops(th)) for th in cmap[c]]
            t = stock_tier(tiers)
            detail[t] += 1
            if t == 'drop':
                drop_codes.append(c)
        zt_days.append({
            'date': date,
            'zt_total': len(zt_codes),
            'zt_in_pool_mapped': len(in_pool),
            'tier_counts_stock': dict(detail),
            'drop': len(drop_codes),
            'miss_rate_pct': round(100.0 * len(drop_codes) / len(in_pool), 2) if in_pool else None,
            'drop_codes': drop_codes,
            'source': zt.get('source') if isinstance(zt, dict) else None,
        })

    carrier_rows = sum(d['carrier_rows'] for d in days)
    coverage = {'carrier_rows_total': carrier_rows, 'labeled_rows': label_hits, 'scan_files': scan_files,
                'coverage_pct': round(100.0 * label_hits / carrier_rows, 2) if carrier_rows else None,
                'note': '全仓未实现「主营无对应，属资金承载」标注；按实际文本扫描统计'}

    def avg(key, arr):
        vals = [x[key] for x in arr if x.get(key) is not None]
        return round(sum(vals) / len(vals), 2) if vals else None

    summary = {
        'computed_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'rule_version': gs.RULE_VERSION,
        'sample': {'gate_shadow_dates': len(days), 'zt_pool_dates': len(zt_days),
                   'first_date': days[0]['date'] if days else None, 'last_date': days[-1]['date'] if days else None},
        'carrier_ratio': {
            'threshold_pct': '>=5 (20-day mean)',
            'avg_stock_pct': avg('carrier_ratio_stock_pct', days),
            'avg_row_pct': avg('carrier_ratio_row_pct', days),
            'avg_any_carrier_pct': round(100.0 * sum(d['any_carrier_stock'] for d in days) / max(1, sum(d['rec_codes'] for d in days)), 2),
            'days': days,
        },
        'limit_up_miss': {
            'threshold_pct': '<=10 (20-day mean)',
            'avg_miss_pct': avg('miss_rate_pct', zt_days),
            'days': zt_days,
        },
        'fund_label_coverage': coverage,
    }
    os.makedirs('data/gate_metrics', exist_ok=True)
    out = os.path.join('data', 'gate_metrics', '2026-12-19.json')
    io.open(out, 'w', encoding='utf-8').write(json.dumps(summary, ensure_ascii=False, indent=1))
    print('WROTE', out)
    print('carrier_ratio stock avg=%s%% row avg=%s%% any_carrier=%s%% (threshold >=5%%)' % (summary['carrier_ratio']['avg_stock_pct'], summary['carrier_ratio']['avg_row_pct'], summary['carrier_ratio']['avg_any_carrier_pct']))
    print('limit_up_miss avg=%s%% (threshold <=10%%)' % summary['limit_up_miss']['avg_miss_pct'])
    print('label_coverage=%s%% (%d/%d)' % (coverage['coverage_pct'], coverage['labeled_rows'], coverage['carrier_rows_total']))
    for d in days:
        print(' C', d['date'], 'rec', d['rec_codes'], 'stock_carrier', d['carrier_stock'], d['carrier_ratio_stock_pct'], 'row%', d['carrier_ratio_row_pct'], 'any', d['any_carrier_stock'])
    for d in zt_days:
        print(' Z', d['date'], 'zt', d['zt_total'], 'in_pool', d['zt_in_pool_mapped'], 'drop', d['drop'], d['miss_rate_pct'], d['tier_counts_stock'])

if __name__ == '__main__':
    main()
