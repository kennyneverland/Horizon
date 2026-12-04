# -*- coding: utf-8 -*-
import glob, io, json, os, sys
out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
files = sorted(glob.glob("data/analysis/*2026-12-04*") + glob.glob("data/analysis/*20261204*") + glob.glob("data/analysis/*"))
out.write("files=%d\n" % len(files))
for f in files[-6:]:
    out.write("  %s %d\n" % (f, os.path.getsize(f)))
if files:
    last = files[-1]
    out.write("---- tail of %s\n" % last)
    rows = open(last, encoding="utf-8").read().strip().split("\n")
    out.write("rows=%d\n" % len(rows))
    try:
        rec = json.loads(rows[-1])
        out.write("keys=%s\n" % list(rec)[:25])
        for k in ("poem", "poem_from", "poem_by"):
            out.write("%s=%r\n" % (k, rec.get(k)))
    except Exception as exc:
        out.write("parse err %s\n" % exc)
out.flush()
