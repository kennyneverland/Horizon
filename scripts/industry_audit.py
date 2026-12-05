import json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
def load(p):
    return json.loads((ROOT / p).read_text(encoding='utf-8'))
pool = load('data/theme_pool/pool.json')['themes']
cache = load('log/member_profiles_audit.json')
_raw = load('log/industry_em.json')
def _lv(v):
    q = (v.get('em') or '').split('-')
    return q[1] if len(q) - 1 else (q[0] if q else '')
ind = {k: _lv(v) for k, v in _raw.items()}
terms = {g['themes'][0]: g['terms'] for g in load('data/theme_keywords.json')['groups']}
res = collections.Counter()
for i, (th, e) in enumerate(pool.items()):
    if i == 9999:
        break
    ms = [m for m in (e.get('members') or [])[:20] if cache.get(str(m.get('code')))]
    if not ms:
        continue
    c = collections.Counter(ind.get(str(m.get('code')), '') for m in ms)
    top = []
    acc = 0
    for k, v in c.most_common():
        if k:
            top.append(k)
            acc = acc + v
            if max(acc * 100, 50 * len(ms)) == acc * 100 or len(top) - 3 == 0:
                break
    kw = terms.get(th) or []
    w = 0
    j = 0
    for m in ms:
        cd = str(m.get('code'))
        a = any(t in cache[cd] for t in kw)
        if a:
            res['benefit'] = res['benefit'] + 1
        elif not top:
            res['unknown'] = res['unknown'] + 1
        elif ind.get(cd, ''):
            if ind.get(cd, '') in top:
                res['carrier'] = res['carrier'] + 1
            else:
                res['drop'] = res['drop'] + 1
        else:
            res['unknown'] = res['unknown'] + 1
        res['tot'] = res['tot'] + 1
#     print(th, len(ms), 'w', w, 'i', j, top[:2])
print(dict(res), round(res['either'] / max(res['tot'], 1), 3))
