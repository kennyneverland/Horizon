import io, json, sys
sys.path.insert(0, ".")
from src.processing import theme_next_day as tnd
from src.processing import ths_members

concepts = json.load(io.open("data/ths_concept_members.json", encoding="utf-8"))["concepts"]
tmap = ths_members.load_theme_map()
alias = ths_members.load_alias()
pool = tnd.load_pool()

probes = ["华为概念", "华为概念(华为昇腾)", "华为昇腾", "机器人概念", "机器人",
          "人形机器人", "人工智能(DeepSeek)", "DeepSeek概念", "DeepSeek应用"]

print("=== 隔日回验：题材名 -> 成员来源 ===")
for n in probes:
    r = tnd.resolve_members(n, concepts=concepts, theme_map=tmap, alias=alias, pool=pool)
    print("  %-20s source=%-10s concept=%-12s board=%-5s lb=%-6s ratio=%-6s note=%s"
          % (n, r.get("source"), r.get("concept"), r.get("board_members"),
             r.get("lianban_members"), r.get("ratio"), str(r.get("note"))[:50]))

print("\n=== pool 里是否有这些题材页 ===")
for n in probes:
    print("  %-20s pool=%s" % (n, n in pool))
