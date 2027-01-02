# -*- coding: utf-8 -*-
"""2027-01-02：用 60 日线缓存 + theme_pool 成员回放 is_laggard_broken（只落盘观察）。"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing.laggard_broken import save_day


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="")
    args = ap.parse_args(argv)
    result = save_day(args.date or None, root=ROOT)
    if result is None:
        print("SKIP 60日线缓存未覆盖目标日")
        return 1
    out = ROOT / "data" / "laggard_broken" / f"{result['date']}.json"
    print("WROTE", out)
    print("themes", result["themes_total"], "counts", result["state_counts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
