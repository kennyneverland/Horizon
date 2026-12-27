# -*- coding: utf-8 -*-
"""缓存 theme_pool 成员股 60 日线（同花顺 Financial API 主源，腾讯前复权兜底）。

主源：GET /api/a-share/prices/historical-batch，10 只/批，adjust=forward。
兜底：仅同花顺批次失败时，逐只取腾讯前复权日 K。
Key 只从环境变量 HITHINK_FINANCE_API_KEY 读取，不打印、不入库；缺失直接报错，
不得静默降级到腾讯。

输出 data/theme_pool/members_60d.json：取不到的代码不补 0，记录 missing；
不足 60 根的新股单列 short，不参与 is_laggard_broken。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
POOL_PATH = ROOT / "data" / "theme_pool" / "pool.json"
CACHE_PATH = ROOT / "data" / "theme_pool" / "members_60d.json"
KEY_ENV = "HITHINK_FINANCE_API_KEY"
API_URL = "https://fuyao.aicubes.cn/api/a-share/prices/historical-batch"
BATCH_SIZE = 10
THS_TIMEOUT = 20.0
TENCENT_TIMEOUT = 8.0
MAX_429_CONSECUTIVE = 3
TZ = ZoneInfo("Asia/Shanghai")


class ThsKeyError(RuntimeError):
    """Key 缺失或无效（code=2001/HTTP 401/403）。"""


class ThsRateLimit(RuntimeError):
    """同花顺返回 HTTP 429。"""


class ThsBatchError(RuntimeError):
    """同花顺批次失败（非 0 code、超时、解析失败等）。"""


def _api_key() -> str:
    key = str(os.environ.get(KEY_ENV) or "").strip()
    if not key:
        raise ThsKeyError(f"{KEY_ENV} 未配置，拒绝静默降级到腾讯")
    return key


def _thscode(code: str) -> str:
    code = str(code or "").strip()
    if code.startswith(("4", "8")) or code.startswith("920"):
        return code + ".BJ"
    if code.startswith(("6", "9")):
        return code + ".SH"
    return code + ".SZ"


def _date_str(ms: Any) -> str:
    return datetime.fromtimestamp(int(ms) / 1000, TZ).strftime("%Y-%m-%d")


def _bars_from_ths(rows: List[Dict[str, Any]]) -> List[list]:
    out: List[list] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            date = _date_str(row["date_ms"])
            open_p = float(row["open_price"])
            high_p = float(row["high_price"])
            low_p = float(row["low_price"])
            close_p = float(row["close_price"])
            volume = float(row["volume"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append([date, open_p, high_p, low_p, close_p, volume])
    out.sort(key=lambda item: item[0])
    return out[-60:]


def _fetch_ths_batch(
    codes: List[str], key: str, start_ms: int, end_ms: int
) -> Dict[str, List[list]]:
    query = urllib.parse.urlencode(
        {
            "thscodes": ",".join(_thscode(c) for c in codes),
            "interval": "1d",
            "start": start_ms,
            "end": end_ms,
            "adjust": "forward",
        }
    )
    request = urllib.request.Request(
        f"{API_URL}?{query}",
        headers={
            "X-api-key": key,
            "Accept": "application/json",
            "User-Agent": "Horizon/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=THS_TIMEOUT) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ThsRateLimit("HTTP 429") from exc
        if exc.code in (401, 403):
            raise ThsKeyError(f"HTTP {exc.code}") from exc
        raise ThsBatchError(f"HTTP {exc.code}") from exc
    except Exception as exc:  # noqa: BLE001 - 批次失败转腾讯兜底
        raise ThsBatchError(str(exc)) from exc
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ThsBatchError("invalid json") from exc
    code = doc.get("code")
    if code == 2001:
        raise ThsKeyError(f"code=2001 {doc.get('message') or ''}".strip())
    if code != 0:
        raise ThsBatchError(f"code={code} message={doc.get('message')}")
    out: Dict[str, List[list]] = {}
    for group in ((doc.get("data") or {}).get("item") or []):
        if not isinstance(group, dict):
            continue
        thscode = str(group.get("thscode") or "").strip().upper()
        code6 = thscode.split(".", 1)[0]
        bars = _bars_from_ths(group.get("item") or [])
        if code6 and bars:
            out[code6] = bars
    return out


def _fetch_tencent_once(code: str) -> List[list]:
    pre = "sh" if code.startswith("6") else ("bj" if code.startswith(("8", "4", "92")) else "sz")
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={pre}{code},day,,,60,qfq"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        doc = json.loads(urllib.request.urlopen(req, timeout=TENCENT_TIMEOUT).read().decode("utf-8", "replace"))
        rows = (((doc.get("data") or {}).get(pre + code) or {}).get("qfqday") or [])
        bars = [
            [r[0], float(r[1]), float(r[3]), float(r[4]), float(r[2]), float(r[5])]
            for r in rows[-60:]
            if len(r) >= 6
        ]
        bars.sort(key=lambda item: item[0])
        return bars
    except Exception:  # noqa: BLE001 - 单只兜底失败不拖垮整批
        return []


def _fetch_tencent(code: str) -> List[list]:
    """单只失败重试 1 次后才放弃；不补 0。"""
    for attempt in range(2):
        bars = _fetch_tencent_once(code)
        if bars:
            return bars
        if attempt == 0:
            time.sleep(0.5)
    return []


def _load_pool() -> Tuple[List[str], Dict[str, str]]:
    pool = json.loads(POOL_PATH.read_text(encoding="utf-8"))
    codes = set()
    names: Dict[str, str] = {}
    for theme in (pool.get("themes") or {}).values():
        for member in theme.get("members") or []:
            code = str(member.get("code") or "").strip()
            if len(code) == 6 and code.isdigit():
                codes.add(code)
                names.setdefault(code, str(member.get("name") or ""))
    return sorted(codes), names


def _load_existing() -> Dict[str, Any]:
    if not CACHE_PATH.is_file():
        return {}
    try:
        doc = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _denominator(codes: List[str], names: Dict[str, str]) -> Dict[str, Any]:
    """统一分母：theme_pool 成员去重；列出与 stock_concepts 的差异，不自动补数。"""
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        import stock_concepts as sc  # noqa: PLC0415

        index = sc.load_index([str(ROOT / p) for p in sc.INDEX_PARTS])
        stocks = index.get("stocks") or {}
        diff = [
            {"code": c, "name": names.get(c, "")}
            for c in codes
            if c not in stocks
        ]
        return {
            "theme_pool_members": len(codes),
            "stock_concepts": len(stocks),
            "diff": diff,
        }
    except Exception as exc:  # noqa: BLE001 - 口径说明不阻塞缓存
        return {
            "theme_pool_members": len(codes),
            "stock_concepts": None,
            "diff": [],
            "error": str(exc),
        }


def _write_cache(doc: Dict[str, Any]) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, CACHE_PATH)


def _build_doc(
    all_codes: List[str],
    bars: Dict[str, List[list]],
    sources: Dict[str, str],
    names: Dict[str, str],
    attempted: set,
    refreshed: set,
    today: str,
    denominator: Dict[str, Any],
    stats: Dict[str, int],
    stopped_reason: str,
) -> Dict[str, Any]:
    covered = [c for c in all_codes if bars.get(c)]
    missing = [c for c in all_codes if not bars.get(c)]
    short = [c for c in covered if len(bars[c]) < 60]
    stale = [c for c in covered if c not in refreshed]
    return {
        "schema": 2,
        "built_at": datetime.now(TZ).isoformat(timespec="seconds"),
        "source": "ths_financial+tencent_qfq",
        "requested": len(all_codes),
        "covered": len(covered),
        "missing": missing,
        "short": short,
        "stale": stale,
        "sources": {c: sources.get(c, "") for c in covered},
        "attempted_date": today,
        "attempted": sorted(attempted),
        "refreshed_date": today,
        "refreshed": sorted(refreshed),
        "denominator": denominator,
        "stats": stats,
        "stopped_reason": stopped_reason,
        "fields": ["date", "open", "high", "low", "close", "volume"],
        "bars": {c: bars[c] for c in covered},
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="缓存 theme_pool 成员股 60 日线")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 只（调试）；0=全部")
    ap.add_argument("--batch", type=int, default=1200, help="本次最多处理 N 只；0=不限")
    ap.add_argument("--budget", type=int, default=900, help="本次时间预算秒；0=不限")
    ap.add_argument("--force", action="store_true", help="忽略当日断点，强制重抓")
    args = ap.parse_args(argv)

    try:
        key = _api_key()
    except ThsKeyError as exc:
        print(f"cache_theme_pool_60d: {exc}", file=sys.stderr)
        return 1

    all_codes, names = _load_pool()
    target_codes = all_codes[: args.limit] if args.limit and args.limit > 0 else list(all_codes)
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    existing = _load_existing()
    old_schema = int(existing.get("schema") or 1)
    old_bars = existing.get("bars") if isinstance(existing.get("bars"), dict) else {}
    old_sources = existing.get("sources") if isinstance(existing.get("sources"), dict) else {}
    if not old_sources and old_bars:
        # 旧版脚本腾讯优先，已落盘条目按腾讯前复权续用；次日全量刷新会换回同花顺。
        old_sources = {c: "tencent_qfq" for c in old_bars}
    bars: Dict[str, List[list]] = {
        str(c): b for c, b in old_bars.items() if isinstance(b, list) and b
    }
    sources: Dict[str, str] = {str(c): str(s) for c, s in old_sources.items()}

    same_day = old_schema >= 2 and str(existing.get("built_at") or "")[:10] == today
    attempted_today = set()
    refreshed_today = set()
    if same_day and not args.force:
        if str(existing.get("attempted_date") or "") == today:
            attempted_today = set(existing.get("attempted") or [])
        if str(existing.get("refreshed_date") or "") == today:
            refreshed_today = set(existing.get("refreshed") or [])

    skip = set()
    if same_day and not args.force:
        skip = {c for c in target_codes if len(bars.get(c) or []) >= 60}
    pending = [c for c in target_codes if c not in skip]
    fresh = [c for c in pending if c not in attempted_today]
    retry = [c for c in pending if c in attempted_today]
    order = fresh + retry
    if args.batch and args.batch > 0:
        order = order[: args.batch]

    start_monotonic = time.monotonic()
    start_dt = datetime.now(TZ)
    end_ms = int(start_dt.timestamp() * 1000)
    start_ms = int((start_dt - timedelta(days=120)).timestamp() * 1000)
    stats = {
        "requests": 0,
        "ths_batches": 0,
        "ths_ok": 0,
        "tencent_fallback": 0,
        "tencent_ok": 0,
        "fallback_failed": 0,
        "rate_limited_429": 0,
    }
    stopped_reason = ""
    consecutive_429 = 0
    processed: set = set()
    attempted = set(attempted_today)
    refreshed = set(refreshed_today)
    since_write = 0
    denominator = _denominator(all_codes, names)

    for i in range(0, len(order), BATCH_SIZE):
        if args.budget and args.budget > 0 and time.monotonic() - start_monotonic > args.budget:
            stopped_reason = "budget"
            break
        chunk = order[i : i + BATCH_SIZE]
        result: Dict[str, List[list]] = {}
        batch_error = ""
        while True:
            try:
                stats["requests"] += 1
                result = _fetch_ths_batch(chunk, key, start_ms, end_ms)
                stats["ths_batches"] += 1
                consecutive_429 = 0
                break
            except ThsKeyError as exc:
                print(
                    f"cache_theme_pool_60d: 同花顺 Key 无效（{exc}），本趟停止且不写入缓存",
                    file=sys.stderr,
                )
                return 1
            except ThsRateLimit:
                stats["rate_limited_429"] += 1
                consecutive_429 += 1
                print(
                    f"cache_theme_pool_60d: 429 退避 {consecutive_429}/{MAX_429_CONSECUTIVE}",
                    file=sys.stderr,
                )
                if consecutive_429 >= MAX_429_CONSECUTIVE:
                    stopped_reason = "429"
                    batch_error = "429"
                    break
                time.sleep(1.5)
                continue
            except ThsBatchError as exc:
                batch_error = str(exc)
                print(
                    f"cache_theme_pool_60d: 同花顺批次失败 {chunk[0]}..{chunk[-1]}: {exc}",
                    file=sys.stderr,
                )
                break
        if stopped_reason == "429":
            break

        got: Dict[str, Tuple[List[list], str]] = {}
        if not batch_error:
            for code in chunk:
                if result.get(code):
                    got[code] = (result[code], "ths_financial")
        missing_chunk = [c for c in chunk if c not in got]
        for code in missing_chunk:
            stats["tencent_fallback"] += 1
            fallback = _fetch_tencent(code)
            if fallback:
                got[code] = (fallback, "tencent_qfq")
                stats["tencent_ok"] += 1
            else:
                stats["fallback_failed"] += 1

        for code in chunk:
            attempted.add(code)
            processed.add(code)
            if code in got:
                bars[code], sources[code] = got[code]
                refreshed.add(code)
        stats["ths_ok"] = sum(1 for c in refreshed if sources.get(c) == "ths_financial")
        since_write += len(chunk)
        if since_write >= 200:
            _write_cache(
                _build_doc(
                    all_codes, bars, sources, names, attempted, refreshed, today,
                    denominator, stats, stopped_reason,
                )
            )
            since_write = 0

    _write_cache(
        _build_doc(
            all_codes, bars, sources, names, attempted, refreshed, today,
            denominator, stats, stopped_reason,
        )
    )
    covered = sum(1 for c in all_codes if bars.get(c))
    missing_n = len(all_codes) - covered
    short_n = sum(1 for c in all_codes if bars.get(c) and len(bars[c]) < 60)
    ths_n = sum(1 for c in all_codes if bars.get(c) and sources.get(c) == "ths_financial")
    tencent_n = sum(1 for c in all_codes if bars.get(c) and sources.get(c) == "tencent_qfq")
    print(
        "cache_theme_pool_60d: "
        f"requested={len(all_codes)} covered={covered} missing={missing_n} short={short_n} "
        f"ths_financial={ths_n} tencent_qfq={tencent_n} "
        f"requests={stats['requests']} ths_batches={stats['ths_batches']} "
        f"fallback={stats['tencent_fallback']} fallback_ok={stats['tencent_ok']} "
        f"fallback_failed={stats['fallback_failed']} 429={stats['rate_limited_429']} "
        f"stopped={stopped_reason or 'none'}"
    )
    fresh_target = [c for c in target_codes if c not in skip and c not in attempted_today]
    unfinished = [c for c in fresh_target if c not in processed]
    if stopped_reason or unfinished:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
