"""\u6da8\u505c\u6c60\u9010\u53ea\u540d\u5355\u7684\u5b57\u6bb5\u5f52\u4e00\u5316\u4e0e\u843d\u76d8\u3002

\u4e1c\u8d22 pool \u8fd4\u56de\u7684\u662f\u5b83\u81ea\u5df1\u7684\u77ed\u5b57\u6bb5\uff08c/n/zdp/ltsz/hs/fund/fbt/lbt/zbc/lbc/hybk\uff09\uff0c
\u4e0d\u662f code/name/boards \u8fd9\u7c7b\u89c4\u8303\u5316\u540d\u30022026-12-06 \u53d1\u73b0\u6309\u89c4\u8303\u5316\u540d\u53d6\u4f1a\u5bfc\u81f4\n\u6bcf\u4e00\u884c\u90fd\u56e0\u7f3a name \u88ab\u8fc7\u6ee4\uff0c\u5199\u51fa\u7684\u662f rows: []\u3002\u8fd9\u91cc\u4e24\u8fb9\u90fd\u8ba4\uff0c\u63a5\u53e3\u6539\u5b57\u6bb5\u4e5f\u4e0d\u81f3\u4e8e\u518d\u9759\u9ed8\u7a7a\u3002

\u62bd\u6210\u72ec\u7acb\u6a21\u5757\u7684\u539f\u56e0\uff1a\u6536\u76d8\u590d\u76d8\uff08post_market\uff09\u548c\u5386\u53f2\u56de\u8865\uff08backfill\uff09\u90fd\u8981\u7528\u540c\u4e00\u5957\u6620\u5c04\uff0c
\u5404\u5199\u4e00\u4efd\u8fdf\u65e9\u4f1a\u5bf9\u4e0d\u4e0a\u3002
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List

FIELD_MAP = (
    ("pct", ("zdp", "pct")),
    ("amount", ("amount",)),
    ("float_mv", ("ltsz", "float_mv")),
    ("turnover", ("hs", "turnover")),
    ("seal_amount", ("fund", "seal_amount")),
    ("first_seal", ("fbt", "first_seal")),
    ("last_seal", ("lbt", "last_seal")),
    ("open_times", ("zbc", "open_times")),
    ("boards", ("lbc", "boards")),
    ("sector", ("hybk", "sector")),
)


def normalize_rows(rows: Iterable[Any]) -> List[Dict[str, Any]]:
    """\u4e1c\u8d22\u77ed\u5b57\u6bb5\u6216\u89c4\u8303\u5316\u5b57\u6bb5\uff0c\u7edf\u4e00\u6210 code/name + \u5341\u4e2a\u884c\u60c5\u5b57\u6bb5\u3002"""
    slim: List[Dict[str, Any]] = []
    seen = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = row.get("n") or row.get("name")
        if not name:
            continue
        # 东财 pool 会返回完全重复的记录（2026-12-06：11-30 返回 226 行，但只有 105 只真实股票，
        # 同一只最多重复 4 次、字段全同）。不去重会把题材家数直接吹胀一倍以上。
        code = str(row.get("c") or row.get("code") or "").strip()
        if code and code in seen:
            continue
        if code:
            seen.add(code)
        item: Dict[str, Any] = {"code": code, "name": name}
        for out_key, src_keys in FIELD_MAP:
            for src_key in src_keys:
                val = row.get(src_key)
                if val not in (None, ""):
                    item[out_key] = val
                    break
        slim.append(item)
    return slim


def save(payload_rows: Iterable[Any], date: str, out_dir: Path) -> int:
    """\u5199\u4e00\u5929\u7684\u6da8\u505c\u6c60\uff0c\u8fd4\u56de\u5199\u5165\u6761\u6570\u3002\u91cd\u8dd1\u8986\u76d6\u3002"""
    slim = normalize_rows(payload_rows)
    if not date or not slim:
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{date}.json").write_text(
        json.dumps({"date": date, "rows": slim}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return len(slim)
