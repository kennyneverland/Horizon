import io, json, os, sys
sys.path.insert(0, ".")

# 主线矩阵里「华为」这条线叫什么名字
for p in ["data/mainline_snapshot.json", "data/mainline_map.json",
          "data/focus_themes/2026-12-11.json", "data/priority_themes.json"]:
    if not os.path.exists(p):
        print("%s 不存在" % p); continue
    d = json.load(io.open(p, encoding="utf-8"))
    blob = json.dumps(d, ensure_ascii=False)
    print("\n== %s ==" % p)
    print("  top keys:", list(d.keys())[:10] if isinstance(d, dict) else type(d))
    for pat in ["华为"]:
        idx = 0
        found = []
        while True:
            i = blob.find(pat, idx)
            if i < 0:
                break
            found.append(blob[max(0, i - 30):i + 30].replace("\n", " "))
            idx = i + 1
        print("  含「华为」%d 处，示例:" % len(found))
        for f in found[:5]:
            print("    ...%s..." % f)
