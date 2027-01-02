# -*- coding: utf-8 -*-
"""2027-01-02 B2：板块主力净额 3/5/10 日自算（只观察，不改选择逻辑）。

口径：
- 只从 MIN_DATE=2026-12-28 起算；窗口包含当日在内最近 N 个交易日，且窗口内
  每个交易日都 >= MIN_DATE，否则返回空窗口。
- 窗口内每个交易日的 strength_all.main_force_net 都必须是数值才累加；
  缺文件、缺行、null 任一项即留空 None，不补 0、不用更早日期顶替。
- 字段名：main_force_net_3d / main_force_net_5d / main_force_net_10d（亿元）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

MIN_DATE = "2026-12-28"
WINDOWS = (3, 5, 10)


def _iso(value: Any) -> str:
    s = str(value or "").strip().replace("-", "")
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return str(value or "").strip()


def load_calendar(root: str = "data", target: Optional[str] = None) -> List[str]:
    path = Path(root) / "ths_trading_days.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    days = sorted({_iso(x) for x in (doc.get("days") or []) if _iso(x)})
    want = _iso(target) if target else ""
    if want and want not in days:
        # 缓存未覆盖目标日（月初第一趟）：与 ths_stock_metrics._flow_trading_window 同做法，
        # 调一次同花顺交易日历并合并回缓存；失败就用现有缓存，窗口算不出就留空。
        try:
            from datetime import datetime, timedelta

            from . import ths_finance

            anchor = datetime.strptime(want.replace("-", ""), "%Y%m%d")
            start = (anchor - timedelta(days=30)).strftime("%Y%m%d")
            fetched = ths_finance.trading_days(start, want)
            if fetched:
                ths_finance._save_trading_cache(str(path), fetched)
                days = sorted(set(days) | {_iso(x) for x in fetched})
        except Exception:  # noqa: BLE001 - 日历刷新失败按现有缓存走
            pass
    return days


def trading_window(date: str, n: int, calendar: Sequence[str]) -> List[str]:
    target = _iso(date)
    days = sorted({_iso(x) for x in calendar if _iso(x)})
    if n <= 0 or target not in days:
        return []
    win = [d for d in days if d <= target][-n:]
    if len(win) != n or win[-1] != target:
        return []
    if any(d < MIN_DATE for d in win):
        return []
    return win


def attach_main_force_nd(
    date: str,
    rows: List[Dict[str, Any]],
    *,
    root: str = "data",
    history_dir: Optional[Path] = None,
    calendar: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """给 strength_all 行补 main_force_net_3d/5d/10d；只处理 date >= MIN_DATE。"""
    target = _iso(date)
    if not rows or target < MIN_DATE:
        return rows
    cal = list(calendar) if calendar is not None else load_calendar(root, target)
    base = Path(history_dir) if history_dir is not None else Path(root) / "market_history"
    docs: Dict[str, Optional[Dict[str, Any]]] = {}

    def day_value(day: str, name: str, current: Dict[str, Any]) -> Any:
        if day == target:
            return current.get("main_force_net")
        if day not in docs:
            try:
                docs[day] = json.loads((base / f"{day}.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                docs[day] = None
        doc = docs[day]
        if not isinstance(doc, dict):
            return None
        for r in doc.get("strength_all") or []:
            if isinstance(r, dict) and str(r.get("name") or "") == name:
                return r.get("main_force_net")
        return None

    windows = {n: trading_window(target, n, cal) for n in WINDOWS}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")
        for n in WINDOWS:
            field = f"main_force_net_{n}d"
            win = windows[n]
            vals: Optional[List[float]] = [] if win and name else None
            if vals is not None:
                for day in win:
                    v = day_value(day, name, row)
                    if not isinstance(v, (int, float)) or isinstance(v, bool):
                        vals = None
                        break
                    vals.append(float(v))
            row[field] = round(sum(vals), 2) if vals is not None else None
    return rows
