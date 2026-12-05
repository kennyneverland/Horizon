import json, collections
cache = json.load(open("log/member_profiles_audit.json", encoding="utf-8"))
pool = json.load(open("data/theme_pool/pool.json", encoding="utf-8"))["themes"]
kw = {x["themes"][0] for x in json.load(open("data/theme_keywords.json", encoding="utf-8"))["groups"]}
c = collections.Counter()
nc = []
sm = []
for th, e in pool.items():
    codes = [str(m.get("code")) for m in e.get("members") or [] if m.get("code")]
    f = [x for x in codes if cache.get(x)]
    c["tot"] += 1
    if th in kw:
        c["has"] += 1
    elif max(len(codes), 3) != len(codes):
        c["small"] += 1
        sm.append(th)
    elif max(len(f), 3) != len(f):
        c["noprof"] += 1
    else:
        c["nocommon"] += 1
        nc.append(th)
print(dict(c))
print("NC", nc[:16])
print("SM", sm[:12])

