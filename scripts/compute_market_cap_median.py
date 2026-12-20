# -*- coding: utf-8 -*-
"""推荐票市值中位数（用户 12-20 拍板保留的唯一市值指标）。

口径：读 data/focus_ledger/*.jsonl 的 model 三档（主线/活跃/潜伏）推荐票，
按日取 stocks[].float_mv（亿元，当日收盘后腾讯行情写入），算当日中位数与覆盖率。
历史无 float_mv 的日期跳过，不回填；缺字段不算 0。
"""
import glob
import io
import json
import os
import statistics
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def main():
    days = []
    for fn in sorted(glob.glob('data/focus_ledger/*.jsonl')):
        for line in io.open(fn, encoding='utf-8'):
            if not line.strip():
                continue
            doc = json.loads(line)
            vals = []
            total = 0
            for rows in (doc.get('model') or {}).values():
                for r in rows or []:
                    for s in r.get('stocks') or []:
                        total += 1
                        mv = s.get('float_mv')
                        if isinstance(mv, (int, float)) and mv > 0:
                            vals.append(float(mv))
            if vals:
                days.append({
                    'date': doc.get('date'),
                    'stocks': total,
                    'covered': len(vals),
                    'coverage_pct': round(100.0 * len(vals) / total, 1) if total else None,
                    'median_float_mv_yi': round(statistics.median(vals), 2),
                })
    out = {
        'computed_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'unit': '亿元（流通市值）',
        'note': '仅统计 model 三档推荐票中带 float_mv 的记录；无字段的日期不出现，不回填历史',
        'days': days,
        'latest': days[-1] if days else None,
    }
    os.makedirs('data/gate_metrics', exist_ok=True)
    with io.open('data/gate_metrics/market_cap_median.json', 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out['latest'], ensure_ascii=False) if days else 'no float_mv data yet')


if __name__ == '__main__':
    main()
