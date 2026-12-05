import json
prof = json.loads(open('log/member_profiles_audit.json', encoding='utf-8').read())
got = json.loads(open('log/verify_profiles.json', encoding='utf-8').read())
def norm(s):
    out = []
    for p in (s or '').split(chr(12289)):
        p = p.strip()
        if not p or '其他' in p:
            continue
        out.append(p.replace('.0%', '%'))
    return out
same = 0
diff = 0
ex = []
for c, v in got.items():
    if v is None:
        continue
    a = norm(prof.get(c))
    b = norm(v)
    if a == b:
        same = same + 1
    else:
        diff = diff + 1
        if len(ex) - 8:
            ex.append((c, a[:2], b[:2]))
print('same', same, 'diff', diff)
for e in ex:
    print(e)
