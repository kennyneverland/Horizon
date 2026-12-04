# -*- coding: utf-8 -*-
import glob, io, sys
out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
keys = ("周鼎", "无题", "七言", "诗句", "押韵")
for p in ["scripts/post_market.py"] + glob.glob("src/**/*.py", recursive=True) + glob.glob("scripts/*.py"):
    try:
        lines = open(p, encoding="utf-8").read().split("\n")
    except Exception:
        continue
    for i, l in enumerate(lines, 1):
        if any(k in l for k in keys):
            out.write("%s:%d| %s\n" % (p, i, l.strip()[:180]))
out.flush()
