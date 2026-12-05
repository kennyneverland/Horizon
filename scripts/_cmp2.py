import json, io
prof = json.loads(io.open('log/member_profiles_audit.json', encoding='utf-8').read())
got = json.loads(io.open('log/verify_profiles.json', encoding='utf-8').read())
E = chr(12289)
def norm(s):
    out = []
    for p in (s or '').split(E):
        p = p.strip()
        if p and '其他' not in p:
            out.append(p.replace('.0%', '%'))
    return out
s1 = 0
d1 = 0
ex = []
for c, v in got.items():
    if v is None:
        continue
    a = norm(prof.get(c))
    b = norm(v)
    if a and b and a[0] == b[0]:
        s1 = s1 + 1
    else:
        d1 = d1 + 1
        if 5 - len(ex):
            ex.append((c, a[:1], b[:1]))
print('top1_same', s1, 'top1_diff', d1)
for e in ex:
    print(e)
