import json, sys, datetime, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'log/gate_shadow.jsonl'

def load(p):
    return json.loads((ROOT / p).read_text(encoding='utf-8'))

def lv(v):
    q = (v.get('em') or '').split('-')
    return q[1] if len(q) - 1 else (q[0] if q else '')

def build():
    pool = load('data/theme_pool/pool.json')['themes']
    prof = load('log/member_profiles_audit.json')
    ind = {k: lv(v) for k, v in load('log/industry_em.json').items()}
    terms = {g['themes'][0]: g['terms'] for g in load('data/theme_keywords.json')['groups']}
    return pool, prof, ind, terms

def tops(members, ind):
    c = collections.Counter(ind.get(m) or '' for m in members)
    n = len(members)
    out = []
    acc = 0
    for k, v in c.most_common():
        if k:
            out.append(k)
            acc = acc + v
            if max(acc * 100, 50 * n) == acc * 100 or len(out) - 3 == 0:
                break
    return out

def classify(theme, code, prof, ind, terms, top):
    p = prof.get(code) or ''
    if any(t in p for t in (terms.get(theme) or [])):
        return 'benefit'
    if not top:
        return 'unknown'
    i = ind.get(code) or ''
    if not i:
        return 'unknown'
    return 'carrier' if i in top else 'drop'

def main():
    pool, prof, ind, terms = build()
    date = sys.argv[1] if len(sys.argv) - 1 else datetime.date.today().isoformat()
    n = 0
    f = OUT.open('a', encoding='utf-8')
    for th, e in pool.items():
        members = [str(m.get('code')) for m in (e.get('members') or []) if m.get('code')]
        if not members:
            continue
        top = tops(members, ind)
        for c in members:
            t = classify(th, c, prof, ind, terms, top)
            f.write(json.dumps({'date': date, 'theme': th, 'code': c, 'tier': t}, ensure_ascii=False) + chr(10))
            n = n + 1
    f.close()
    print('wrote', n, date)


if __name__ == '__main__':
    main()

def record(codes, date, themes=None):
    pool, prof, ind, terms = build()
    cmap = collections.defaultdict(list)
    for th, e in pool.items():
        for m in (e.get('members') or []):
            cmap[str(m.get('code'))].append(th)
    tc = {}
    n = 0
    f = OUT.open('a', encoding='utf-8')
    for c in [str(x) for x in codes]:
        for th in (themes or cmap.get(c) or []):
            if th not in tc:
                ms = [str(m.get('code')) for m in ((pool.get(th) or {}).get('members') or [])]
                tc[th] = tops(ms, ind)
            t = classify(th, c, prof, ind, terms, tc[th])
            f.write(json.dumps({'date': date, 'theme': th, 'code': c, 'tier': t}, ensure_ascii=False) + chr(10))
            n = n + 1
    f.close()
    return n
