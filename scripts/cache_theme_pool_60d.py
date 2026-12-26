# -*- coding: utf-8 -*-
"""缓存 theme_pool 成员股 60 日线（同花顺公开日 K），供 is_laggard_broken 等规则使用。

输出 data/theme_pool/members_60d.json；取不到的代码不补 0，记录 missing。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Referer": "https://stockpage.10jqka.com.cn/",
}


def _fetch_tencent(code: str) -> List[list]:
    pre = "sh" if code.startswith("6") else ("bj" if code.startswith(("8", "4", "92")) else "sz")
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={pre}{code},day,,,60,qfq"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        doc = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8", "replace"))
        rows = (((doc.get("data") or {}).get(pre + code) or {}).get("qfqday") or [])
        return [[r[0], float(r[1]), float(r[3]), float(r[4]), float(r[2]), float(r[5])] for r in rows[-60:] if len(r) >= 6]
    except Exception:
        return []


def _fetch(code: str) -> List[list]:
    bars = _fetch_tencent(code)
    if bars:
        return bars
    url = f"https://d.10jqka.com.cn/v6/line/hs_{code}/01/last.js"
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        text = urllib.request.urlopen(req, timeout=5).read().decode("gbk", "replace")
    except Exception:
        return []
    m = re.search(r'"data":"([^"]*)"', text)
    if not m:
        return _fetch_tencent(code)
    bars = []
    for part in m.group(1).split(";"):
        f = part.split(",")
        if len(f) < 6 or len(f[0]) != 8 or not f[0].isdigit():
            continue
        try:
            bars.append([f[0], float(f[1]), float(f[2]), float(f[3]), float(f[4]), float(f[5])])
        except (TypeError, ValueError):
            continue
    return bars[-60:] or _fetch_tencent(code)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只取前 N 只（调试）；0=全部")
    args = ap.parse_args()
    pool = json.loads((ROOT / "data" / "theme_pool" / "pool.json").read_text(encoding="utf-8"))
    codes = set()
    for theme in (pool.get("themes") or {}).values():
        for m in theme.get("members") or []:
            code = str(m.get("code") or "").strip()
            if len(code) == 6 and code.isdigit():
                codes.add(code)
    codes = sorted(codes)
    if args.limit:
        codes = codes[: args.limit]
    out: Dict[str, List[list]] = {}
    missing: List[str] = []
    with ThreadPoolExecutor(max_workers=16) as ex:
        for code, bars in zip(codes, ex.map(_fetch, codes)):
            if bars:
                out[code] = bars
            else:
                missing.append(code)
    doc = {
        "schema": 1,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "source": "tencent_kline+ths_public_kline",
        "requested": len(codes),
        "covered": len(out),
        "missing": missing,
        "fields": ["date", "open", "high", "low", "close", "volume"],
        "bars": out,
    }
    dest = ROOT / "data" / "theme_pool" / "members_60d.json"
    dest.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"cache_theme_pool_60d: {len(out)}/{len(codes)} 只，缺 {len(missing)}，写入 {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
