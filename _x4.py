# -*- coding: utf-8 -*-
import io, sys
out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
for p in ("scripts/post_market.py",):
    for i, l in enumerate(open(p, encoding="utf-8").read().split("\n"), 1):
        if any(k in l for k in ("周鼎", "无题", "七言", "诗句", "开篇")):
            out.write("%s:%d| %s\n" % (p, i, l.strip()[:200]))
out.flush()
