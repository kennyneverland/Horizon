# -*- coding: utf-8 -*-
import os, io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
ROOT = r"C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon"
os.chdir(ROOT)

src = open("scripts/post_market.py", encoding="utf-8").read()
i = src.find("_STRENGTH_ALIASES")
print(src[max(0, i-300):i+2600])
print("\n===== docs hits 主线强度")
for f in sorted(os.listdir("docs")):
    if f.endswith(".md"):
        t = open(os.path.join("docs", f), encoding="utf-8", errors="ignore").read().splitlines()
        for n, l in enumerate(t, 1):
            if "主线强度" in l:
                print(f"{f}:{n}: {l[:180]}")
