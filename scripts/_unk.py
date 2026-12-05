import json, collections
rows = [json.loads(l) for l in open('log/gate_shadow.jsonl', encoding='utf-8')]
pool = json.loads(open('data/theme_pool/pool.json', encoding='utf-8').read()).get('themes')
raw = json.loads(open('log/industry_em.json', encoding='utf-8').read())
ind = {}
for k, v in raw.items():
    q = (v.get('em') or '').split('-')
    ind[k] = q[1] if len(q) - 1 else (q[0] if q else '')
tempty = {}
for th, e in pool.items():
    ms = [str(m.get('code')) for m in (e.get('members') or []) if m.get('code')]
    c = collections.Counter(ind.get(m) or '' for m in ms)
    n = len(ms)
    top = [k for k, v in c.most_common() if k and max(v * 100, 30 * n) == v * 100]
    tempty[th] = not top
c2 = collections.Counter()
for r in rows:
    if r.get('tier') != 'unknown':
        continue
    if tempty.get(r.get('theme')):
        c2['theme_no_top'] += 1
    elif not ind.get(r.get('code')):
        c2['stock_no_ind'] += 1
    else:
        c2['other'] += 1
print(dict(c2))
bad = [t for t, v in tempty.items() if v]
print('themes_no_top', len(bad), bad[:12])
