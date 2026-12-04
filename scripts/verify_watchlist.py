"""把晚报「明日关注」落盘，供次日回验。

用法：
  python scripts/verify_watchlist.py --save data/verify/2026-12-04.json
  python scripts/verify_watchlist.py --eval data/verify/2026-12-04.json

--save 把当日推荐写进 data/verify/<date>.json（已存在则合并去重）。
--eval 读当日文件，取次日涨跌幅，按三组统计区分度：
  net_sell  涨停日龙虎榜净卖
  vol2x     量比 >= 2
  net_pct2  净买占流通市值 >= 2%
"""
import argparse
import json
import os
import sys
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}


def quote(code):
    code = str(code or "").strip()
    if len(code) != 6 or not code.isdigit():
        return None
    pre = "sh" if code[:1] in "69" else "sz"
    try:
        req = urllib.request.Request(
            "https://qt.gtimg.cn/q=" + pre + code, headers=UA
        )
        raw = urllib.request.urlopen(req, timeout=10).read().decode("gbk", "replace")
        f = raw.split('"')[1].split("~")
        return {"price": float(f[3]), "chg": float(f[32])}
    except Exception as exc:  # noqa: BLE001
        print("quote(%s) failed: %s" % (code, exc), file=sys.stderr)
        return None


def pct_of(value):
    try:
        return abs(float(str(value).rstrip("%")))
    except (TypeError, ValueError):
        return 0.0


def bucket(row):
    if str(row.get("net") or "").strip().startswith("-"):
        return "net_sell"
    try:
        if float(row.get("vol_ratio") or 0) >= 2:
            return "vol2x"
    except (TypeError, ValueError):
        pass
    if pct_of(row.get("net_pct_fmcap")) >= 2:
        return "net_pct2"
    return "other"


def load(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    rows = data.get("rows", data) if isinstance(data, dict) else data
    return [r for r in rows if isinstance(r, dict)]


def save(path, rows):
    old = load(path)
    seen = {(str(r.get("code") or ""), str(r.get("date") or "")) for r in old}
    for r in rows:
        key = (str(r.get("code") or ""), str(r.get("date") or ""))
        if key not in seen:
            old.append(r)
            seen.add(key)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"rows": old}, fh, ensure_ascii=False, indent=1)
    print("saved %d rows -> %s" % (len(old), path))


def evaluate(path):
    rows = load(path)
    if not rows:
        print("no rows in %s" % path)
        return 1
    groups = {}
    for r in rows:
        q = quote(r.get("code"))
        if not q:
            continue
        tag = bucket(r)
        groups.setdefault(tag, []).append(q["chg"])
        print("%s %s 次日 %+.2f%% 组=%s" % (
            r.get("name", ""), r.get("code", ""), q["chg"], tag))
    for tag in ("net_sell", "vol2x", "net_pct2", "other"):
        vals = groups.get(tag) or []
        if vals:
            print("%s: n=%d mean=%+.2f%% min=%+.2f%% max=%+.2f%%" % (
                tag, len(vals), sum(vals) / len(vals), min(vals), max(vals)))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", default="", help="输出 json 路径")
    ap.add_argument("--eval", default="", help="待回验 json 路径")
    ap.add_argument("--from", dest="src", default="", help="--save 时的输入 json")
    args = ap.parse_args()
    if args.save:
        src = args.src or args.save
        save(args.save, load(src))
        return 0
    if args.eval:
        return evaluate(args.eval)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
