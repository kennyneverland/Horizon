# -*- coding: utf-8 -*-
"""同花顺个股行情补充：给资金流向里的领涨股补当日涨幅。

领涨股名与代码由连板网/东财给出，但源站不提供领涨股涨跌幅。这里用
``thsdk.a_share_quotes_by_code`` 按代码批量取 ``change_percent``（单位：%），
只补领涨股这一只，不拉完整成分涨幅序列。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional


def ths_code(raw: Any) -> str:
    """``sz300472`` / ``300472`` / ``USZA300472`` → 同花顺完整代码。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    low = s.lower()
    if low.startswith(("usha", "usza", "ustm")):
        code = re.sub(r"\D", "", s[4:])
        if len(code) != 6:
            return ""
        return low[:4].upper() + code
    if low.startswith(("sh", "sz", "bj")):
        code = re.sub(r"\D", "", s[2:])
        if len(code) != 6:
            return ""
        return {"sh": "USHA", "sz": "USZA", "bj": "USTM"}[low[:2]] + code
    code = re.sub(r"\D", "", s)
    if len(code) != 6:
        return ""
    if code.startswith("6"):
        return "USHA" + code
    if code.startswith(("0", "3")):
        return "USZA" + code
    return "USTM" + code


def fetch_leader_pct(codes: Iterable[Any], timeout: float = 20.0) -> Dict[str, float]:
    """按 6 位代码返回当日涨跌幅（%）。同花顺不可用时抛，由调用方降级。"""
    full_codes: List[str] = []
    seen = set()
    for raw in codes:
        full = ths_code(raw)
        if full and full not in seen:
            seen.add(full)
            full_codes.append(full)
    if not full_codes:
        return {}

    import thsdk  # noqa: PLC0415 - 可选依赖，未安装时由调用方降级

    thsdk.auth()
    rows = thsdk.a_share_quotes_by_code(full_codes, timeout=timeout) or []
    out: Dict[str, float] = {}
    for row in rows:
        code = str(getattr(row, "code", "") or "")
        pct = getattr(row, "change_percent", None)
        if code and isinstance(pct, (int, float)):
            out[code] = round(float(pct), 2)
    return out


def attach_leader_pct(bf: Dict[str, Any], timeout: float = 20.0) -> Dict[str, Any]:
    """把领涨股涨幅写回 ``board_flow`` 的每一行（``leader_pct``）。

    幂等：已带 ``leader_pct_source`` 的表不再重复请求。同花顺失败只记录
    ``leader_pct_error``，不阻断资金流向主表。
    """
    if not isinstance(bf, dict) or bf.get("leader_pct_source"):
        return bf
    rows: List[Dict[str, Any]] = [
        r
        for r in (bf.get("industry") or []) + (bf.get("concept") or [])
        if isinstance(r, dict)
    ]
    for r in rows:
        r.setdefault("leader_pct", None)
    codes = [r.get("leader_code") for r in rows if r.get("leader_code")]
    if not codes:
        bf["leader_pct_source"] = ""
        bf["leader_pct_matched"] = 0
        bf["leader_pct_requested"] = 0
        return bf
    try:
        pct_map = fetch_leader_pct(codes, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 缺涨幅不阻断资金表
        bf["leader_pct_source"] = ""
        bf["leader_pct_error"] = f"{type(exc).__name__}: {exc}"
        return bf

    matched = 0
    for r in rows:
        full = ths_code(r.get("leader_code"))
        code = full[4:] if full else ""
        if code in pct_map:
            r["leader_pct"] = pct_map[code]
            matched += 1
    bf["leader_pct_source"] = "ths" if matched else ""
    bf["leader_pct_matched"] = matched
    bf["leader_pct_requested"] = len({ths_code(c) for c in codes if ths_code(c)})
    return bf
