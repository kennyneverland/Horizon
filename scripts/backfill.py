# -*- coding: utf-8 -*-
"""统一回填：推荐票 D+1 / D+3 / D+10 宽表（来源：早报、晚报明日关注、影子记录）。

行情取同花顺公开日 K（d.10jqka.com.cn），取不到或尚未到验证日一律留 null，不写 0。
输出 data/backfill/<end>.json。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date as Date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Referer": "https://stockpage.10jqka.com.cn/",
}
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.processing import market_calendar  # noqa: E402


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _trading_days(start: str, end: str) -> List[str]:
    cur = Date.fromisoformat(start)
    stop = Date.fromisoformat(end)
    out = []
    while cur <= stop:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _name_map() -> Dict[str, str]:
    doc = _load(ROOT / "data" / "stock_codes.json") or {}
    out = {}
    if isinstance(doc, dict):
        for k, v in doc.items():
            if isinstance(k, str) and len(k) == 6 and k.isdigit():
                out[k] = str(v if not isinstance(v, dict) else v.get("name") or "")
    return out


def _collect(start: str, end: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    names = _name_map()
    # 休市日档案（2027-01-01 元旦按计划出版的早报与影子记录）没有自己的 K 线，
    # 进宽表只会是一批全空的 d1/d3/d10 行，按交易日历整日跳过。
    skipped_holiday = set()
    # 晚报明日关注
    for p in sorted((ROOT / "data" / "verify").glob("*.json")):
        d = p.stem
        if not (start <= d <= end):
            continue
        if not market_calendar.is_session(d, "CN"):
            skipped_holiday.add(d)
            continue
        doc = _load(p) or {}
        for r in doc.get("rows") or []:
            code = str(r.get("code") or "").strip()
            if len(code) != 6 or not code.isdigit():
                continue
            rows.append({
                "date": d, "code": code, "name": str(r.get("name") or names.get(code) or ""),
                "source": "晚报明日关注", "tier": str(r.get("bucket") or ""),
                "rule_version": 1, "theme": str(r.get("theme_flag") or ""), "sector": "",
            })
    # 早报关联个股
    for p in sorted((ROOT / "data" / "morning_history").glob("*.json")):
        d = p.stem
        if not (start <= d <= end):
            continue
        if not market_calendar.is_session(d, "CN"):
            skipped_holiday.add(d)
            continue
        doc = _load(p) or {}
        for item in doc.get("items") or []:
            for th in item.get("themes") or []:
                theme = str(th.get("name") or "")
                for m in th.get("members") or []:
                    raw = str(m or "")
                    hit = re.search(r"[（(](\d{6})[)）]", raw)
                    if not hit:
                        hit = re.search(r"(\d{6})", raw)
                    if not hit:
                        continue
                    code = hit.group(1)
                    name = re.sub(r"[（(].*$|\s*\d{6}.*$", "", raw).strip()
                    rows.append({
                        "date": d, "code": code, "name": name or names.get(code, ""),
                        "source": "早报", "tier": "", "rule_version": 1,
                        "theme": theme, "sector": "",
                    })
    # 影子记录
    gs = ROOT / "log" / "gate_shadow.jsonl"
    if gs.exists():
        for line in gs.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            d = str(r.get("date") or "")
            code = str(r.get("code") or "").strip()
            if not (start <= d <= end) or len(code) != 6 or not code.isdigit():
                continue
            if not market_calendar.is_session(d, "CN"):
                skipped_holiday.add(d)
                continue
            rows.append({
                "date": d, "code": code, "name": names.get(code, ""),
                "source": "影子记录", "tier": str(r.get("tier") or ""),
                "rule_version": r.get("rule_version"), "theme": str(r.get("theme") or ""),
                "sector": "",
            })
    if skipped_holiday:
        print(
            "backfill: 休市日档案不进宽表：" + "、".join(sorted(skipped_holiday)),
            file=sys.stderr,
        )
    # 去重：同一 date/code/source/theme 只留一条
    seen = set()
    uniq = []
    for r in rows:
        k = (r["date"], r["code"], r["source"], r["theme"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)
    return uniq


def _kline(code: str) -> List[tuple]:
    url = f"https://d.10jqka.com.cn/v6/line/hs_{code}/01/last.js"
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        text = urllib.request.urlopen(req, timeout=8).read().decode("gbk", "replace")
    except Exception:
        return []
    m = re.search(r'"data":"([^"]*)"', text)
    if not m:
        return []
    bars = []
    for part in m.group(1).split(";"):
        f = part.split(",")
        if len(f) < 5 or len(f[0]) != 8 or not f[0].isdigit():
            continue
        try:
            bars.append((f"{f[0][:4]}-{f[0][4:6]}-{f[0][6:]}", float(f[4])))
        except (TypeError, ValueError):
            continue
    return bars


def _pct(a: float, b: float) -> float:
    return round((b / a - 1.0) * 100.0, 2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="", help="推荐日起点 YYYY-MM-DD")
    ap.add_argument("--end", default="", help="推荐日终点 YYYY-MM-DD")
    ap.add_argument("--days", type=int, default=15, help="未给 start/end 时取最近 N 个交易日")
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "backfill"))
    args = ap.parse_args()
    # 可用日期来自 verify 文件
    avail = sorted(p.stem for p in (ROOT / "data" / "verify").glob("*.json"))
    if not avail:
        print("backfill: data/verify 为空")
        return 1
    end = args.end or avail[-1]
    start = args.start or (avail[-args.days] if len(avail) >= args.days else avail[0])
    rows = _collect(start, end)
    codes = sorted({r["code"] for r in rows})
    print(f"backfill: {start}~{end} 推荐行 {len(rows)}，股票 {len(codes)}")
    closes: Dict[str, Dict[str, float]] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for code, bars in zip(codes, ex.map(_kline, codes)):
            closes[code] = {d: c for d, c in bars}
    for r in rows:
        cmap = closes.get(r["code"]) or {}
        dates = sorted(cmap)
        base = cmap.get(r["date"])
        def at(offset: int):
            if base is None:
                return None
            later = [d for d in dates if d > r["date"]]
            if len(later) < offset:
                return None
            return _pct(base, cmap[later[offset - 1]])
        r["d1"] = at(1)
        r["d3"] = at(3)
        r["d10"] = at(10)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{end}.json"
    doc = {"schema": 1, "start": start, "end": end, "rows": rows}
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"backfill: 写入 {out}（{len(rows)} 行）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
