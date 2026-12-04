# -*- coding: utf-8 -*-
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from scripts.lianban_extra import _rank_window

def chk(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)

a = _rank_window([9999.0] * 50 + [float(i) for i in range(1, 251)], 250.0)
chk(a["window"] == 250 and a["pct"] == 100.0, "last-250 slice %s" % a)
b = _rank_window([float(i) for i in range(1, 201)], 100.0)
chk(b["window"] == 200 and b["pct"] == 50.0, "short window %s" % b)
c = _rank_window([1.0, None, 2.0, None, 3.0], 2.0)
chk(c["window"] == 3 and c["pct"] == 66.7, "skip None %s" % c)
d = _rank_window([1.0, 2.0], None)
chk(d["pct"] is None and d["window"] == 2, "missing today %s" % d)
print("ALL OK")
