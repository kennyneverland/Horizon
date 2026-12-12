import io, json, sys
sys.path.insert(0, ".")
d = json.load(io.open("data/verify/2026-12-11.json", encoding="utf-8"))
print("top keys:", list(d.keys()) if isinstance(d, dict) else type(d))
blob = json.dumps(d, ensure_ascii=False)

for pat in ["华为", "DeepSeek", "机器人", "昇腾"]:
    print("\n== 含「%s」的条目 ==" % pat)
    # 找列表型结构
    for key, val in (d.items() if isinstance(d, dict) else []):
        if isinstance(val, list):
            hits = [x for x in val if pat in json.dumps(x, ensure_ascii=False)]
            if hits:
                print("  [%s] 命中 %d 条" % (key, len(hits)))
                for h in hits[:4]:
                    if isinstance(h, dict):
                        print("     theme=%s source=%s concept=%s board=%s lb=%s note=%s"
                              % (h.get("theme"), h.get("source"), h.get("concept"),
                                 h.get("board_members"), h.get("lianban_members"),
                                 str(h.get("note"))[:60]))
        elif isinstance(val, dict):
            hits = [k for k in val if pat in k]
            if hits:
                print("  [%s] 键命中 %s" % (key, hits[:6]))
