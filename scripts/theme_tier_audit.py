# -*- coding: utf-8 -*-
"""Offline audit: how many theme members main business actually matches the theme name.

Samples N themes x M members from pool.json, fetches Eastmoney F10 business
breakdown (cached under log/), and reports benefit vs mismatch per theme."""
import argparse, importlib.util, json, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / 'data/theme_pool/pool.json'
CACHE = ROOT / 'log/member_profiles_audit.json'

TERMS = {}
_kp = ROOT / "data/theme_keywords.json"
if _kp.exists():
    for _g in json.loads(_kp.read_text(encoding="utf-8"))["groups"]:
        for _t in _g["themes"]:
            TERMS[_t] = _g["terms"]
URL = 'https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code={code}'
UA = 'Mozilla/5.0'


def parser():
    spec = importlib.util.spec_from_file_location('mp', ROOT / 'src/processing/member_profile.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def code_of(code):
    return ('SH' if code[0] == '6' else 'SZ') + code


def fetch(code):
    req = urllib.request.Request(URL.format(code=code_of(code)), headers={"User-Agent": UA})
    raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
    return json.loads(raw)



def grams(name):
    name = re.sub(r"[（(].*?[)）]", "", name)
    out = {name}
    for i in range(len(name) - 2):
        out.add(name[i:i+3])
    return {g for g in out if len(g) - 2}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--themes", type=int, default=3)
    ap.add_argument("--members", type=int, default=25)
    args = ap.parse_args()
    mod = parser()
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

    names = list(pool["themes"])
    picked = names[: args.themes]
    tot = {"benefit": 0, "mismatch": 0, "empty": 0}
    for theme in picked:
        members = [m for m in pool["themes"][theme]["members"] if m.get("code")][: args.members]
        kw = TERMS.get(theme) or grams(theme)
        hits, miss, empty = [], [], []
        for m in members:
            code = str(m["code"])
            if code not in cache:
                try:
                    cache[code] = mod.parse_profile(fetch(code))
                except Exception:
                    cache[code] = ""
            prof = cache[code] or ""
            if not prof:
                empty.append(m["name"])
                continue
            if any(g in prof for g in kw):
                hits.append(m["name"])
            else:
                miss.append((m["name"], prof[:38]))

        tot["benefit"] += len(hits)
        tot["mismatch"] += len(miss)
        tot["empty"] += len(empty)
        print(theme, "members", len(members), "benefit", len(hits), "mismatch", len(miss), "empty", len(empty))
        for n, p in miss[:4]:
            print("   miss", n, p)
    total = sum(tot.values())
    ratio = round(tot["benefit"] / total, 3) if total else 0
    print("TOTAL", tot, "benefit_ratio", ratio)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()

