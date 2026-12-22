"""\u6da8\u505c\u6c60\u9010\u53ea\u540d\u5355\u7684\u5b57\u6bb5\u5f52\u4e00\u5316\u4e0e\u843d\u76d8\u3002

\u4e1c\u8d22 pool \u8fd4\u56de\u7684\u662f\u5b83\u81ea\u5df1\u7684\u77ed\u5b57\u6bb5\uff08c/n/zdp/ltsz/hs/fund/fbt/lbt/zbc/lbc/hybk\uff09\uff0c
\u4e0d\u662f code/name/boards \u8fd9\u7c7b\u89c4\u8303\u5316\u540d\u30022026-12-06 \u53d1\u73b0\u6309\u89c4\u8303\u5316\u540d\u53d6\u4f1a\u5bfc\u81f4\n\u6bcf\u4e00\u884c\u90fd\u56e0\u7f3a name \u88ab\u8fc7\u6ee4\uff0c\u5199\u51fa\u7684\u662f rows: []\u3002\u8fd9\u91cc\u4e24\u8fb9\u90fd\u8ba4\uff0c\u63a5\u53e3\u6539\u5b57\u6bb5\u4e5f\u4e0d\u81f3\u4e8e\u518d\u9759\u9ed8\u7a7a\u3002

\u62bd\u6210\u72ec\u7acb\u6a21\u5757\u7684\u539f\u56e0\uff1a\u6536\u76d8\u590d\u76d8\uff08post_market\uff09\u548c\u5386\u53f2\u56de\u8865\uff08backfill\uff09\u90fd\u8981\u7528\u540c\u4e00\u5957\u6620\u5c04\uff0c
\u5404\u5199\u4e00\u4efd\u8fdf\u65e9\u4f1a\u5bf9\u4e0d\u4e0a\u3002
"""

from __future__ import annotations

import json
from datetime import datetime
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
    ("boards", ("lbc", "boards", "continue_day_cnt")),
    ("sector", ("hybk", "sector")),
    ("reason", ("reason", "limit_up_reason")),
    ("max_seal_amount", ("max_fund", "max_seal_money")),
    ("is_st", ("is_st",)),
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
        code = str(row.get("c") or row.get("code") or row.get("ticker") or "").strip()
        if "." in code:
            code = code.split(".", 1)[0]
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


def compare_rows(
    primary: Iterable[Any], fallback: Iterable[Any]
) -> Dict[str, Any]:
    """两个涨停池的差异，供源切换的日对照日志用。"""
    p_rows = normalize_rows(primary)
    f_rows = normalize_rows(fallback)
    p = {str(r.get("code") or ""): r for r in p_rows if r.get("code")}
    f = {str(r.get("code") or ""): r for r in f_rows if r.get("code")}
    only_p = [{"code": c, "name": p[c].get("name") or ""} for c in sorted(set(p) - set(f))]
    only_f = [{"code": c, "name": f[c].get("name") or ""} for c in sorted(set(f) - set(p))]
    return {
        "primary_count": len(p),
        "fallback_count": len(f),
        "intersection_count": len(set(p) & set(f)),
        "only_primary": only_p,
        "only_fallback": only_f,
    }


def save(
    payload_rows: Iterable[Any],
    date: str,
    out_dir: Path,
    *,
    source: str = "",
    fetched_at: str = "",
) -> int:
    """\u5199\u4e00\u5929\u7684\u6da8\u505c\u6c60\uff0c\u8fd4\u56de\u5199\u5165\u6761\u6570\u3002\u91cd\u8dd1\u8986\u76d6\u3002

    ``source`` / ``fetched_at`` \u662f\u7559\u75d5\u5b57\u6bb5\u3002\u6982\u5ff5\u4fa7 m \u9760\u300c\u6210\u5206\u80a1 \u2229 \u6da8\u505c\u4ee3\u7801\u300d
    \u7b97\uff0c\u8fd9\u4efd\u4ee3\u7801\u96c6\u5408\u662f\u5171\u632f\u5757\u552f\u4e00\u7684\u57fa\u7840\u6570\u636e\u4f9d\u8d56\u2014\u2014\u6362\u6e90\u65f6\u5fc5\u987b\u770b\u5f97\u51fa\u54ea\u5929\u7684
    \u6587\u4ef6\u662f\u54ea\u5bb6\u7ed9\u7684\u3001\u4ec0\u4e48\u65f6\u5019\u53d6\u7684\uff0c\u5426\u5219\u53e3\u5f84\u53d8\u5316\u65e0\u6cd5\u5f52\u56e0\u3002

    \u4e24\u6761\u523b\u610f\u7684\u53d6\u820d\uff1a
    - \u7a7a ``source`` \u4e0d\u843d\u8fd9\u4e2a\u5b57\u6bb5\u3002\u5386\u53f2\u6587\u4ef6\u672c\u6765\u5c31\u6ca1\u6709\u6765\u6e90\u8bb0\u5f55\uff0c\u4e0d\u62ff\u63a8\u65ad\u503c
      \u56de\u586b\uff08\u4ee3\u7801\u91cc\u5199\u5165\u8def\u5f84\u53ea\u6709\u4e1c\u8d22\u4e24\u5904\uff0c\u4f46\u90a3\u662f\u63a8\u65ad\uff0c\u4e0d\u662f\u5f53\u65f6\u7684\u8bb0\u5f55\uff09\u3002
    - ``fetched_at`` \u7f3a\u7701\u53d6\u5199\u5165\u65f6\u523b\uff0c\u8fd9\u662f\u53ef\u89c2\u6d4b\u4e8b\u5b9e\uff0c\u4e0d\u7b97\u7f16\u9020\u3002
    """
    slim = normalize_rows(payload_rows)
    if not date or not slim:
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    doc: Dict[str, Any] = {"date": date}
    if source:
        doc["source"] = source
    doc["fetched_at"] = fetched_at or datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["rows"] = slim
    (out_dir / f"{date}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return len(slim)
