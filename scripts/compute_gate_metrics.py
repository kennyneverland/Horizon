# -*- coding: utf-8 -*-
"""主营闸门回看三项指标（PROGRESS §18）：carrier 占推荐票比例、涨停漏判率、资金承载标注覆盖率。

口径：
- 推荐票：`log/gate_shadow.jsonl` 当日出现过的去重代码（与 `data/morning_history` 当日最终上版
  股票代码逐一核对一致：12-18 均为 129 只）。票级判档：任一主题 benefit → benefit；
  否则任一主题 carrier → carrier；否则 drop。另给行级（推荐票×题材对）口径作对照。
- 样本日（2027-01-01 起）：只收交易日（`market_calendar.is_session`，周末 + 工作日休市表）。
  休市日的影子记录（如 2026-12-12 周六、2027-01-01 元旦）不进 carrier 占比样本，跳过的
  日期记在 `sample.skipped_non_session_dates`。
- 涨停漏判：`data/zt_pool/<date>.json` 当日涨停/连板票中，在 `pool.json` 有题材映射的票；
  用 `src.ai.gate_shadow.classify` 按池内全部所属题材判档，票级为 drop 的计为漏判。
- 资金承载标注（2026-12-27 修订，供 --date 日跑；2026-12-28 起口径统一到 gate_shadow 四档；
  2026-12-29 起分母改为实际渲染成员行）：
  只统计 `--date` 当日早报实际渲染的题材×个股行。分母 = 当日 `data/morning_history/<date>.json`
  的 `rendered_pairs`（渲染时由 `_stock_lines` 收集，同题材去重不重印、neutral 方向不渲染的成员不计）
  中判为 carrier 的去重 (题材, 代码) 对数（2026-12-30 起按与渲染时 `annotate` 同一套
  `classify`/`tops` 口径复算，不再依赖 `log/gate_shadow.jsonl` 是否把该对写全；日志口径并列落
  `carrier_rows_logged` / `carrier_rows_log_gap` 作对照）；字段缺失时回退到全部 (theme, code) 对
  （denominator 标明 `morning_history_all_pairs_fallback`），原口径并列落 `carrier_rows_all_pairs` /
  `coverage_all_pairs_pct`；同题材索引行与「新增：…」名单不计入分母、不加后缀。分子（2026-12-30 起）
  = 当日早报 markdown 正文（docs/_posts、outputs）按「题材标题 + 含标注的成员行」解析出的去重
  (题材, 代码) 对与分母的交集个数，上限 100%；文本出现次数并列落 `labeled_occurrences` /
  `coverage_occurrences_pct` 作旧口径对照；正文标注了但不在分母的对照 `labeled_pairs_extra`，
  分母中未标注的对照 `carrier_pairs_unlabeled`；未扫到任何 markdown 正文时按对口径留空（None）。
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
from src.processing import market_calendar  # noqa: E402
from src.processing.theme_key import normalize_theme_label  # noqa: E402

LABEL = '主营无对应，属资金承载'
THEME_HEAD_RE = re.compile(r'^- \*\*(.+?)\*\*')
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
            name = normalize_theme_label(theme.get('name'))
            if not name:
                continue
            for member in theme.get('members') or []:
                code = member_code(member)
                if code:
                    pairs.add((name, code))
    return pairs


def actual_rendered_pairs(path):
    """当日早报正文实际渲染的 (题材, 代码) 对（morning_history.rendered_pairs，渲染时收集）。

    字段缺失（历史日期或渲染未落盘）返回 None，调用方回退到 morning_history 全部 (题材, 代码) 对。
    """
    if not os.path.isfile(path):
        return None
    try:
        data = json.load(io.open(path, encoding='utf-8'))
    except Exception:
        return None
    raw = data.get('rendered_pairs') if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return None
    pairs = set()
    for x in raw:
        if isinstance(x, (list, tuple)) and len(x) == 2:
            t, c = normalize_theme_label(x[0]), str(x[1] or '').strip()
            if t and len(c) == 6:
                pairs.add((t, c))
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


def extract_labeled_pairs(date):
    """从当日早报 markdown 正文解析带「主营无对应，属资金承载」的去重 (题材, 代码) 对。

    口径（2026-12-30 起）：题材标题行形如 ``- **题材名** · …``（顶格），成员行缩进且带六位代码；
    同对在多个文件/多行重复出现只算一次。没有扫到任何 .md 文件时返回 (None, [])，
    表示按对口径无法核对（缺失留空，不补 0）。
    """
    files = []
    for d in ('docs/_posts', 'outputs'):
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.startswith(date) and fn.endswith('.md'):
                    files.append(os.path.join(d, fn))
    if not files:
        return None, []
    pairs = set()
    for path in files:
        try:
            lines = io.open(path, encoding='utf-8', errors='ignore').read().splitlines()
        except Exception:
            continue
        cur = ''
        for line in lines:
            m = THEME_HEAD_RE.match(line)
            if m:
                cur = normalize_theme_label(m.group(1))
            if LABEL not in line:
                continue
            c = re.search(r'(?<!\d)(\d{6})(?!\d)', line)
            if c and cur:
                pairs.add((cur, c.group(1)))
    return pairs, files


def load_shadow_rows(path, date):
    """读影子记录，按日期归组；只收交易日样本（周末 + 工作日休市表）。

    2027-01-01 起：休市日的影子记录（2026-12-12 周六 881 行、2027-01-01 元旦
    527 行）不进 carrier 占比样本，否则非交易日会占掉均值里的一个样本日。
    返回 (by_date, skipped_dates)。
    """
    by_date = collections.defaultdict(list)
    skipped = set()
    for line in io.open(path, encoding='utf-8'):
        if not line.strip():
            continue
        r = json.loads(line)
        d = str(r.get('date') or '')
        if not d or d > date:
            continue
        if not market_calendar.is_session(d):
            skipped.add(d)
            continue
        by_date[d].append(r)
    return by_date, sorted(skipped)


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

    by_date, skipped_dates = load_shadow_rows('log/gate_shadow.jsonl', date)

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
    mh_path = os.path.join('data', 'morning_history', date + '.json')
    all_pairs = rendered_pairs(mh_path)
    actual_pairs = actual_rendered_pairs(mh_path)
    # 2026-12-29 用户裁决：分母改为「实际渲染成员行」——morning_history 的 rendered_pairs
    # （渲染时由 _stock_lines 收集，同题材去重不重印、neutral 方向不渲染的成员不计）；
    # 字段缺失（历史日期或渲染未落盘）回退到全部 (题材, 代码) 对，并在 denominator 标明。
    pairs = actual_pairs if actual_pairs is not None else all_pairs

    def is_carrier(pair):
        th, code = pair
        return gs.classify(th, code, prof, ind, terms, theme_tops(th)) == 'carrier'

    # 2026-12-30 修复：分母不再依赖 gate_shadow 日志是否把该 (题材, 代码) 对写全，
    # 直接按与渲染时 annotate 同一套 classify/tops 口径复算 rendered_pairs 的 carrier 对；
    # 日志口径并列落 carrier_rows_logged / carrier_rows_log_gap 作对照（12-30 实测
    # 渲染判 59 对、日志只记 57 对，差的是题材池成员表外的渲染票）。
    carrier_pairs = {p for p in pairs if is_carrier(p)}
    carrier_rows = len(carrier_pairs)
    carrier_rows_all = sum(1 for p in all_pairs if is_carrier(p))
    logged_carrier_pairs = {p for p in pairs if tier_by_pair.get(p) == 'carrier'}
    carrier_rows_logged = len(logged_carrier_pairs)
    carrier_rows_log_gap = [list(p) for p in sorted(carrier_pairs - logged_carrier_pairs)]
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
    labeled_set, label_files = extract_labeled_pairs(date)
    if labeled_set is None:
        # 未扫到当日 markdown 正文：按对口径缺失留空，不补 0。
        labeled_pairs = None
        labeled_pairs_extra = None
        carrier_pairs_unlabeled = None
        coverage_pct = None
        coverage_all_pairs_pct = None
    else:
        labeled_pairs = len(labeled_set & carrier_pairs)
        labeled_pairs_extra = [list(p) for p in sorted(labeled_set - carrier_pairs)]
        carrier_pairs_unlabeled = [list(p) for p in sorted(carrier_pairs - labeled_set)]
        coverage_pct = round(100.0 * labeled_pairs / carrier_rows, 2) if carrier_rows else None
        coverage_all_pairs_pct = round(100.0 * labeled_pairs / carrier_rows_all, 2) if carrier_rows_all else None
    coverage_occurrences_pct = round(100.0 * label_hits / carrier_rows, 2) if carrier_rows else None
    # 历史对照（carry_mark 仅参考字段、不再驱动标签）：仍按旧分子口径（文本出现次数）计
    coverage_label_rule_pct = round(100.0 * label_hits / label_rule_rows, 2) if label_rule_rows else None
    coverage = {
        'date': date,
        'denominator': 'rendered_member_rows' if actual_pairs is not None else 'morning_history_all_pairs_fallback',
        'carrier_rows_total': carrier_rows,
        'labeled_pairs': labeled_pairs,
        'coverage_pct': coverage_pct,
        'labeled_pairs_extra': labeled_pairs_extra,
        'carrier_pairs_unlabeled': carrier_pairs_unlabeled,
        'labeled_occurrences': label_hits,
        'coverage_occurrences_pct': coverage_occurrences_pct,
        'carrier_rows_logged': carrier_rows_logged,
        'carrier_rows_log_gap': carrier_rows_log_gap,
        'carrier_rows_all_pairs': carrier_rows_all,
        'coverage_all_pairs_pct': coverage_all_pairs_pct,
        'scan_files': scan_files,
        'label_files': label_files,
        'carrier_rows_label_rule': label_rule_rows,
        'coverage_label_rule_pct': coverage_label_rule_pct,
        'carrier_rows_pool_total': pool_carrier,
        'rendered_pairs': len(pairs),
        'rendered_pairs_all': len(all_pairs),
        'note': (
            '2026-12-29 起分母 = 早报正文实际渲染成员行的 (题材, 代码) 对中 carrier 对数'
            '（morning_history.rendered_pairs，渲染时收集；同题材去重不重印、neutral 方向不渲染的成员不计，'
            '同题材索引行与「新增：…」名单不计入分母、不加后缀）；2026-12-30 起分母按与渲染时 annotate 同一套'
            ' gate_shadow classify/tops 口径复算（不再依赖 log/gate_shadow.jsonl 写全，日志口径并列落 '
            'carrier_rows_logged / carrier_rows_log_gap）；分子 = 当日 markdown 正文（docs/_posts、outputs）'
            '按「题材标题 + 含标注成员行」解析出的去重 (题材, 代码) 对 ∩ 分母（上限 100%）；'
            'labeled_occurrences / coverage_occurrences_pct 为旧分子口径（文本出现次数）对照；'
            'labeled_pairs_extra 为正文有标注但不在分母的对，carrier_pairs_unlabeled 为分母中正文未标注的对；'
            '未扫到 markdown 正文时 labeled_pairs / coverage_pct 留空；字段缺失时回退 morning_history 全部'
            ' (题材, 代码) 对并在 denominator 标明；carrier_rows_all_pairs / coverage_all_pairs_pct 为全部'
            ' (题材, 代码) 对（非渲染口径）的对照；'
            'carrier_rows_label_rule 为历史对照（carry_mark 仅参考字段、不再驱动标签）；'
            '分母按计算时点 gate_shadow 数据复算，收盘后若行业缓存刷新，事后复算可能差个别对'
            '（2026-12-31：920961 东财行业由通信设备改为通用设备，卫星互联网该对由 carrier 变 drop，'
            '指标文件 40 对 / 事后复算 39 对），验收以指标文件自身分母为准'
        ),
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
                   'coverage_date': date, 'skipped_non_session_dates': skipped_dates},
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
    if skipped_dates:
        print(' skipped non-session gate_shadow dates:', ', '.join(skipped_dates))
    print('carrier_ratio stock avg=%s%% row avg=%s%% any_carrier=%s%% (threshold >=5%%)' % (summary['carrier_ratio']['avg_stock_pct'], summary['carrier_ratio']['avg_row_pct'], summary['carrier_ratio']['avg_any_carrier_pct']))
    print('limit_up_miss avg=%s%% (threshold <=10%%)' % summary['limit_up_miss']['avg_miss_pct'])
    print('label_coverage=%s%% (%s/%d pairs) occurrences=%s (occ_pct=%s%%) logged=%d gap=%d date=%s pool_carrier=%d rendered_pairs=%d all_pairs=%d scan_files=%d' % (coverage['coverage_pct'], coverage['labeled_pairs'], coverage['carrier_rows_total'], coverage['labeled_occurrences'], coverage['coverage_occurrences_pct'], coverage['carrier_rows_logged'], len(coverage['carrier_rows_log_gap']), date, coverage['carrier_rows_pool_total'], coverage['rendered_pairs'], coverage['rendered_pairs_all'], len(coverage['scan_files'])))
    for d in days:
        print(' C', d['date'], 'rec', d['rec_codes'], 'stock_carrier', d['carrier_stock'], d['carrier_ratio_stock_pct'], 'row%', d['carrier_ratio_row_pct'], 'any', d['any_carrier_stock'])
    for d in zt_days:
        print(' Z', d['date'], 'zt', d['zt_total'], 'in_pool', d['zt_in_pool_mapped'], 'drop', d['drop'], d['miss_rate_pct'], d['tier_counts_stock'])


if __name__ == '__main__':
    main()
