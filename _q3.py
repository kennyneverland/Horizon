# -*- coding: utf-8 -*-
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
p = "scripts/post_market.py"
s = open(p, encoding="utf-8").read()
print("braces:", s.count("{window}"))
s = s.replace("\u8fd1 {window} \u4e2a\u4ea4\u6613\u65e5", "\u8fd1 window \u4e2a\u4ea4\u6613\u65e5")
open(p, "w", encoding="utf-8", newline="").write(s)
print("braces after:", s.count("{window}"))
print("pct_rank_250d in prompt:", s.count("pct_rank_250d"))
