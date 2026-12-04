# -*- coding: utf-8 -*-
import glob, io, os, sys
out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
for pat in ("docs/**/*2026-12-04*", "docs/post-market/*", "docs/*.html"):
    hits = sorted(glob.glob(pat, recursive=True))
    out.write("%s -> %d\n" % (pat, len(hits)))
    for h in hits[:12]:
        out.write("   %s %s\n" % (h, os.path.getsize(h) if os.path.isfile(h) else "<dir>"))
out.flush()
