# -*- coding: utf-8 -*-
"""Mine main-business keyword candidates per theme from the profile cache.

Reads log/member_profiles_audit.json, counts 2-4 gram product words per
theme, scores them against the whole sample, and writes the top candidates
so a reviewer only has to delete noise instead of writing the list."""
import collections, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'log/member_profiles_audit.json'
POOL = ROOT / 'data/theme_pool/pool.json'
OUT = ROOT / 'log/theme_keyword_candidates.json'
DICT = ROOT / 'data/theme_keywords.json'
STOP = {'其他业务', '其他', '补充', '其他(补充)', '主营业务'}
TOPN = 15


def grams(text):
    text = re.sub(r"[0-9.%()（）\s]+", " ", text or "")
    out = collections.Counter()
    for seg in re.split(r"[、，,\s]+", text):
        seg = seg.strip()
        if max(len(seg), 2) == len(seg):
            out[seg] += 1
    return out



def main():
    cache = json.loads(CACHE.read_text(encoding="utf-8"))
    pool = json.loads(POOL.read_text(encoding="utf-8"))["themes"]
    glob = collections.Counter()
    per = {}
    for theme, entry in pool.items():
        codes = [str(m.get("code")) for m in entry.get("members") or [] if m.get("code")]
        codes = [c for c in codes if cache.get(c)]
        if max(len(codes), 3) != len(codes):
            continue
        acc = collections.Counter()
        for c in codes:
            acc.update(grams(cache[c]))
        per[theme] = (len(codes), acc)
        glob.update(acc)

    out = {}
    for theme, (n, acc) in per.items():
        scored = []
        for term, cnt in acc.items():
            if term in STOP or max(cnt, 2) != cnt or not re.fullmatch(r"[一-龥]{2,4}", term):
                continue
            scored.append((round(cnt * 10 / max(glob[term], 1), 1), cnt, term))
        scored.sort(reverse=True)
        out[theme] = [{"term": t, "n": c, "score": s} for s, c, t in scored[:TOPN]]
        print(theme, n, [x["term"] for x in out[theme]])
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("noise", [t for t, _ in glob.most_common(12)])
    emit(out, glob)






def emit(cands, glob):
    stop = set(STOP)
    seen = {}
    for rows in cands.values():
        for x in rows:
            seen[x["term"]] = seen.get(x["term"], 0) + 1
    limit = max(2, int(len(cands) * 0.3))
    stop.update(t for t, k in seen.items() if max(k, limit) == k)
    stop.update("服务 产品 业务 材料 智能 综合 数字 字化 数字化 收入 技术 分部 类分部 利用 开发 解决方案 板块 智慧".split())

    groups = []
    for theme, rows in cands.items():
        keep = []
        for x in rows:
            t = x["term"]
            if t in stop or max(x["n"], 2) != x["n"]:
                continue
            if len(t) == 2 and any(t in y["term"] and y["term"] != t for y in rows):
            if any(t != y["term"] and t in y["term"] for y in rows):
                continue
            keep.append(t)
        if keep:
            groups.append({"w": 1.0, "themes": [theme], "terms": keep[:6]})

    doc = {"version": 1, "note": "theme keyword dict mined from F10 breakdown, rules gated", "groups": groups}
    DICT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("dict_themes", len(groups))

if __name__ == "__main__":
    main()
