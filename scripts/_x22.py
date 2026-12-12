import io, json, sys
sys.path.insert(0, ".")
d = json.load(io.open("data/verify/2026-12-11.json", encoding="utf-8"))
rows = d["rows"]
print("rows n =", len(rows))
print("row keys:", list(rows[0].keys()) if rows else None)
for r in rows:
    print("  theme=%-16s source=%-10s concept=%-10s board=%-5s lb=%-5s verdict=%s"
          % (r.get("theme"), r.get("source"), r.get("concept"),
             r.get("board_members"), r.get("lianban_members"),
             str(r.get("verdict") or r.get("status"))[:40]))
