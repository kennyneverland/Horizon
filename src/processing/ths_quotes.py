# -*- coding: utf-8 -*-
"""同花顺个股行情补充：给资金流向里的领涨股补当日涨幅。

领涨股名与代码由连板网/东财给出，但源站不提供领涨股涨跌幅。这里用
``thsdk.a_share_quotes_by_code`` 按代码批量取 ``change_percent``（单位：%），
只补领涨股这一只，不拉完整成分涨幅序列。
"""

from __future__ import annotations

import json
import re
import urllib.request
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


def _six_code(raw: Any) -> str:
    full = ths_code(raw)
    return full[4:] if full else ""


def _eastmoney_secid(raw: Any) -> str:
    full = ths_code(raw)
    if not full:
        return ""
    return ("1." if full.startswith("USHA") else "0.") + full[4:]


def fetch_leader_pct_eastmoney(codes: Iterable[Any], timeout: float = 12.0) -> Dict[str, float]:
    """东财批量行情兜底：按 secids 取 f3 涨跌幅（%）。"""
    secids: List[str] = []
    for raw in codes:
        sid = _eastmoney_secid(raw)
        if sid and sid not in secids:
            secids.append(sid)
    if not secids:
        return {}
    out: Dict[str, float] = {}
    for i in range(0, len(secids), 50):
        url = (
            "https://push2.eastmoney.com/api/qt/ulist.np/get"
            "?fltt=2&invt=2&fields=f12,f3&secids=" + ",".join(secids[i : i + 50])
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", "replace"))
        for row in ((doc.get("data") or {}).get("diff") or []):
            code = str(row.get("f12") or "").strip()
            try:
                pct = float(row.get("f3"))
            except (TypeError, ValueError):
                continue
            if len(code) == 6:
                out[code] = round(pct, 2)
    return out


def fetch_leader_pct_tencent(codes: Iterable[Any], timeout: float = 12.0) -> Dict[str, float]:
    """腾讯行情末级兜底：qt.gtimg.cn 批量取涨跌幅（%）。"""
    uniq: List[str] = []
    for raw in codes:
        code = _six_code(raw)
        if code and code not in uniq:
            uniq.append(code)
    if not uniq:
        return {}
    out: Dict[str, float] = {}
    for i in range(0, len(uniq), 40):
        batch = uniq[i : i + 40]
        q = ",".join(
            ("sh" if c.startswith("6") else "bj" if c.startswith(("4", "8", "92")) else "sz") + c
            for c in batch
        )
        req = urllib.request.Request("https://qt.gtimg.cn/q=" + q, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("gbk", "replace")
        for line in text.split(";"):
            if '"' not in line:
                continue
            fields = line.split('"')[1].split("~")
            if len(fields) < 33:
                continue
            code = str(fields[2] or "").strip()
            try:
                pct = float(fields[32])
            except (TypeError, ValueError):
                continue
            if len(code) == 6:
                out[code] = round(pct, 2)
    return out


def attach_leader_pct(bf: Dict[str, Any], timeout: float = 20.0) -> Dict[str, Any]:
    """把领涨股涨幅写回 ``board_flow`` 的每一行（``leader_pct``）。

    幂等：已带 ``leader_pct_source`` 的表不再重复请求。主源同花顺，失败按
    ``eastmoney`` → ``tencent`` 逐级补齐缺失代码；全失败只记录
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

    requested = len({_six_code(c) for c in codes if _six_code(c)})
    pct_map: Dict[str, float] = {}
    sources: List[str] = []
    errors: List[str] = []

    def _merge(part: Dict[str, float], src: str) -> None:
        added = 0
        for code, pct in (part or {}).items():
            if code not in pct_map:
                pct_map[code] = pct
                added += 1
        if added and src not in sources:
            sources.append(src)

    for src, fetch in (
        ("ths", fetch_leader_pct),
        ("eastmoney", fetch_leader_pct_eastmoney),
        ("tencent", fetch_leader_pct_tencent),
    ):
        missing = [c for c in codes if _six_code(c) not in pct_map]
        if not missing:
            break
        try:
            _merge(fetch(missing, timeout=timeout), src)
        except Exception as exc:  # noqa: BLE001 - 缺涨幅不阻断资金表
            errors.append(f"{src}: {type(exc).__name__}: {exc}")

    matched = 0
    for r in rows:
        code = _six_code(r.get("leader_code"))
        if code in pct_map:
            r["leader_pct"] = pct_map[code]
            matched += 1
    bf["leader_pct_source"] = "+".join(sources) if matched else ""
    bf["leader_pct_matched"] = matched
    bf["leader_pct_requested"] = requested
    if errors:
        bf["leader_pct_fallback_errors"] = errors
    if matched:
        bf.pop("leader_pct_error", None)
    else:
        bf["leader_pct_error"] = "; ".join(errors) if errors else "no matched leader pct"
    return bf
