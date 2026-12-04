# -*- coding: utf-8 -*-
import io, os, re, sys
out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
p = "docs/post-market/2026-12-04.html"
out.write("exists=%s size=%s\n" % (os.path.exists(p), os.path.getsize(p) if os.path.exists(p) else 0))
if os.path.exists(p):
    html = open(p, encoding="utf-8").read()
    text = re.sub(r"<[^>]+>", "\n", html)
    text = re.sub(r"\n{2,}", "\n", text)
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    out.write("lines=%d\n" % len(lines))
    # 诗句/署名相关
    for i, l in enumerate(lines):
        if any(k in l for k in ("无题", "周鼎", "七言", "诗")):
            out.write("POEM %d| %s\n" % (i, l[:120]))
    # 明日关注 / 推荐 标题
    for i, l in enumerate(lines):
        if any(k in l for k in ("明日关注", "推荐", "关注题材", "看点")):
            out.write("SEC %d| %s\n" % (i, l[:80]))
out.flush()
