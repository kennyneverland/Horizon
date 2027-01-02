# -*- coding: utf-8 -*-
"""2027-01-02：用 60 日线缓存 + theme_pool 成员回放 is_laggard_broken（只落盘观察）。"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing.laggard_broken import replay


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="")
    args = ap.parse_args(argv)
    pool = json.loads((ROOT / "data/theme_pool/pool.json").read_text(encoding="utf-8"))
    cache = json.loads((ROOT / "data/theme_pool/members_60d.json").read_text(encoding="utf-8"))
    bars = cache.get("bars") or {}
    date = args.date
    if not date:
        last_dates = [str(b[-1][0]) for b in bars.values() if isinstance(b, list) and b]
        date = max(last_dates) if last_dates else ""
    result = replay(pool, bars, date=date or None)
    result["source"] = {
        "bars": "data/theme_pool/members_60d.json",
        "members": "data/theme_pool/pool.json",
        "bars_built_at": cache.get("built_at"),
        "short": len(cache.get("short") or []),
        "stale": len(cache.get("stale") or []),
    }
    out = ROOT / "data" / "laggard_broken" / f"{date}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("WROTE", out)
    print("themes", result["themes_total"], "counts", result["state_counts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
