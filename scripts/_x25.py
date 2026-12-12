import io, json, sys
sys.path.insert(0, ".")
from src.processing import theme_next_day as tnd
from src.processing import ths_members

concepts = json.load(io.open("data/ths_concept_members.json", encoding="utf-8"))["concepts"]
tmap = ths_members.load_theme_map()
alias = ths_members.load_alias()
pool = tnd.load_pool()

subs = ["华为欧拉", "华为汽车", "华为海思", "华为鲲鹏", "鸿蒙概念", "华为概念", "华为"]
print("=== 华为主线的子题材：共振口径与回验口径 ===")
for n in subs:
    r = tnd.resolve_members(n, concepts=concepts, theme_map=tmap, alias=alias, pool=pool)
    in_map = tmap.get(n)
    in_cm = n in concepts or (in_map in concepts if in_map else False)
    print("  %-10s map=%-12s 成员表=%-5s | 回验 source=%-10s board=%-5s lb=%-5s"
          % (n, in_map, in_cm, r.get("source"), r.get("board_members"),
             r.get("lianban_members")))

print("\n=== 成员表里所有含「华为」或「鸿蒙」的概念 ===")
for k in concepts:
    if "华为" in k or "鸿蒙" in k:
        print("  %-12s members=%s" % (k, concepts[k].get("member_count")))
