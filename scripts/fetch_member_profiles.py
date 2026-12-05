# -*- coding: utf-8 -*-
"""Fill the main-business profile cache for every theme member, resumable."""
import importlib.util, json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / 'data/theme_pool/pool.json'
CACHE = ROOT / 'log/member_profiles_audit.json'
URL = 'https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code={code}'
UA = 'Mozilla/5.0'
WORKERS = 3
SAVE_EVERY = 50


def parser():
    spec = importlib.util.spec_from_file_location('mp', ROOT / 'src/processing/member_profile.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def codes():
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    out = set()
    for e in pool["themes"].values():
        for m in e.get("members") or []:
            if m.get("code"):
                out.add(str(m["code"]))
    return sorted(out)



def one(code, mod):
    prefix = 'SH' if code[0] == '6' else 'SZ'
    for wait in (0, 5, 20):
        if wait:
            time.sleep(wait)
        try:
            req = urllib.request.Request(URL.format(code=prefix + code), headers={"User-Agent": UA})
            raw = urllib.request.urlopen(req, timeout=8).read().decode("utf-8")
            return code, mod.parse_profile(json.loads(raw))
        except Exception:
            continue
    return code, ""



def main():
    sys.stdout = open(ROOT / 'log/fetch_profiles.log', 'a', encoding="utf-8", buffering=1)
    all_codes = codes()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    todo = [c for c in all_codes if c not in cache]
    print("total", len(all_codes), "cached", len(cache), "todo", len(todo), flush=True)
    mod = parser()
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for code, prof in ex.map(lambda c: one(c, mod), todo):
            cache[code] = prof
            done += 1
            if done % SAVE_EVERY == 0:
                CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
                print("done", done, "of", len(todo), flush=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    filled = sum(1 for v in cache.values() if v)
    print("END done", done, "filled", filled, "of", len(all_codes), flush=True)


if __name__ == "__main__":
    main()

