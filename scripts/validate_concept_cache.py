#!/usr/bin/env python3
"""Reject a restored concept-index cache that is worse than the committed copy.

The cache is meant to carry the freshest F10 index from the nightly brief, but
it can also contain an old or partial index.  Restoring it overwrites the
committed files, so a bad cache silently shrinks the index (2026-12-27:
1000 stocks, 0 concepts) and makes build_theme_crosswalk.py exit 3.

This guard compares the restored index with HEAD and restores the committed
files when the cache has fewer stocks or fewer stocks with concepts.
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stock_concepts as sc  # noqa: E402


def _has_concepts(entry: Any) -> bool:
    if isinstance(entry, dict):
        return bool(entry.get("concepts"))
    if isinstance(entry, list) and len(entry) > 1:
        return bool(entry[1])
    return False


def counts(doc: Dict[str, Any]) -> Tuple[int, int]:
    stocks = doc.get("stocks") or {}
    with_concepts = sum(1 for entry in stocks.values() if _has_concepts(entry))
    return len(stocks), with_concepts


def should_fallback(current: Tuple[int, int], committed: Tuple[int, int]) -> bool:
    """True when the restored cache is worse than the committed copy."""
    cur_stocks, cur_concepts = current
    base_stocks, base_concepts = committed
    if base_concepts <= 0:
        return False
    return cur_concepts < base_concepts or cur_stocks < base_stocks


def load_committed() -> Dict[str, Any]:
    raw = ""
    for path in sc.INDEX_PARTS:
        try:
            out = subprocess.check_output(
                ["git", "show", f"HEAD:{path}"], text=True, stderr=subprocess.DEVNULL
            )
        except subprocess.CalledProcessError:
            return {"meta": {}, "stocks": {}}
        raw += "".join(out.split())
    if not raw:
        return {"meta": {}, "stocks": {}}
    try:
        return json.loads(zlib.decompress(base64.b64decode(raw)).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {"meta": {}, "stocks": {}}


def main() -> int:
    current = sc.load_index()
    committed = load_committed()
    cur_counts = counts(current)
    base_counts = counts(committed)
    print(
        "concept index: restored "
        f"{cur_counts[0]} stocks/{cur_counts[1]} with concepts; "
        f"committed {base_counts[0]} stocks/{base_counts[1]} with concepts"
    )
    if should_fallback(cur_counts, base_counts):
        subprocess.check_call(["git", "checkout", "--", *sc.INDEX_PARTS])
        print("::warning::restored concept index is worse than committed copy; using committed copy")
        return 0
    if cur_counts[1] == 0:
        print("::error::concept index has no concepts after cache restore", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
