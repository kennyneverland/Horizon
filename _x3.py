# -*- coding: utf-8 -*-
import glob, io, os, sys
out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
out.write("docs exists=%s\n" % os.path.isdir("docs"))
if os.path.isdir("docs"):
    out.write("docs entries=%s\n" % sorted(os.listdir("docs"))[:20])
hits = sorted(glob.glob("**/post-market/**/*.html", recursive=True))[:10]
out.write("post-market html=%d\n" % len(hits))
for h in hits:
    out.write("  %s %d\n" % (h, os.path.getsize(h)))
out.write("gitignore docs=%s\n" % ("docs" in open(".gitignore", encoding="utf-8").read() if os.path.exists(".gitignore") else "n/a"))
out.flush()
