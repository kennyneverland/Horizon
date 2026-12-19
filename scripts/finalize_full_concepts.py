# -*- coding: utf-8 -*-
"""一次性收尾：校验全量重抓缓存 -> 写回 concept 索引 -> 重建 crosswalk -> 提交。

由 Windows 计划任务 Horizon_FinalizeFullConcepts 在 2026-12-20 01:50 启动。
任何校验不通过都会回滚到 .cache/backup_095720e/ 并保留旧索引，不覆盖已提交版本。
"""
import io
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import stock_concepts as sc  # noqa: E402

CACHE = ROOT / '.cache' / 'stock_concepts_full.json'
BACKUP = ROOT / '.cache' / 'backup_095720e'
LOG = ROOT / 'log' / '_finalize_full.log'
REFETCH_LOG = ROOT / 'log' / '_refetch_full.log'
CROSSWALK = ROOT / 'data' / 'theme_crosswalk.json'
BACKUP_FILES = list(sc.INDEX_PARTS) + ['data/theme_crosswalk.json']
WAIT_DEADLINE = time.mktime(time.strptime('2026-12-20 03:00:00', '%Y-%m-%d %H:%M:%S'))


def log(msg):
    line = time.strftime('%H:%M:%S ') + msg
    with io.open(LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def run(cmd):
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def restore_backup():
    for rel in BACKUP_FILES:
        src = BACKUP / rel
        if src.exists():
            shutil.copy2(str(src), str(ROOT / rel))
    log('RESTORED backup_095720e -> working tree')


def fail(reason):
    log('ABORT ' + reason)
    restore_backup()
    raise SystemExit(2)


def wait_cache(old_stocks):
    n = len(old_stocks)
    while True:
        if CACHE.exists():
            try:
                cache = json.loads(CACHE.read_text(encoding='utf-8'))
            except ValueError:
                cache = {}
            if len(cache) >= n:
                log('cache complete: %d/%d' % (len(cache), n))
                return cache
        if REFETCH_LOG.exists():
            txt = REFETCH_LOG.read_text(encoding='utf-8', errors='replace')
            if 'FATAL' in txt:
                fail('refetch FATAL in log')
        if time.time() > WAIT_DEADLINE:
            fail('timeout waiting for cache (%d/%d)' % (len(cache) if CACHE.exists() else 0, n))
        time.sleep(30)


def validate(cache, old):
    old_stocks = old['stocks']
    if set(cache) != set(old_stocks):
        fail('code set mismatch: cache=%d old=%d' % (len(cache), len(old_stocks)))
    total_concepts = 0
    long_reasons = 0
    max_reason = 0
    bad_rows = 0
    name_diff = 0
    concept_diff = 0
    empty = 0
    for code, oldv in old_stocks.items():
        name, concepts = cache[code]
        if not name or not concepts:
            empty += 1
            continue
        if name != oldv.get('name'):
            name_diff += 1
        if [c[0] for c in concepts] != [c[0] for c in oldv.get('concepts', [])]:
            concept_diff += 1
        for row in concepts:
            if not (isinstance(row, list) and len(row) == 3):
                bad_rows += 1
                continue
            r = row[2] or ''
            total_concepts += 1
            if len(r) > 110:
                long_reasons += 1
            if len(r) > max_reason:
                max_reason = len(r)
    old_long = sum(1 for v in old_stocks.values() for r in v.get('concepts', []) if len(r[2] or '') > 110)
    log('validate: stocks=%d empty=%d concepts=%d bad_rows=%d name_diff=%d concept_diff=%d long_reason=%d(old=%d) max_len=%d'
        % (len(cache), empty, total_concepts, bad_rows, name_diff, concept_diff, long_reasons, old_long, max_reason))
    if empty or bad_rows:
        fail('empty stocks or malformed rows')
    if concept_diff > len(old_stocks) * 0.01:
        fail('concept name diff too large: %d' % concept_diff)
    if long_reasons == 0:
        fail('no reason longer than 110, clip not bypassed?')
    return {'stocks': len(cache), 'concepts': total_concepts, 'long_reasons': long_reasons,
            'max_reason': max_reason, 'concept_diff': concept_diff}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--preflight':
        print('preflight ok: backup exists=%s cache exists=%s' % (BACKUP.exists(), CACHE.exists()))
        for rel in BACKUP_FILES:
            print(' ', rel, (BACKUP / rel).exists())
        return 0
    log('==== finalize start ====')
    if not BACKUP.exists():
        fail('backup dir missing')
    old = sc.load_index(paths=[str(BACKUP / p) for p in sc.INDEX_PARTS])
    if len(old.get('stocks', {})) != 5382:
        fail('backup index unexpected stocks=%d' % len(old.get('stocks', {})))
    cache = wait_cache(old['stocks'])
    stats = validate(cache, old)

    # 用旧索引为底组装新索引（保留 meta 等字段），只替换 stocks
    doc = dict(old)
    doc['stocks'] = {code: {'name': cache[code][0], 'concepts': cache[code][1]} for code in old['stocks']}
    meta = dict(doc.get('meta') or {})
    meta['built'] = '2026-12-20'
    meta['stocks'] = len(doc['stocks'])
    meta['desc_limit'] = 'full'
    doc['meta'] = meta
    written = sc.write_index(doc)
    log('write_index: ' + ' '.join('%s=%d' % (p, n) for p, n in written))
    check = sc.load_index()
    if len(check.get('stocks', {})) != stats['stocks']:
        fail('roundtrip index stocks mismatch')
    log('roundtrip ok: stocks=%d' % len(check['stocks']))

    rc, out = run([sys.executable, 'scripts/build_theme_crosswalk.py'])
    log('crosswalk rc=%d out=%s' % (rc, out.strip().replace('\n', ' | ')[:800]))
    if rc != 0:
        fail('crosswalk build failed')
    try:
        old_cw = json.loads((BACKUP / 'data/theme_crosswalk.json').read_text(encoding='utf-8'))
        new_cw = json.loads(CROSSWALK.read_text(encoding='utf-8'))
        log('crosswalk pair_count %s -> %s, by_theme %s -> %s' % (
            old_cw.get('pair_count'), new_cw.get('pair_count'),
            len(old_cw.get('by_theme', {})), len(new_cw.get('by_theme', {}))))
        if (new_cw.get('pair_count') or 0) < (old_cw.get('pair_count') or 0):
            fail('crosswalk pair_count decreased')
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        fail('crosswalk verify error: %s' % exc)

    rc, out = run([sys.executable, 'scripts/check_theme_map_keys.py', '--quiet'])
    log('check_theme_map_keys rc=%d out=%s' % (rc, out.strip()[:300]))
    if rc != 0:
        fail('check_theme_map_keys failed')

    rc, out = run(['git', 'add', '--'] + list(sc.INDEX_PARTS) + ['data/theme_crosswalk.json'])
    log('git add rc=%d %s' % (rc, out.strip()[:300]))
    if rc != 0:
        fail('git add failed')
    rc, out = run(['git', 'commit', '-m', 'data: #15 concept 索引保留完整解析理由（5382 只全量重抓）并重建 crosswalk'])
    log('git commit rc=%d %s' % (rc, out.strip().replace('\n', ' | ')[:500]))
    if rc != 0:
        log('WARN commit failed, files remain modified in working tree')
        return 0
    rc, out = run(['git', 'push', 'origin', 'main'])
    log('git push rc=%d %s' % (rc, out.strip().replace('\n', ' | ')[:500]))
    if rc != 0:
        log('WARN push failed, commit is local only')
    log('FINALIZE_OK ' + json.dumps(stats, ensure_ascii=False))
    # 成功后清理本次临时缓存
    try:
        if CACHE.exists():
            CACHE.unlink()
        log('cache removed')
    except OSError as exc:
        log('cache cleanup failed: %s' % exc)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
