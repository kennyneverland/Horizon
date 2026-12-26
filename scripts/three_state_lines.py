# -*- coding: utf-8 -*-
"""三态判据定线：按最近 3–5 个交易日 new/none/adverse 占比均值，落盘阈值文件。

优先读 data/theme_verify/<date>.json；缺失时用 data/focus_themes 上一交易日 +
 data/news_pool 当日标题/摘要复算（与早报 theme_verify 同一判定函数）。
输出 data/gate_metrics/three_state_lines.json，默认不启用，待消费端接入。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing import theme_verify  # noqa: E402


def _load(p: Path) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _articles(date: str) -> List[Dict[str, str]]:
    doc = _load(ROOT / "data" / "news_pool" / f"{date}.json") or {}
    out = []
    for it in doc.get("items") or []:
        out.append({"title": str(it.get("title") or ""), "summary": str(it.get("excerpt") or "")})
    return out


def _reconstruct(date: str) -> Dict[str, int]:
    ft_dir = ROOT / "data" / "focus_themes"
    prev = sorted(p.stem for p in ft_dir.glob("*.json") if p.stem < date)
    if not prev:
        return {}
    doc = _load(ft_dir / f"{prev[-1]}.json") or {}
    articles = _articles(date)
    dist = {theme_verify.STATE_NEW: 0, theme_verify.STATE_NONE: 0, theme_verify.STATE_ADVERSE: 0}
    n = 0
    for rows in (doc.get("buckets") or {}).values():
        for row in rows or []:
            theme = str(row.get("theme") or "").strip()
            if not theme:
                continue
            v = theme_verify.verify_theme(theme, row.get("stocks") or [], articles)
            state = v.get("state")
            if state in dist:
                dist[state] += 1
                n += 1
    return dist if n else {}


def main() -> int:
    days: List[Dict[str, Any]] = []
    tv_dir = ROOT / "data" / "theme_verify"
    for p in sorted(tv_dir.glob("*.json")) if tv_dir.exists() else []:
        doc = _load(p) or {}
        dist = doc.get("distribution") or {}
        total = sum(int(dist.get(k) or 0) for k in ("new", "none", "adverse"))
        if total:
            days.append({"date": p.stem, "total": total, **{k: round(100.0 * int(dist.get(k) or 0) / total, 2) for k in ("new", "none", "adverse")}})
    if not days:
        for p in sorted((ROOT / "data" / "news_pool").glob("*.json")):
            dist = _reconstruct(p.stem)
            total = sum(dist.values())
            if total:
                days.append({"date": p.stem, "total": total, **{k: round(100.0 * dist[k] / total, 2) for k in ("new", "none", "adverse")}})
    lines = {"new_pct": [20, 50], "none_pct": [40, 70], "adverse_pct": [5, 20]}
    rolling = []
    for i in range(len(days)):
        window = days[max(0, i - 4): i + 1]
        if not window:
            continue
        row = {"date": days[i]["date"], "window_days": len(window)}
        for k in ("new", "none", "adverse"):
            row[f"{k}_mean_pct"] = round(sum(d[k] for d in window) / len(window), 2)
        rolling.append(row)
    last5 = rolling[-5:]
    out = {
        "schema": 1,
        "source": "theme_verify" if (ROOT / "data" / "theme_verify").exists() and any((ROOT / "data" / "theme_verify").glob("*.json")) else "focus_themes+news_pool_recompute",
        "sample_days": len(days),
        "days": days,
        "rolling": rolling,
        "lines_pct": lines,
        "last_5d_mean_pct": {k: round(sum(r[f"{k}_mean_pct"] for r in last5) / len(last5), 2) for k in ("new", "none", "adverse")} if last5 else {},
        "enabled": False,
        "note": "已按 3–5 日均值落盘定线；消费端尚未接入，先落盘不启用。" if days else "无可用三态样本，保留经验区间，未启用。",
    }
    out_path = ROOT / "data" / "gate_metrics" / "three_state_lines.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"three_state_lines: 样本 {len(days)} 天，写入 {out_path}")
    if last5:
        print("last_5d_mean_pct", out["last_5d_mean_pct"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
