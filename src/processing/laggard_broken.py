# -*- coding: utf-8 -*-
"""2027-01-02：is_laggard_broken 后排破位观察规则（只落盘，不进决策）。

规则（首版，只观察）：
- 后排成员：题材 members 中 rank > 5 的成员；rank 缺失或 <=5 不算后排。
- 有效样本：至少有 2 只后排成员拥有截至观察日 >=20 根日线（收盘价）且最近两日
  收盘价有效；不足 2 只记「数据不足」，不记 False。
- 个股破位：最新收盘价 < MA20，且最新一日涨跌幅 <= -3%。
- 题材判定：有效后排成员中破位占比 >= 50% 记 True，否则 False。
- 不修改任何阈值、候选、排序或推送，只写观察文件。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

MIN_RANK = 5
MIN_LAGGARDS = 2
MA_DAYS = 20
DROP_PCT = -3.0
BROKEN_SHARE = 0.5


def _bars_until(bars: List[list], date: Optional[str]) -> List[list]:
    rows = [b for b in (bars or []) if isinstance(b, list) and len(b) >= 5]
    rows.sort(key=lambda b: str(b[0]))
    if date:
        rows = [b for b in rows if str(b[0]) <= str(date)]
    return rows


def _stock_state(bars: List[list]) -> Dict[str, Any]:
    rows = _bars_until(bars, None)
    if len(rows) < MA_DAYS + 1:
        return {"valid": False, "broken": False}
    try:
        closes = [float(b[4]) for b in rows[-(MA_DAYS + 1):]]
    except (TypeError, ValueError):
        return {"valid": False, "broken": False}
    last, prev = closes[-1], closes[-2]
    ma20 = sum(closes[-MA_DAYS:]) / MA_DAYS
    pct = (last / prev - 1.0) * 100.0 if prev else 0.0
    return {
        "valid": True,
        "broken": last < ma20 and pct <= DROP_PCT,
        "close": last,
        "ma20": round(ma20, 4),
        "pct": round(pct, 2),
    }


def classify_theme(
    theme: str, entry: Dict[str, Any], bars_by_code: Dict[str, List[list]], date: Optional[str] = None
) -> Dict[str, Any]:
    members = [m for m in (entry.get("members") or []) if isinstance(m, dict) and m.get("code")]
    laggards = [
        m for m in members if isinstance(m.get("rank"), int) and not isinstance(m.get("rank"), bool) and m.get("rank") > MIN_RANK
    ]
    details = []
    valid = 0
    broken = 0
    for m in laggards:
        code = str(m.get("code"))
        rows = _bars_until(bars_by_code.get(code) or [], date)
        st = _stock_state(rows)
        if st["valid"]:
            valid += 1
            broken += 1 if st["broken"] else 0
        details.append({"code": code, "name": m.get("name"), "rank": m.get("rank"), **st})
    if valid < MIN_LAGGARDS:
        state = "数据不足"
        flag = None
    else:
        flag = (broken / valid) >= BROKEN_SHARE
        state = "True" if flag else "False"
    return {
        "theme": theme,
        "state": state,
        "is_laggard_broken": flag,
        "laggard_total": len(laggards),
        "valid": valid,
        "broken": broken,
        "details": details,
    }


def replay(pool: Dict[str, Any], bars_by_code: Dict[str, List[list]], date: Optional[str] = None) -> Dict[str, Any]:
    themes = pool.get("themes") if isinstance(pool, dict) else pool
    items = []
    for name, entry in (themes or {}).items():
        if isinstance(entry, dict):
            items.append(classify_theme(name, entry, bars_by_code, date))
    counts = {"True": 0, "False": 0, "数据不足": 0}
    for it in items:
        counts[it["state"]] = counts.get(it["state"], 0) + 1
    return {
        "date": date,
        "rule": {
            "laggard_scope": f"rank > {MIN_RANK}",
            "min_laggards": MIN_LAGGARDS,
            "ma_days": MA_DAYS,
            "drop_pct": DROP_PCT,
            "broken_share": BROKEN_SHARE,
        },
        "themes_total": len(items),
        "state_counts": counts,
        "items": items,
    }


def save_day(
    date: Optional[str] = None,
    *,
    root: Optional[Path] = None,
    pool_path: str = "data/theme_pool/pool.json",
    cache_path: str = "data/theme_pool/members_60d.json",
    out_dir: str = "data/laggard_broken",
) -> Optional[Dict[str, Any]]:
    """每日落盘：读题材池与 60 日线缓存算一遍，写到 <out_dir>/<date>.json。

    - date 缺省取缓存里最新交易日；
    - 缓存最新 K 线日期早于 date 就不写，返回 None（当日 K 线还没到，不拿旧数据充数）；
    - 同一日期重复调用覆盖同一文件（幂等）；文件统一 LF。
    """
    base = Path(root) if root else Path(__file__).resolve().parents[2]
    try:
        pool = json.loads((base / pool_path).read_text(encoding="utf-8"))
        cache = json.loads((base / cache_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    bars = cache.get("bars") or {}
    latest = ""
    for rows in bars.values():
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, list) and row and str(row[0]) > latest:
                latest = str(row[0])
    date = str(date or latest)
    if not date or latest < date:
        return None
    result = replay(pool, bars, date=date)
    result["source"] = {
        "bars": cache_path,
        "members": pool_path,
        "bars_built_at": cache.get("built_at"),
        "short": len(cache.get("short") or []),
        "stale": len(cache.get("stale") or []),
    }
    out = base / out_dir / f"{date}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return result
