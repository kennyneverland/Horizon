# -*- coding: utf-8 -*-
"""早报关联个股指标（2026-12-23 用户方案第 3 条，全部同花顺口径）。

- 昨日涨跌幅、60 日涨幅、距 60 日高点：同花顺日线（d.10jqka.com.cn 公开日 K，
  截至上一交易日收盘），取不到返回 None，页面标「—」，不补 0。
- 今日 09:45 涨跌幅：读 `data/opening/<YYYYMMDD>.json` 的 `stock_quotes`
  （09:50 开盘窗口落盘，口径同概念快照）；未落盘标「—」。
- 前日及前5日主力净额：读前一交易日 `data/stock_flow/<YYYY-MM-DD>.json`（盘后落盘，
  同花顺个股资金流，source=ths 才采用）；未落盘或非 ths 标「—」，不补 0。
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .theme_key import unescape_markdown_label

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Referer": "https://stockpage.10jqka.com.cn/",
}
KLINE_URL = "https://d.10jqka.com.cn/v6/line/hs_{code}/01/last.js"
QUOTE_URL = "https://d.10jqka.com.cn/v6/realhead/hs_{code}/last.js"
TIMEOUT = 8.0
CST = timezone(timedelta(hours=8))
logger = logging.getLogger(__name__)
# 2026-12-29 A5（用户同意）：概念、行业并行取数，连续 3 个交易日失败即熔断，
# 熔断期内不再调用（当日直接留空只记日志），7 天后复测一次；任一侧有数据即清零。
# 2027-01-01 复测：本机冷启动（无会话文件、显式账号）认证 0.33s、概念 390 行 0.37s、
# 行业 90 行 0.32s；12-30、12-31 CI 内概念/行业在 12s 单次预算内没返回，而同进程里
# 用 60s 预算的 stock_flow 两批都成功，说明是 CI 到同花顺的耗时远高于本机、不是接口
# 不可用。单次预算对齐 stock_flow 的 60s，总等待给到 2 个串行调用 + 10s 余量（thsdk
# 同进程共用一把锁，概念与行业实际串行）；每次调用的耗时与行数写进状态文件留痕。
_THS_BOARD_TIMEOUT = 130.0
_THS_BOARD_CALL_TIMEOUT = 60.0
MAIN_FORCE_STATE_FILE = "ths_main_force_state.json"
MAIN_FORCE_STATE_ROOT = "data"
MAIN_FORCE_FAIL_THRESHOLD = 3
MAIN_FORCE_PROBE_DAYS = 7


def _call_with_timeout(fn, timeout, *args, **kwargs):
    """在守护线程里执行阻塞调用；超时抛 TimeoutError，不让调用方无限等待。"""
    q: "queue.Queue" = queue.Queue(maxsize=1)

    def _run():
        try:
            q.put((True, fn(*args, **kwargs)))
        except BaseException as exc:  # noqa: BLE001
            q.put((False, exc))

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    try:
        ok, val = q.get(timeout=timeout)
    except queue.Empty:
        raise TimeoutError(f"超过 {timeout:g}s") from None
    if ok:
        return val
    raise val
MAX_WORKERS = 8
MAX_STOCKS = 200

_MEMBER_RE = re.compile(r"^(.*?)\s*[（(](\d{6})[)）]")
_NOTE_RE = re.compile(r"[（(][^（()）]*[)）]\s*$")

_CACHE: Dict[str, Optional[Dict[str, Any]]] = {}


def parse_member(member: object) -> tuple[str, str, str]:
    """成员（字符串或 dict）→ (名称, 6 位代码, 备注)。"""
    if isinstance(member, dict):
        name = str(member.get("name") or "").strip()
        code = str(member.get("code") or "").strip()
        code = re.sub(r"\D", "", code)[:6]
        return name, code, ""
    raw = str(member or "").strip()
    hit = _MEMBER_RE.match(raw)
    if not hit:
        code = re.search(r"\d{6}", raw)
        return raw, code.group(0) if code else "", ""
    name = hit.group(1).strip()
    code = hit.group(2)
    tail = raw[hit.end():].strip()
    note = tail.strip("（）() ") if tail else ""
    return name, code, note


def _fetch_text(url: str) -> Optional[str]:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read().decode("gbk", "replace")
    except Exception:  # noqa: BLE001 - 取不到标「—」
        return None


def _fetch_text_utf8(url: str) -> Optional[str]:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - 取不到标「—」
        return None


def _parse_kline(text: Optional[str], today: str = "") -> Optional[Dict[str, Any]]:
    if not text:
        return None
    m = re.search(r'"data":"([^"]*)"', text)
    if not m:
        return None
    bars: List[tuple] = []
    for part in m.group(1).split(";"):
        f = part.split(",")
        if len(f) < 5 or len(f[0]) != 8 or not f[0].isdigit():
            continue
        try:
            bars.append((f[0], float(f[2]), float(f[3]), float(f[4])))
        except (TypeError, ValueError):
            continue
    if today:
        bars = [b for b in bars if b[0] < today]
    if len(bars) < 2:
        return None
    out: Dict[str, Any] = {}
    y_close = bars[-1][3]
    prev_close = bars[-2][3]
    if prev_close > 0:
        out["y_pct"] = round((y_close / prev_close - 1) * 100, 2)
    if len(bars) >= 61 and bars[-61][3] > 0:
        out["gain60"] = round((y_close / bars[-61][3] - 1) * 100, 2)
    window = bars[-60:]
    if len(window) >= 20:
        high60 = max(b[1] for b in window)
        if high60 > 0:
            if y_close >= high60:
                out["new_high60"] = True
                out["high60_dist"] = 0.0
            else:
                out["new_high60"] = False
                out["high60_dist"] = round((y_close / high60 - 1) * 100, 2)
    return out or None


def fetch_kline_bars(code: str) -> List[tuple]:
    """同花顺公开日 K（d.10jqka）→ [(yyyymmdd, 收盘)]，前复权；失败返回 []。"""
    if not code:
        return []
    text = _fetch_text(KLINE_URL.format(code=code))
    if not text:
        return []
    m = re.search(r'"data":"([^"]*)"', text)
    if not m:
        return []
    bars: List[tuple] = []
    for part in m.group(1).split(";"):
        f = part.split(",")
        if len(f) < 5 or len(f[0]) != 8 or not f[0].isdigit():
            continue
        try:
            bars.append((f[0], float(f[4])))
        except (TypeError, ValueError):
            continue
    return bars


def fetch_kline_metrics(code: str, today: str = "") -> Optional[Dict[str, Any]]:
    if not code:
        return None
    key = f"{code}:{today}"
    if key in _CACHE:
        return _CACHE[key]
    text = _fetch_text(KLINE_URL.format(code=code))
    out = _parse_kline(text, today)
    if out is None and len(today) == 8 and today.isdigit():
        # 2026-12-24：d.10jqka.com.cn 在 GitHub runner 上 57/70 只取不到日线。
        # 回退到与晚报同一份腾讯前复权日线（price_stage），口径仍是 60 个交易日收盘。
        try:
            from . import price_stage as _ps
            as_of = (datetime.strptime(today, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")
            st, _reason = _ps.stage_as_of(code, as_of)
            if st:
                out = {"y_pct": st.get("today_num"), "gain60": st.get("gain60_num")}
                if st.get("from_high_num") is not None:
                    fh = float(st["from_high_num"])
                    out["new_high60"] = fh >= 0
                    out["high60_dist"] = 0.0 if fh >= 0 else fh
        except Exception:  # noqa: BLE001 - 取不到仍标「—」
            out = None
    _CACHE[key] = out
    return out


def fetch_many(codes: Iterable[str], today: str = "") -> Dict[str, Dict[str, Any]]:
    import os
    # 单测环境不发外网请求，保证用例确定、不拖慢；真跑（Actions/本地出报）默认开启。
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("HORIZON_STOCK_METRICS_FORCE"):
        return {}
    uniq = [c for c in dict.fromkeys(c for c in codes if c)][:MAX_STOCKS]
    if not uniq:
        return {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        results = list(pool.map(lambda c: (c, fetch_kline_metrics(c, today)), uniq))
    return {c: r for c, r in results if r}


def _parse_quote_pct(text: Optional[str]) -> Optional[float]:
    """同花顺 realhead：字段 199112 为当日涨跌幅（%）。"""
    if not text:
        return None
    m = re.search(r'"199112"\s*:\s*"([^"]*)"', text)
    if not m:
        return None
    try:
        return round(float(m.group(1)), 2)
    except (TypeError, ValueError):
        return None


def fetch_quote_pct(code: str) -> Optional[float]:
    if not code:
        return None
    key = f"quote:{code}"
    if key in _CACHE:
        return _CACHE[key]
    text = _fetch_text_utf8(QUOTE_URL.format(code=code))
    out = _parse_quote_pct(text)
    if out is None:
        # 2026-12-24：09:45 同花顺 realhead 大面积失败，按东财→腾讯逐级补。
        try:
            from . import ths_quotes as _q
            for _fetch in (_q.fetch_leader_pct_eastmoney, _q.fetch_leader_pct_tencent):
                try:
                    part = _fetch([code]) or {}
                except Exception:  # noqa: BLE001
                    part = {}
                if code in part:
                    out = round(float(part[code]), 2)
                    break
        except Exception:  # noqa: BLE001
            pass
    _CACHE[key] = out
    return out


def fetch_quote_many(codes: Iterable[str], today: str = "") -> Dict[str, Dict[str, Any]]:
    """按代码取同花顺实时涨跌幅，只给早报关联个股用（每只一次 GET）。

    09:50 开盘窗口读取，口径同开盘块 09:45 快照；单测环境不发外网请求。
    """
    import os
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("HORIZON_STOCK_METRICS_FORCE"):
        return {}
    uniq = [c for c in dict.fromkeys(c for c in codes if c)][:MAX_STOCKS]
    if not uniq:
        return {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        results = list(pool.map(lambda c: (c, fetch_quote_pct(c)), uniq))
    return {c: {"pct": pct} for c, pct in results if pct is not None}


def save_opening_quotes(root: str, today: str, fetched: Dict[str, Dict[str, Any]]) -> None:
    """把新取的个股涨跌幅合并进 opening/<today>.json 的 stock_quotes。

    只补不覆盖已有值；失败只留 WARNING，不影响出报。
    """
    if not fetched:
        return
    path = Path(root) / "opening" / f"{today}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return
        quotes = doc.get("stock_quotes") if isinstance(doc.get("stock_quotes"), dict) else {}
        quotes.update(fetched)
        doc["stock_quotes"] = quotes
        doc["stock_quotes_at"] = datetime.now(CST).isoformat(timespec="seconds")
        doc["stock_quotes_source"] = "同花顺 realhead 实时快照（09:50 读取，口径同 09:45）"
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError) as exc:
        logger.warning("Opening stock_quotes write failed: %s", exc)


def ensure_opening_quotes(root: str, today: str, codes: Iterable[str]) -> Dict[str, Any]:
    """先读 opening 快照；缺的代码补抓同花顺实时涨跌幅并写回。"""
    quotes = load_opening_quotes(root, today)
    missing = [c for c in dict.fromkeys(codes) if c and c not in quotes]
    if not missing:
        return quotes
    fetched = fetch_quote_many(missing, today)
    if len(fetched) < len(missing):
        logger.warning("Opening stock_quotes partial: %s/%s", len(fetched), len(missing))
    if fetched:
        quotes = {**quotes, **fetched}
        save_opening_quotes(root, today, fetched)
    return quotes


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def load_opening_quotes(root: str, today: str) -> Dict[str, Any]:
    """09:50 开盘窗口落盘的个股快照 {6位代码: pct}；未落盘返回空表。"""
    doc = _load_json(Path(root) / "opening" / f"{today}.json")
    quotes = doc.get("stock_quotes")
    return quotes if isinstance(quotes, dict) else {}


def load_stock_flow(root: str, yday: str) -> Dict[str, Any]:
    """盘后落盘的同花顺个股资金流 {6位代码: {y_net, d5_net}}；未落盘返回空表。"""
    if len(yday) == 8:
        yday = f"{yday[:4]}-{yday[4:6]}-{yday[6:]}"
    doc = _load_json(Path(root) / "stock_flow" / f"{yday}.json")
    rows = doc.get("stocks") if isinstance(doc.get("stocks"), dict) else {}
    return rows


def load_stock_flow_doc(root: str, date: str) -> Optional[Dict[str, Any]]:
    """读 data/stock_flow/<date>.json（date 接受 YYYYMMDD 或 YYYY-MM-DD）；缺失/非 ths 返回 None。

    2027-01-01 用户要求：早报关联个股的前日/前5日主力净额改读前一交易日 stock_flow 落盘，
    与板块行同口径；source != ths 的文件不冒充同花顺主力净额。
    """
    d = str(date or "").strip()
    if len(d) == 8 and d.isdigit():
        d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    if len(d) != 10:
        return None
    try:
        doc = json.loads((Path(root) / "stock_flow" / f"{d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("source") != "ths":
        return None
    return doc


def stock_flow_metrics(doc: Optional[Dict[str, Any]], code: str) -> Dict[str, Any]:
    """从个股主力净额落盘里按 6 位代码取前日（main_force_net）与前5日（main_force_net_5d）；
    取不到返回 None，不补 0。"""
    out: Dict[str, Any] = {"main_force_net": None, "main_force_net_5d": None}
    if not isinstance(doc, dict) or not code:
        return out
    rows = doc.get("stocks") if isinstance(doc.get("stocks"), dict) else {}
    hit = rows.get(str(code))
    if not isinstance(hit, dict):
        return out
    if isinstance(hit.get("y_net"), (int, float)):
        out["main_force_net"] = float(hit["y_net"])
    if isinstance(hit.get("d5_net"), (int, float)):
        out["main_force_net_5d"] = float(hit["d5_net"])
    return out


# 已作废（2026-12-25）：东财口径不写入 stock_flow，仅保留历史实现备查
def fetch_stock_flow_eastmoney(timeout: float = 12.0) -> Dict[str, Dict[str, Any]]:
    """东财全市场个股当日/5 日主力净额（亿元）。f62=当日，f164=5 日。"""
    import urllib.parse
    out: Dict[str, Dict[str, Any]] = {}
    page = 1
    while page <= 80:
        q = urllib.parse.urlencode({
            "fid": "f62", "po": 1, "pz": 100, "pn": page, "np": 1,
            "fltt": 2, "invt": 2,
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f12,f62,f164",
        })
        req = urllib.request.Request(
            "https://push2.eastmoney.com/api/qt/clist/get?" + q,
            headers={"User-Agent": HEADERS["User-Agent"]},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - 东财对 Python TLS 指纹会断连，curl 可通
            import subprocess
            raw = subprocess.run(
                ["curl", "-s", "--max-time", str(int(timeout)), "-H", "User-Agent: Mozilla/5.0", req.full_url],
                capture_output=True, timeout=timeout + 5,
            ).stdout
            doc = json.loads(raw.decode("utf-8", "replace"))
        rows = ((doc.get("data") or {}).get("diff") or [])
        if not rows:
            break
        for r in rows:
            code = str(r.get("f12") or "").strip()
            if len(code) != 6:
                continue
            y = r.get("f62")
            d5 = r.get("f164")
            out[code] = {
                "y_net": round(float(y) / 100000000, 2) if isinstance(y, (int, float)) else None,
                "d5_net": round(float(d5) / 100000000, 2) if isinstance(d5, (int, float)) else None,
            }
        total = int((doc.get("data") or {}).get("total") or 0)
        if page * 100 >= total:
            break
        page += 1
    return out


# 已作废（2026-12-25）：东财口径不写入 stock_flow，仅保留历史实现备查
def save_stock_flow(root: str, date: str, rows: Dict[str, Dict[str, Any]]) -> None:
    """盘后落盘 data/stock_flow/<YYYY-MM-DD>.json，供次日早报关联个股读。"""
    if not rows:
        return
    if len(date) == 8:
        date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    path = Path(root) / "stock_flow" / f"{date}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "date": date,
        "source": "eastmoney",
        "stocks": rows,
        "saved_at": datetime.now(CST).isoformat(timespec="seconds"),
    }
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


def _main_force_day(date: Optional[str]) -> str:
    """YYYYMMDD / YYYY-MM-DD → YYYY-MM-DD；缺省取北京时间今天。"""
    raw = str(date or "").strip()
    if len(raw) == 8 and raw.isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        return raw
    return datetime.now(CST).strftime("%Y-%m-%d")


def _main_force_state_path(root: Optional[str] = None) -> Optional[Path]:
    """熔断状态文件路径；单测未显式传 root 时返回 None（不读写仓库 data/）。"""
    if root is None:
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return None
        root = MAIN_FORCE_STATE_ROOT
    return Path(root) / MAIN_FORCE_STATE_FILE


def _load_main_force_state(path: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _main_force_skip_reason(state: Dict[str, Any], today: str) -> Optional[str]:
    """熔断或当日已失败时返回跳过原因；None 表示应当尝试。"""
    probe = str(state.get("circuit_open_until") or "")
    if probe and today < probe:
        return f"熔断中（连续 {MAIN_FORCE_FAIL_THRESHOLD} 个交易日失败，下次复测 {probe}）"
    if state.get("last_attempt_date") == today and state.get("last_result") == "fail":
        return "今日已失败，不再重复等待"
    return None


def _record_main_force_result(
    path: Optional[Path], state: Dict[str, Any], today: str, ok: bool,
    detail: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """写熔断状态：成功清零；失败记当日，连续 3 个交易日失败则熔断，7 天后复测。

    2027-01-01：detail 记本次认证与概念/行业每类的耗时、行数（复测 CI 超时原因留痕）。
    """
    state = dict(state or {})
    if detail:
        state["last_detail"] = detail
    fail_dates = [d for d in (state.get("fail_dates") or []) if isinstance(d, str)]
    state["last_attempt_date"] = today
    state["last_result"] = "ok" if ok else "fail"
    if ok:
        state["last_ok_date"] = today
        state["fail_dates"] = []
        state["circuit_open_until"] = ""
    else:
        if today not in fail_dates:
            fail_dates.append(today)
        fail_dates = sorted(fail_dates)[-10:]
        state["fail_dates"] = fail_dates
        if len(fail_dates) >= MAIN_FORCE_FAIL_THRESHOLD:
            probe = datetime.strptime(today, "%Y-%m-%d") + timedelta(days=MAIN_FORCE_PROBE_DAYS)
            state["circuit_open_until"] = probe.strftime("%Y-%m-%d")
    state["updated_at"] = datetime.now(CST).isoformat(timespec="seconds")
    if path is None:
        return state
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        logger.warning("main_force 熔断状态写入失败: %s", exc)
    return state


LAST_BOARD_FORCE_DETAIL: Dict[str, Any] = {}


def _board_rows_for_kind(kind: str, fn) -> Optional[List[Any]]:
    """单类板块（概念/行业）取一次；超时/失败返回 None 并记 WARNING。"""
    for _limit in (500, 100):
        try:
            try:
                return fn(limit=_limit, timeout=_THS_BOARD_CALL_TIMEOUT)
            except TypeError:
                # 老签名/测试桩不接受 timeout 关键字：退回原调用
                return fn(limit=_limit)
        except TimeoutError as exc:
            logger.warning(
                "main_force %s 接口超时（limit=%d, %ss）: %s",
                kind, _limit, _THS_BOARD_CALL_TIMEOUT, exc,
            )
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("main_force %s 接口失败（limit=%d）: %s", kind, _limit, exc)
            continue
    return None


def _fetch_board_kinds(
    pairs, detail: Optional[Dict[str, Any]] = None
) -> Dict[str, Optional[List[Any]]]:
    """概念、行业并行取数；每类各等 _THS_BOARD_TIMEOUT，超时的类直接放弃。

    2027-01-01：detail 传入 dict 时写入每类 {rows, elapsed_s, ok}，供状态文件留痕与 CI 日志核对。
    """
    q: "queue.Queue" = queue.Queue()
    results: Dict[str, Optional[List[Any]]] = {kind: None for kind, _ in pairs}
    started = time.monotonic()
    for kind, fn in pairs:
        def _worker(k: str = kind, f=fn, t0: float = time.monotonic()) -> None:
            try:
                rows = _board_rows_for_kind(k, f)
            except Exception as exc:  # noqa: BLE001 - worker 异常不能让协调方等到超时
                logger.warning("main_force %s 接口失败（limit=%d）: %s", k, 500, exc)
                rows = None
            q.put((k, rows, time.monotonic() - t0))

        threading.Thread(target=_worker, daemon=True).start()
    pending = {kind for kind, _ in pairs}
    deadline = time.monotonic() + _THS_BOARD_TIMEOUT
    while pending:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            kind, rows, elapsed = q.get(timeout=remaining)
        except queue.Empty:
            break
        pending.discard(kind)
        results[kind] = rows
        if detail is not None:
            detail[kind] = {
                "rows": len(rows) if rows is not None else 0,
                "elapsed_s": round(elapsed, 2),
                "ok": rows is not None,
            }
    for kind in sorted(pending):
        if detail is not None:
            detail[kind] = {
                "rows": 0,
                "elapsed_s": round(time.monotonic() - started, 2),
                "ok": False,
            }
        logger.warning(
            "main_force %s 接口超时（limit=%d, %ss）: 超过 %.1fs 未返回",
            kind, 500, _THS_BOARD_TIMEOUT, _THS_BOARD_TIMEOUT,
        )
    return results


def fetch_board_main_force(
    date: Optional[str] = None, root: Optional[str] = None, *, with_code: bool = False
) -> Dict[str, Dict[str, Dict[str, float]]]:
    """同花顺板块主力净额与涨幅：概念/行业各一张 {板块名: {net, pct}}，净额单位亿元。

    失败、返回为空、返回结构不符都打 WARNING 并返回空表，让调用方降级时日志里能
    看到根因，不再静默表现为「整体降级」。

    2026-12-29 A5：概念、行业并行取（总等待上限 15s）；连续 3 个交易日失败熔断，
    熔断期内不再调用 sdk（直接返回空表、只记日志），7 天后复测；任一侧有数据即
    算当日成功并清零。
    """
    global LAST_BOARD_FORCE_DETAIL
    out: Dict[str, Dict[str, Dict[str, float]]] = {"concept": {}, "industry": {}}
    today = _main_force_day(date)
    state_path = _main_force_state_path(root)
    state = _load_main_force_state(state_path)
    detail: Dict[str, Any] = {}
    LAST_BOARD_FORCE_DETAIL = detail
    skip = _main_force_skip_reason(state, today)
    if skip:
        logger.warning(
            "main_force 跳过本次调用：%s；main_force_net 留空标源，页面不出资金净额列（不采用资金净额）",
            skip,
        )
        return out
    try:
        import thsdk
    except Exception as exc:  # noqa: BLE001
        logger.warning("main_force 导入 thsdk 失败: %s", exc)
        _record_main_force_result(state_path, state, today, False, {"import_error": str(exc)[:120]})
        return out
    t_auth = time.monotonic()
    try:
        _call_with_timeout(thsdk.auth, _THS_BOARD_TIMEOUT)
        detail["auth"] = {"ok": True, "elapsed_s": round(time.monotonic() - t_auth, 2)}
    except TimeoutError as exc:
        logger.warning("main_force thsdk 认证超时: %s", exc)
        _record_main_force_result(
            state_path, state, today, False,
            {"auth": {"ok": False, "elapsed_s": round(time.monotonic() - t_auth, 2), "error": str(exc)[:120]}},
        )
        return out
    except Exception as exc:  # noqa: BLE001
        logger.warning("main_force thsdk 认证失败: %s", exc)
        _record_main_force_result(
            state_path, state, today, False,
            {"auth": {"ok": False, "elapsed_s": round(time.monotonic() - t_auth, 2), "error": str(exc)[:120]}},
        )
        return out
    results = _fetch_board_kinds((
        ("concept", thsdk.concept_block_quotes),
        ("industry", thsdk.industry_block_quotes),
    ), detail)
    for kind in ("concept", "industry"):
        rows = results.get(kind)
        if rows is None:
            continue
        if not rows:
            logger.warning("main_force %s 返回为空", kind)
            continue
        try:
            rows = list(rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("main_force %s 返回结构不符（不是可迭代列表）: %s", kind, exc)
            continue
        n_bad = 0
        for r in rows:
            if isinstance(r, dict):
                d = r
            elif hasattr(r, "to_dict"):
                try:
                    d = r.to_dict()
                except Exception:  # noqa: BLE001
                    n_bad += 1
                    continue
            else:
                n_bad += 1
                continue
            if not isinstance(d, dict):
                n_bad += 1
                continue
            name = str(d.get("name") or "").strip()
            v = d.get("main_force_net_inflow")
            pct = d.get("change_percent")
            if name and isinstance(v, (int, float)):
                entry = {
                    "net": round(float(v) / 100000000, 2),
                    "pct": round(float(pct), 2) if isinstance(pct, (int, float)) else None,
                }
                if with_code:
                    entry["code"] = str(d.get("ths_code") or "").strip()
                out[kind][name] = entry
        if not out[kind]:
            logger.warning(
                "main_force %s 返回 %d 行但无可解析主力净额（结构不符或字段缺失，坏行 %d）",
                kind, len(rows), n_bad,
            )
        elif n_bad:
            logger.warning("main_force %s 有 %d/%d 行结构不符，已跳过", kind, n_bad, len(rows))
    ok = bool(out["concept"] or out["industry"])
    detail["concept_rows"] = len(out["concept"])
    detail["industry_rows"] = len(out["industry"])
    _record_main_force_result(state_path, state, today, ok, detail)
    if not ok:
        logger.warning("main_force 概念与行业均为空：main_force_net 留空标源，页面不出资金净额列（不采用资金净额）")
    return out


_STOCK_FLOW_BATCH = 3000
_STOCK_FLOW_TIMEOUT = 60.0
_STOCK_FLOW_RETRY_DELAY = 3.0


def fetch_stock_flow_ths(
    root: str = "data",
    batch: int = 200,
    status: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """同花顺个股当日主力净额（a_share_quotes 的 main_force_net_inflow），单位亿元。

    2026-12-29 深夜实测（thsdk 全市场快照）：单次 limit=6000 三轮 6.0–6.5s 返回 5589 只，
    覆盖 stock_codes 5583/5583；分页 offset 有效（3000+3000 合并同为 5589 只，6.3–6.6s）。
    12-29 晚报超时属瞬时抖动，不是 6000 只一次拉过重。改两批 3000×2：单批失败只重试该批，
    另一批仍可落盘（部分落盘，缺失个股次日标「—」不补 0）；两批都成功结果与单次 6000 一致。
    status 传入 dict 时写入本次分批结果（batches/ok_batches/failed），供调用方留痕告警。
    """
    import thsdk
    try:
        doc = json.loads((Path(root) / "stock_codes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        return {}
    codes = set()
    for v in rows.values():
        c = str((v or {}).get("code") or "").strip()
        if len(c) == 6:
            codes.add(c)
    if not codes:
        return {}
    thsdk.auth()
    batches = [(0, _STOCK_FLOW_BATCH), (_STOCK_FLOW_BATCH, _STOCK_FLOW_BATCH)]
    out: Dict[str, Dict[str, Any]] = {}
    failed: List[str] = []
    ok_batches = 0
    for idx, (offset, limit) in enumerate(batches, 1):
        data = None
        err = ""
        for attempt in (1, 2):
            try:
                data = thsdk.all_a_share_quotes(
                    offset=offset, limit=limit, timeout=_STOCK_FLOW_TIMEOUT
                ) or []
                break
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
                # 2026-12-29 晚报超时一次即整块未落盘；失败后 3s 再试一次，仍失败才记该批缺失。
                logger.warning(
                    "stock_flow ths quotes failed (batch %d try %d): %s", idx, attempt, exc
                )
                if attempt == 1:
                    time.sleep(_STOCK_FLOW_RETRY_DELAY)
        if data is None:
            failed.append(f"batch{idx}: {err}")
            continue
        ok_batches += 1
        for r in data:
            d = r.to_dict() if hasattr(r, "to_dict") else (r if isinstance(r, dict) else {})
            code = str(d.get("code") or "")[-6:]
            v = d.get("main_force_net_inflow")
            if len(code) == 6 and code in codes and isinstance(v, (int, float)):
                out[code] = {"y_net": round(float(v) / 100000000, 2)}
    if isinstance(status, dict):
        status.clear()
        status.update({"batches": len(batches), "ok_batches": ok_batches, "failed": failed})
    return out

def _flow_trading_window(date: str, root: str = "data") -> List[str]:
    """严格交易日窗口：返回含当日在内最近 5 个交易日（ISO 日期，从早到晚）；取不到返回 []。

    2026-12-30 用户要求：5 日净额只在「当日 + 前 4 个交易日」5 份同花顺落盘齐全时累加，
    缺任一日留空，不再用更早的文件往前顶替。交易日取自同花顺交易日历
    （ths_finance.trading_days）；先看本地缓存 <root>/ths_trading_days.json，缓存覆盖当日
    且够 5 天才直接用，否则调接口；接口失败且缓存也不可用时返回 []（调用方 d5_net 全留空）。
    """
    from . import ths_finance as _tf
    target = str(date or "").replace("-", "")
    if len(target) != 8 or not target.isdigit():
        return []
    anchor = datetime.strptime(target, "%Y%m%d")
    start = (anchor - timedelta(days=30)).strftime("%Y%m%d")
    cache_path = str(Path(root) / "ths_trading_days.json")
    cache = _tf._load_trading_cache(cache_path)
    known = sorted({str(x).replace("-", "") for x in cache.get("days") or []})

    def _pick(days: List[str]) -> List[str]:
        norm = sorted({str(d).replace("-", "") for d in days})
        win = [d for d in norm if start <= d <= target][-5:]
        if len(win) != 5 or win[-1] != target:
            return []
        return [f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in win]

    if known and min(known) <= target <= max(known):
        picked = _pick(known)
        if picked:
            return picked
    try:
        raw = _tf.trading_days(start, date)
        days = [str(x).replace("-", "") for x in raw or []]
        if days:
            _tf._save_trading_cache(cache_path, days)
            picked = _pick(days)
            if picked:
                return picked
    except Exception as exc:  # noqa: BLE001 - 日历取不到不阻断落盘，5 日净额留空
        logger.warning("stock_flow d5 window calendar failed: %s", exc)
    if known and min(known) <= target <= max(known):
        picked = _pick(known)
        if picked:
            return picked
    logger.warning("stock_flow d5 window unavailable (date=%s): 交易日历缺失，5 日净额留空", date)
    return []


def save_stock_flow_ths(root: str, date: str, rows: Dict[str, Dict[str, Any]]) -> None:
    """落盘同花顺当日净额，并按严格交易日窗口累加 5 日净额。

    2026-12-30 用户要求：窗口 = 当日 + 前 4 个交易日（同花顺交易日历），5 个交易日
    的同花顺落盘（source=ths）齐全才累加，缺任一日（文件缺失或非 ths 口径）留空 None，
    不再拿更早的文件往前顶替；交易日历不可用时同样留空。doc 的 d5_window 记窗口
    （[] 表示窗口不可用）。
    """
    if not rows:
        return
    if len(date) == 8:
        date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    base = Path(root) / "stock_flow"
    base.mkdir(parents=True, exist_ok=True)
    window = _flow_trading_window(date, root)
    hist: Optional[List[Dict[str, Any]]] = [] if window else None
    if hist is not None:
        for d in window[:-1]:
            p = base / f"{d}.json"
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                doc = None
            if not isinstance(doc, dict) or doc.get("source") != "ths":
                hist = None
                break
            hist.append(doc.get("stocks") or {})
    for code, row in rows.items():
        vals = [row.get("y_net")]
        if hist is not None:
            for h in hist:
                v = (h.get(code) or {}).get("y_net") if isinstance(h.get(code), dict) else None
                vals.append(v)
        if hist is not None and len(vals) == 5 and all(isinstance(v, (int, float)) for v in vals):
            row["d5_net"] = round(sum(vals), 2)
        else:
            row["d5_net"] = None
    doc = {
        "date": date, "source": "ths", "stocks": rows,
        "d5_window": window,
        "saved_at": datetime.now(CST).isoformat(timespec="seconds"),
    }
    (base / f"{date}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


_BOARD_FLOW_KINDS = ("concept", "industry")


def _norm_board_date(date: str) -> str:
    d = str(date or "").strip()
    if len(d) == 8 and d.isdigit():
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return d


def save_board_flow_ths(root: str, date: str, data: Dict[str, Dict[str, Any]]) -> None:
    """落盘同花顺当日概念/行业板块主力净额，并按严格交易日窗口累加前 5 日主力净额。

    2026-12-31 用户要求：复用个股主力净额（stock_flow）的落盘方式，每天晚报抓取行业和概念
    板块主力净额并落盘，供次日早报自算前日/前5日主力净额（早报不再实时抓同花顺）。
    data = {"concept": {name: {"net","pct","code"}}, "industry": {...}}；
    落盘每行 {y_net, pct, ths_code, d5_net}，单位亿元；d5_net 只在「当日+前4个交易日」
    5 份同花顺落盘齐全且该板块每日均有值时累加，缺任一日留空 None，不往前顶替、不补 0。
    """
    date = _norm_board_date(date)
    rows: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for kind in _BOARD_FLOW_KINDS:
        krows: Dict[str, Dict[str, Any]] = {}
        for name, hit in (data.get(kind) or {}).items():
            if not isinstance(hit, dict) or not isinstance(hit.get("net"), (int, float)):
                continue
            krows[str(name)] = {
                "y_net": round(float(hit["net"]), 2),
                "pct": round(float(hit["pct"]), 2) if isinstance(hit.get("pct"), (int, float)) else None,
                "ths_code": str(hit.get("code") or ""),
                "d5_net": None,
            }
        if krows:
            rows[kind] = krows
    if not rows:
        return
    base = Path(root) / "board_flow"
    base.mkdir(parents=True, exist_ok=True)
    window = _flow_trading_window(date, root)
    hist: Optional[List[Dict[str, Any]]] = [] if window else None
    if hist is not None:
        for d in window[:-1]:
            p = base / f"{d}.json"
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                doc = None
            if not isinstance(doc, dict) or doc.get("source") != "ths":
                hist = None
                break
            hist.append(doc)
    if hist is not None:
        for kind, krows in rows.items():
            for name, row in krows.items():
                vals = [row.get("y_net")]
                for h in hist:
                    hk = h.get(kind) if isinstance(h.get(kind), dict) else {}
                    hv = (hk.get(name) or {}).get("y_net") if isinstance(hk.get(name), dict) else None
                    vals.append(hv)
                if len(vals) == 5 and all(isinstance(v, (int, float)) for v in vals):
                    row["d5_net"] = round(sum(vals), 2)
    doc = {
        "date": date, "source": "ths",
        "concept": rows.get("concept") or {},
        "industry": rows.get("industry") or {},
        "d5_window": window,
        "saved_at": datetime.now(CST).isoformat(timespec="seconds"),
    }
    (base / f"{date}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


def load_board_flow_doc(root: str, date: str) -> Optional[Dict[str, Any]]:
    """读 data/board_flow/<date>.json（date 接受 YYYYMMDD 或 YYYY-MM-DD）；缺失/非 ths 返回 None。"""
    d = _norm_board_date(date)
    if len(d) != 10:
        return None
    try:
        doc = json.loads((Path(root) / "board_flow" / f"{d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("source") != "ths":
        return None
    return doc


def _fold_board_name(name: str) -> str:
    return "".join(unescape_markdown_label(name).split()).lower()


def board_flow_metrics(doc: Optional[Dict[str, Any]], name: str) -> Dict[str, Any]:
    """从板块主力净额落盘里按名称取前日（main_force_net）与前5日（main_force_net_5d）；
    概念优先、再行业；精确名优先、去空白小写后相等兜底；取不到返回 None，不补 0。"""
    out: Dict[str, Any] = {"main_force_net": None, "main_force_net_5d": None, "board": ""}
    if not isinstance(doc, dict) or not name:
        return out
    key = _fold_board_name(name)
    for kind in _BOARD_FLOW_KINDS:
        rows = doc.get(kind) or {}
        if not isinstance(rows, dict):
            continue
        hit_name = name if name in rows else ""
        if not hit_name:
            for k in rows:
                if _fold_board_name(k) == key:
                    hit_name = k
                    break
        if not hit_name:
            continue
        hit = rows.get(hit_name) or {}
        if isinstance(hit.get("y_net"), (int, float)):
            out["main_force_net"] = float(hit["y_net"])
        if isinstance(hit.get("d5_net"), (int, float)):
            out["main_force_net_5d"] = float(hit["d5_net"])
        out["board"] = str(hit_name)
        return out
    return out
