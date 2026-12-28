# -*- coding: utf-8 -*-
"""主营闸门回看三项指标（PROGRESS §18）：carrier 占推荐票比例、涨停漏判率、资金承载标注覆盖率。

口径：
- 推荐票：`log/gate_shadow.jsonl` 当日出现过的去重代码（与 `data/morning_history` 当日最终上版
  股票代码逐一核对一致：12-18 均为 129 只）。票级判档：任一主题 benefit → benefit；
  否则任一主题 carrier → carrier；否则 drop。另给行级（推荐票×题材对）口径作对照。
- 涨停漏判：`data/zt_pool/<date>.json` 当日涨停/连板票中，在 `pool.json` 有题材映射的票；
  用 `src.ai.gate_shadow.classify` 按池内全部所属题材判档，票级为 drop 的计为漏判。
- 资金承载标注（2026-12-27 修订，供 --date 日跑；2026-12-28 起口径统一到 gate_shadow 四档）：
  只统计 `--date` 当日早报实际渲染的题材×个股行。分母 = 当日 `data/morning_history/<date>.json`
  中出现的 (theme, code) 对，且 `log/gate_shadow.jsonl` 当日判为 carrier 的行数；分子 = 当日
  summary-zh / morning_history / morning_card 文本中「主营无对应，属资金承载」出现次数。
  2026-12-28 起正文后缀只认 gate_shadow 四档 carrier（orchestrator 在记档时写
  `theme["carry_tier"]`）；`member_profile.carry_mark` 只作参考字段、不再驱动标签。
  `scan_files` 列出实际扫描到的文件（含 hits=0），用于确认扫描链路能读到当日新文件。
- 输出：`data/gate_metrics/<date>.json`；不带 `--date` 时默认北京时间当天。
"""
import argparse
import collections
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
from src.ai import gate_shadow as gs  # noqa: E402

LABEL = '主营无对应，属资金承载'
CST = timezone(timedelta(hours=8))


def stock_tier(tiers):
    if 'benefit' in tiers:
        return 'benefit'
    if 'carrier' in tiers:
        return 'carrier'
    if 'drop' in tiers:
        return 'drop'
    return 'unknown'


def member_code(member):
    m = re.search(r'[（(](\d{6})[）)]', str(member))
    return m.group(1) if m else None


def rendered_pairs(path):
    """当日早报实际渲染的 (theme, code) 对；文件不存在时返回空集。"""
    if not os.path.isfile(path):
        return set()
    try:
        data = json.load(io.open(path, encoding='utf-8'))
    except Exception:
        return set()
    pairs = set()
    for item in data.get('items') or []:
        for theme in item.get('themes') or []:
            name = str(theme.get('name') or '').strip()
            if not name:
                continue
            for member in theme.get('members') or []:
                code = member_code(member)
                if code:
                    pairs.add((name, code))
    return pairs


def scan_label_hits(date):
    """扫描当日早报相关文本，返回 (标注出现次数, 扫描文件清单)。

    扫描文件清单包含 hits=0 的文件：12-25 自检时还没有标注，但必须能看到
    扫描链路读到了当天的文件，而不是到了 12-28 才发现目录读错。
    """
    targets = []
    for d, suffix in (('docs/_posts', '.md'), ('data/morning_history', '.json'),
                      ('data/morning_card', '.json')):
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.startswith(date) and fn.endswith(suffix):
                    targets.append(os.path.join(d, fn))
    if os.path.isdir('outputs'):
        for fn in sorted(os.listdir('outputs')):
            if date in fn:
                p = os.path.join('outputs', fn)
                if os.path.isfile(p):
                    targets.append(p)

    hits = 0
    scan_files = []
    for path in targets:
        try:
            txt = io.open(path, encoding='utf-8', errors='ignore').read()
        except Exception:
            continue
        c = txt.count(LABEL)
        hits += c
        scan_files.append({'path': path, 'hits': c})
    return hits, scan_files


def main():
    parser = argparse.ArgumentParser(description='主营闸门回看三项指标')
    parser.add_argument('--date', default=None, help='统计日期 YYYY-MM-DD；默认北京时间当天')
    args = parser.parse_args()
    date = args.date or datetime.now(CST).strftime('%Y-%m-%d')
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', date):
        raise SystemExit('::error::--date 必须是 YYYY-MM-DD')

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
        d = str(r.get('date') or '')
        if d and d <= date:
            by_date[d].append(r)

    days = []
    for d in sorted(by_date):
        rs = by_date[d]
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
            'date': d,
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
    for d in sorted(by_date):
        zp = os.path.join('data', 'zt_pool', d + '.json')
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
            'date': d,
            'zt_total': len(zt_codes),
            'zt_in_pool_mapped': len(in_pool),
            'tier_counts_stock': dict(detail),
            'drop': len(drop_codes),
            'miss_rate_pct': round(100.0 * len(drop_codes) / len(in_pool), 2) if in_pool else None,
            'drop_codes': drop_codes,
            'source': zt.get('source') if isinstance(zt, dict) else None,
        })

    target_rows = by_date.get(date, [])
    tier_by_pair = {(str(r.get('theme')), str(r.get('code'))): r.get('tier') for r in target_rows}
    pairs = rendered_pairs(os.path.join('data', 'morning_history', date + '.json'))
    carrier_rows = sum(1 for p in pairs if tier_by_pair.get(p) == 'carrier')
    pool_carrier = sum(1 for r in target_rows if r.get('tier') == 'carrier')
    # 2026-12-28 口径统一（用户裁决）：版式上的「（主营无对应，属资金承载）」只认
    # gate_shadow 四档 carrier（主营词不中但行业在主导集合），由 orchestrator 记档时
    # 写 theme["carry_tier"]；carry_mark（画像最大具名业务占比 < 30%）只作参考字段，
    # 不再驱动标签。carrier_rows_label_rule 保留为历史对照，不参与验收。
    label_rule_rows = None
    try:
        from src.processing.member_profile import carry_mark  # noqa: PLC0415
        audit = json.load(io.open('log/member_profiles_audit.json', encoding='utf-8'))
        label_rule_rows = sum(1 for p in pairs if carry_mark(audit.get(p[1], '')) == '资金')
    except Exception:
        label_rule_rows = None
    label_hits, scan_files = scan_label_hits(date)
    coverage = {
        'date': date,
        'carrier_rows_total': carrier_rows,
        'labeled_rows': label_hits,
        'scan_files': scan_files,
        'coverage_pct': round(100.0 * label_hits / carrier_rows, 2) if carrier_rows else None,
        'carrier_rows_label_rule': label_rule_rows,
        'coverage_label_rule_pct': (round(100.0 * label_hits / label_rule_rows, 2) if label_rule_rows else None),
        'carrier_rows_pool_total': pool_carrier,
        'rendered_pairs': len(pairs),
        'note': 'carrier_rows_total 按 gate_shadow 四档 carrier 计，也是 2026-12-28 起正文后缀的唯一判据（theme["carry_tier"]==carrier）；carrier_rows_label_rule 为历史对照（carry_mark 画像主营占比<30%，仅参考字段、不再驱动标签）；12-29 起按统一口径验收',
    }

    def avg(key, arr):
        vals = [x[key] for x in arr if x.get(key) is not None]
        return round(sum(vals) / len(vals), 2) if vals else None

    summary = {
        'date': date,
        'computed_at': datetime.now(CST).strftime('%Y-%m-%d %H:%M:%S'),
        'rule_version': gs.RULE_VERSION,
        'sample': {'gate_shadow_dates': len(days), 'zt_pool_dates': len(zt_days),
                   'first_date': days[0]['date'] if days else None, 'last_date': days[-1]['date'] if days else None,
                   'coverage_date': date},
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
    out = os.path.join('data', 'gate_metrics', date + '.json')
    io.open(out, 'w', encoding='utf-8').write(json.dumps(summary, ensure_ascii=False, indent=1))
    print('WROTE', out)
    print('carrier_ratio stock avg=%s%% row avg=%s%% any_carrier=%s%% (threshold >=5%%)' % (summary['carrier_ratio']['avg_stock_pct'], summary['carrier_ratio']['avg_row_pct'], summary['carrier_ratio']['avg_any_carrier_pct']))
    print('limit_up_miss avg=%s%% (threshold <=10%%)' % summary['limit_up_miss']['avg_miss_pct'])
    print('label_coverage=%s%% (%d/%d) date=%s pool_carrier=%d rendered_pairs=%d scan_files=%d' % (coverage['coverage_pct'], coverage['labeled_rows'], coverage['carrier_rows_total'], date, coverage['carrier_rows_pool_total'], coverage['rendered_pairs'], len(coverage['scan_files'])))
    for d in days:
        print(' C', d['date'], 'rec', d['rec_codes'], 'stock_carrier', d['carrier_stock'], d['carrier_ratio_stock_pct'], 'row%', d['carrier_ratio_row_pct'], 'any', d['any_carrier_stock'])
    for d in zt_days:
        print(' Z', d['date'], 'zt', d['zt_total'], 'in_pool', d['zt_in_pool_mapped'], 'drop', d['drop'], d['miss_rate_pct'], d['tier_counts_stock'])


if __name__ == '__main__':
    main()
