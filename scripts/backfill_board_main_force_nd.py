# -*- coding: utf-8 -*-
"""2027-01-02 B2：给 2026-12-28 起已落盘的 market_history 补 3/5/10 日字段（缺日留空）。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing.board_main_force import MIN_DATE, attach_main_force_nd


def main() -> int:
    base = ROOT / "data" / "market_history"
    files = sorted(p for p in base.glob("*.json") if p.stem >= MIN_DATE)
    for p in files:
        doc = json.loads(p.read_text(encoding="utf-8"))
        rows = doc.get("strength_all") or []
        attach_main_force_nd(p.stem, rows, root=str(ROOT / "data"), history_dir=base)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        nonnull = sum(1 for r in rows if isinstance(r.get("main_force_net_3d"), (int, float)))
        print(p.stem, "rows", len(rows), "3d_nonnull", nonnull)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
