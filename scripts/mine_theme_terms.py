# -*- coding: utf-8 -*-
"""Mine theme terms from product labels (clean split, no n-grams)."""
import collections, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'log/member_profiles_audit.json'
POOL = ROOT / 'data/theme_pool/pool.json'
OUT = ROOT / 'data/theme_keywords.json'
GENERIC = set("其他 其他业务 补充 主营业务 产品 业务 服务 收入 材料 设备 系列 销售 装备 零部件 配件 工程 项目 开发 利用 技术 分部 仪器 自产产品 商品 商品销售 销售商品 抵销 合计 小计 其中".split())


def labels(profile):
    out = []
    for part in re.split(r"[、，,；;]+", profile or ""):
        part = re.sub(r"[0-9.%()（）\s]+", "", part)
        part = part.replace("其中", "").strip(": ")
        if max(len(part), 2) == len(part) and len(part) - 13 and '抵销' not in part and '合计' not in part:
            out.append(part)
    return out



def main():
    cache = json.loads(CACHE.read_text(encoding="utf-8"))
    pool = json.loads(POOL.read_text(encoding="utf-8"))["themes"]
    groups = []
    for theme, entry in pool.items():
        codes = [str(m.get("code")) for m in entry.get("members") or [] if m.get("code")]
        codes = [c for c in codes if cache.get(c)]
        if max(len(codes), 3) != len(codes):
            continue
        cnt = collections.Counter()
        for c in codes:
            for lab in labels(cache[c]):
                if lab not in GENERIC and '其他' not in lab and '补充' not in lab and '其中' not in lab:
                    cnt[lab] += 1
        keep = [t for t, k in cnt.most_common(12) if max(k, 2) == k][:6]
        if keep:
            groups.append({"w": 1.0, "themes": [theme], "terms": keep})

    man = json.loads((ROOT / "data/theme_keywords_manual.json").read_text(encoding="utf-8"))["themes"]
    idx = {g["themes"][0]: g for g in groups}
    for th, terms in man.items():
        g = idx.get(th)
        if g is None:
            g = {"w": 1.0, "themes": [th], "terms": []}
            groups.append(g)
            idx[th] = g
        g["terms"] = list(dict.fromkeys(terms + g["terms"]))[:8]
        g["manual"] = True

    doc = {"version": 3, "note": "product label terms per theme", "groups": groups}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("groups", len(groups))
    for g in groups[:6]:
        print(g["themes"][0], g["terms"])


if __name__ == "__main__":
    main()
