#!/usr/bin/env python3
"""早报命中率回填：拿次日盘面去核昨天的判断。

``data/morning_history`` 记的是「昨天哪条新闻点了哪些题材、题材点了哪些个股」。
这个脚本在次日收盘后读 ``data/market_history`` 的板块涨跌与个股收盘，把「涨没涨」
写回同一份文件的 ``eval`` 字段——这是「市场视角准不准」唯一能算出数字的地方。

判据只有一条，方向由题材自己给：
  * 正向题材当日板块涨 > 0 记命中；
  * 负向题材当日板块跌 < 0 记命中；
  * 个股跟着所属题材的方向走。

行情走新浪：东财 push2 对部分机房 IP 直接断连（2026-12-02 实测 clist 与 ulist 都
返回 Remote end closed），新浪 hq 批量接口稳定。个股要有代码才查得到，成员名里的
``中际旭创(300308)`` 直接取括号里的代码；没有代码的用 ``data/stock_codes.json``
这份名称索引补——索引七天重建一次，日常回填只查用到的那几十只。

不猜：板块名对不上、个股查不到行情的，记 ``null`` 并从命中率分母里剔除，数量单独
写进 ``unmatched``——命中率不能被静默稀释。同一题材被多条新闻点到只算一次，否则
当天最热的题材会独占命中率。

用法：
    python3 scripts/morning_eval.py                  # 回填最近一份未回填的
    python3 scripts/morning_eval.py --date 2026-12-03
    python3 scripts/morning_eval.py --all --dry-run  # 补历史，只看不算
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.processing import market_calendar  # noqa: E402

SINA_HQ = "https://hq.sinajs.cn/list={codes}"
SINA_LIST = (
    "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
    "Market_Center.getHQNodeData?page={page}&num=100&sort=symbol&asc=1&node=hs_a"
    "&symbol=&_s_r_a=page"
)
INDEX_SECID = "sh000001"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)
REFERER = "https://finance.sina.com.cn/"
INDEX_FILE = "data/stock_codes.json"
INDEX_TTL_DAYS = 7
CHUNK = 60

_MEMBER_RE = re.compile(r"^(.*?)[（(](\d{6})[)）]\s*$")
_HQ_RE = re.compile(r'var hq_str_(\w+)="(.*)";')


def _split_member(raw: str) -> Tuple[str, str]:
    """``中际旭创(300308)`` → ``('中际旭创', '300308')``；无代码则代码为空串。"""
    text = str(raw or "").strip()
    match = _MEMBER_RE.match(text)
    if match:
        return match.group(1).strip(), match.group(2)
    return text, ""


def secid_of(code: str) -> str:
    """6 位代码 → 新浪 secid；认不出的返回空串，不猜市场。"""
    c = str(code or "").strip()
    if not re.fullmatch(r"\d{6}", c):
        return ""
    if c[0] == "6":
        return "sh" + c
    if c[0] in "03":
        return "sz" + c
    if c[0] in "48" or c.startswith("92"):
        return "bj" + c
    return ""


def _get(url: str, timeout: float = 25.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": REFERER})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("gbk", "replace")


def fetch_quotes(secids: List[str], chunk: int = CHUNK) -> Dict[str, float]:
    """批量取当日涨跌幅（%）。停牌或解析不出昨收的跳过，返回 secid → pct。"""
    out: Dict[str, float] = {}
    uniq = [s for s in dict.fromkeys(secids) if s]
    for start in range(0, len(uniq), chunk):
        part = uniq[start : start + chunk]
        try:
            raw = _get(SINA_HQ.format(codes=",".join(part)))
        except Exception as exc:  # noqa: BLE001 - 少一批不是整次回填失败
            print(f"eval: 行情批次 {start // chunk + 1} 失败（{exc}）", file=sys.stderr)
            continue
        for line in raw.splitlines():
            match = _HQ_RE.search(line.strip())
            if not match:
                continue
            fields = match.group(2).split(",")
            if len(fields) < 4:
                continue
            try:
                prev = float(fields[2])
                last = float(fields[3])
            except ValueError:
                continue
            # 停牌时现价为 0，算不出涨跌幅，记成缺失而不是 0%。
            if prev <= 0 or last <= 0:
                continue
            out[match.group(1)] = round((last - prev) / prev * 100, 2)
    return out


def rebuild_index(path: Path, today: str) -> Dict[str, Dict[str, str]]:
    """翻新浪的沪深 A 股列表，建「名称 → 代码」索引。每页固定 100 条。"""
    rows: Dict[str, Dict[str, str]] = {}
    for page in range(1, 61):
        try:
            doc = json.loads(_get(SINA_LIST.format(page=page)))
        except Exception as exc:  # noqa: BLE001 - 断页就用已拿到的
            print(f"eval: 名称索引第 {page} 页失败（{exc}）", file=sys.stderr)
            break
        if not doc:
            break
        for row in doc:
            name = str(row.get("name") or "").strip()
            code = str(row.get("code") or "").strip()
            symbol = str(row.get("symbol") or "")
            market = symbol[:2] if symbol[:2] in ("sh", "sz", "bj") else ""
            if name and code and market:
                rows.setdefault(name, {"code": code, "market": market})
        if len(doc) < 100:
            break
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"updated": today, "rows": rows}, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"eval: 名称索引重建 {len(rows)} 只 -> {path}")
    except OSError as exc:
        print(f"eval: 名称索引写不进去（{exc}）", file=sys.stderr)
    return rows


def load_index(path: Path, today: str, ttl_days: int = INDEX_TTL_DAYS) -> Dict[str, Dict[str, str]]:
    """索引七天有效：新股上市、改名都很慢，没必要每天翻 54 页。"""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        rows = doc.get("rows") or {}
        updated = str(doc.get("updated") or "")
        if rows and updated:
            age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(updated)).days
            if 0 <= age < ttl_days:
                return rows
    except (OSError, ValueError):
        pass
    return rebuild_index(path, today)


def board_pcts(date: str, history_dir: Path) -> Dict[str, float]:
    """当日的概念板块涨跌幅，取自晚报落盘的 strength_all。"""
    try:
        rec = json.loads((history_dir / f"{date}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: Dict[str, float] = {}
    for row in rec.get("strength_all") or []:
        name = str(row.get("name") or "").strip()
        pct = row.get("pct")
        if name and isinstance(pct, (int, float)):
            out[name] = float(pct)
    return out


def _hit(direction: str, pct: float) -> bool:
    """负向题材跌了才算对；正向与未标方向的按涨了算对。"""
    return pct < 0 if str(direction) == "negative" else pct > 0


def _rate(hits: int, total: int) -> Optional[float]:
    return round(hits / total, 3) if total else None


def evaluate(
    morning: Dict[str, Any],
    board: Dict[str, float],
    stock_pcts: Dict[str, float],
    index_pct: Optional[float],
    as_of: str,
    code_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """``stock_pcts`` 以成员原名（不带括号代码）为键；``code_map`` 补上成员名里没带的代码。"""
    code_map = code_map or {}
    theme_seen: Dict[str, Dict[str, Any]] = {}
    for item in morning.get("items") or []:
        for theme in item.get("themes") or []:
            name = str(theme.get("name") or "").strip()
            if not name:
                continue
            slot = theme_seen.get(name)
            if slot is None:
                slot = {
                    "name": name,
                    "direction": str(theme.get("direction") or ""),
                    "pct": board.get(name),
                    "items": 0,
                }
                theme_seen[name] = slot
            slot["items"] += 1

    theme_rows: List[Dict[str, Any]] = []
    for slot in theme_seen.values():
        pct = slot["pct"]
        theme_rows.append(
            {**slot, "hit": None if pct is None else _hit(slot["direction"], pct)}
        )
    theme_rows.sort(key=lambda r: (r["hit"] is None, -r["items"]))

    stock_seen: Dict[str, Dict[str, Any]] = {}
    for item in morning.get("items") or []:
        for theme in item.get("themes") or []:
            direction = str(theme.get("direction") or "")
            for raw in theme.get("members") or []:
                name, code = _split_member(raw)
                if not name or name in stock_seen:
                    continue
                stock_seen[name] = {
                    "name": name,
                    "code": code or code_map.get(name, ""),
                    "theme": str(theme.get("name") or ""),
                    "direction": direction,
                    "pct": stock_pcts.get(name),
                }

    stock_rows: List[Dict[str, Any]] = []
    for slot in stock_seen.values():
        pct = slot["pct"]
        row = {**slot, "hit": None if pct is None else _hit(slot["direction"], pct)}
        row["beat_index"] = (
            None if pct is None or index_pct is None else pct > index_pct
        )
        stock_rows.append(row)
    stock_rows.sort(key=lambda r: (r["hit"] is None, r["name"]))

    t_matched = [r for r in theme_rows if r["hit"] is not None]
    s_matched = [r for r in stock_rows if r["hit"] is not None]
    beat = [r for r in s_matched if r.get("beat_index")]
    return {
        "as_of": as_of,
        "themes": {
            "total": len(theme_rows),
            "matched": len(t_matched),
            "unmatched": len(theme_rows) - len(t_matched),
            "hits": sum(1 for r in t_matched if r["hit"]),
            "hit_rate": _rate(sum(1 for r in t_matched if r["hit"]), len(t_matched)),
            "rows": theme_rows,
        },
        "stocks": {
            "total": len(stock_rows),
            "matched": len(s_matched),
            "unmatched": len(stock_rows) - len(s_matched),
            "hits": sum(1 for r in s_matched if r["hit"]),
            "hit_rate": _rate(sum(1 for r in s_matched if r["hit"]), len(s_matched)),
            "beat_index": _rate(len(beat), len(s_matched)),
            "index_pct": index_pct,
            "rows": stock_rows,
        },
    }


def _is_session(day: str) -> bool:
    """``day`` 是不是 A 股交易日：周末不算，日历表里记着的工作日休市也不算。

    只用来挑「该回填哪份早报」，不用于当天的开市判定。休市日早报（如 2027-01-01
    元旦按计划出版的那份）当天没有自己的盘面可核，不进回填队列：它若占掉「一次
    只回填最新一份」的名额，上一交易日那份会被挤到再下一个交易日、基准日错位。
    临时休市不在表里，漏判时仍按交易日回填，与改前一致。
    """
    try:
        if dt.date.fromisoformat(day).weekday() >= 5:
            return False
    except (TypeError, ValueError):
        return True
    return not market_calendar.known(day, "CN")


def _pending(files: List[Path], as_of: str) -> List[Path]:
    """date < as_of 且还没有 eval 的档案，新的在前；休市日早报不回填。"""
    out = []
    for path in files:
        if path.stem >= as_of:
            continue
        if not _is_session(path.stem):
            print(f"eval: {path.stem} 休市日早报，不回填", file=sys.stderr)
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("eval"):
            continue
        out.append(path)
    out.sort(key=lambda p: p.stem, reverse=True)
    return out


def _collect_codes(morning: Dict[str, Any], index: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    """成员原名 → secid。括号里的代码优先，其次查名称索引，都没有就不查。"""
    mapping: Dict[str, str] = {}
    for item in morning.get("items") or []:
        for theme in item.get("themes") or []:
            for raw in theme.get("members") or []:
                name, code = _split_member(raw)
                if not name or name in mapping:
                    continue
                if not code:
                    hit = index.get(name) or {}
                    code = str(hit.get("code") or "")
                secid = secid_of(code)
                if secid:
                    mapping[name] = secid
    return mapping


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="", help="回填基准日（收盘那天），默认今天")
    ap.add_argument("--root", default="")
    ap.add_argument("--all", action="store_true", help="回填所有未回填的历史档案")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    morning_dir = root / "data" / "morning_history"
    history_dir = root / "data" / "market_history"
    as_of = args.date or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d")

    files = sorted(morning_dir.glob("*.json")) if morning_dir.is_dir() else []
    if not files:
        print("eval: data/morning_history 下没有档案，跳过")
        return 0
    targets = _pending(files, as_of)
    if not targets:
        print(f"eval: {as_of} 之前没有待回填的档案")
        return 0
    if not args.all:
        targets = targets[:1]

    board = board_pcts(as_of, history_dir)
    if not board:
        print(f"eval: 读不到 {as_of} 的板块强度（market_history 缺档），本次只回填个股", file=sys.stderr)

    index = load_index(root / INDEX_FILE, as_of)
    codes: Dict[str, str] = {}
    for path in targets:
        try:
            morning = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        codes.update(_collect_codes(morning, index))
    quotes = fetch_quotes(list(codes.values()) + [INDEX_SECID])
    index_pct = quotes.get(INDEX_SECID)
    print(
        f"eval: {as_of} 板块 {len(board)} 个，个股需查 {len(codes)} 只"
        f"（查到 {len(quotes) - (1 if index_pct is not None else 0)}），"
        f"上证 {index_pct}%，待回填 {len(targets)} 份"
    )

    for path in targets:
        try:
            morning = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"eval: {path.name} 读不出来（{exc}），跳过", file=sys.stderr)
            continue
        mapping = _collect_codes(morning, index)
        stock_pcts = {
            name: quotes[secid] for name, secid in mapping.items() if secid in quotes
        }
        result = evaluate(
            morning, board, stock_pcts, index_pct, as_of,
            code_map={name: secid[2:] for name, secid in mapping.items()},
        )
        t, s = result["themes"], result["stocks"]
        print(
            f"eval: {path.stem} 题材 {t['hits']}/{t['matched']} 命中"
            f"（未匹配 {t['unmatched']}），个股 {s['hits']}/{s['matched']} 命中"
            f"（未匹配 {s['unmatched']}，跑赢上证 {s['beat_index']}）"
        )
        if args.dry_run:
            continue
        morning["eval"] = result
        tmp = path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(morning, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            print(f"eval: {path.name} 写不进去（{exc}）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
