"""昨日推荐复盘：把 T+1 命中率变成可迭代指标。

审计说这是整份报告唯一无法自证的部分——推荐清单好不好，从来没有回头看过。
本脚本只做一件事：拿某天的 focus_themes 快照，对次日行情算一遍结果。

用法：
    python scripts/review_focus.py                    # 自动找最近一个有次日的推荐日
    python scripts/review_focus.py --date 2026-12-07  # 指定推荐日

口径：
    - 命中：次日涨停（按 limit_up_pct 容差 0.3pct）
    - 收益：次日收盘涨跌幅（前复权，price_stage 同一口径）
    - 最大回撑：本批推荐里的最差单只收益
    - 次日数据未到时直接报「未到」，不算 0
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.processing import price_stage  # noqa: E402

FOCUS_DIR = ROOT / "data" / "focus_themes"
HIST_DIR = ROOT / "data" / "market_history"
ZT_DIR = ROOT / "data" / "zt_pool"


def _dates() -> list:
    return sorted(p.stem for p in FOCUS_DIR.glob("*.json"))


def _name_code_map(extra_names=None) -> dict:
    """从涨停池与历史文件里凑 name → code。凑不到的票跳过，不猜。"""
    out = {}
    # 全量股票名→代码：data/stock_concepts.json.gz.b64*（zlib 压缩的 b64，
    # 分四片存储，必须按顺序拼完再解）。
    try:
        import base64
        import glob
        import zlib

        parts = sorted(glob.glob(str(ROOT / "data" / "stock_concepts.json.gz.b64*")))
        blob = b"".join(open(x, "rb").read().strip() for x in parts)
        blob += b"=" * ((4 - len(blob) % 4) % 4)
        stocks = (json.loads(zlib.decompress(base64.b64decode(blob)).decode("utf-8"))
                  or {}).get("stocks") or {}
        for code, v in stocks.items():
            n = str((v or {}).get("name") or "").replace(" ", "")
            if n and len(str(code)) == 6:
                out.setdefault(n, str(code))
    except Exception:
        pass
    # 概念缓存是 code → {name, themes}，反过来再补一层。
    try:
        cache = json.loads((ROOT / "data" / "concept_cache.json").read_text(encoding="utf-8"))
        for code, v in (cache or {}).items():
            n = str((v or {}).get("name") or "").replace(" ", "")
            if n and len(str(code)) == 6:
                out.setdefault(n, str(code))
    except Exception:
        pass
    for p in list(ZT_DIR.glob("*.json")) + list(HIST_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        rows = (d.get("rows") if isinstance(d, dict) else None) or []
        for r in rows:
            n = str(r.get("name") or "").replace(" ", "")
            c = str(r.get("code") or "").strip()
            if n and len(c) == 6:
                out.setdefault(n, c)
    # 本地两份名单加起来 1834 条，覆盖不到全市场。2026-12-07 的 15 只推荐里
    # 迈赫股份、平高电气不在其中，会被当成「取不到次日行情」算进 miss，
    # 而实际是名单缺口（两只行情都正常）。只对仍未命中的名字查一次东财
    # 搜索，一次复盘最多十几条；完全同名且是 A 股才收，相似名字宁可不收。
    _miss = [n for n in (extra_names or []) if n not in out]
    if _miss:
        try:
            sys.path.insert(0, str(ROOT / "scripts"))
            from build_theme_pool import resolve_codes  # noqa: E402
            for n, v in (resolve_codes(_miss) or {}).items():
                c = str((v or {}).get("code") or "").strip()
                if n and len(c) == 6:
                    out[n] = c
        except Exception as exc:  # noqa: BLE001 - 兜底失败不影响主流程
            print(f"resolve_codes failed: {exc}", file=sys.stderr)
    return out


def _next_trade_day(date: str) -> str:
    """次日的交易日：有 market_history 文件才算到账。"""
    cand = sorted(p.stem for p in HIST_DIR.glob("*.json") if p.stem > date)
    return cand[0] if cand else ""


def _baseline(day: str) -> dict:
    """当日全市场基线：涨跌比与涨停率。

    单看推荐池的 +2.02% 不知道好坏：94.4% 的股票都在涨的日子，
    推荐池只有 53.3% 上涨是跑输。把两个基线一起印出来，每天才能直接看超额。
    缺数据时返回空表，不编数。
    """
    fp = HIST_DIR / (day + ".json")
    if not fp.exists():
        return {}
    try:
        doc = json.loads(fp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    today = (doc.get("breadth") or {}).get("today") or {}
    kpi = doc.get("kpi") or {}
    adv, dec, limit_up = kpi.get("adv"), kpi.get("dec"), kpi.get("limit_up")
    total = (adv + dec) if isinstance(adv, int) and isinstance(dec, int) else None
    rate = (limit_up / total * 100.0) if (limit_up and total) else None
    return {
        "up_ratio": today.get("up_ratio_pct"),
        "limit_up_rate": rate,
        "limit_up": limit_up,
        "total": total,
    }

def review(date: str, next_day: str = "") -> int:
    fp = FOCUS_DIR / (date + ".json")
    if not fp.exists():
        print(f"没有 {date} 的推荐快照：{fp}", file=sys.stderr)
        return 2
    snap = json.loads(fp.read_text(encoding="utf-8"))
    buckets = snap.get("buckets") or {}

    nxt = next_day or _next_trade_day(date)
    if not nxt:
        print(f"{date} 的次日行情未到，无法复盘（不算 0）。")
        print("次日晚报跑完后再执行本脚本。")
        return 0

    # 先把快照里出现的名字收齐，再建映射：名单缺口只能靠反查补，
    # 而反查需要知道要查哪些名字。
    _want = []
    for _b, _items in buckets.items():
        for _it in _items or []:
            for _n in _it.get("stocks") or []:
                _want.append(str(_n).replace(" ", ""))
    codes = _name_code_map(_want)
    rows = []
    for bucket, items in buckets.items():
        for it in items or []:
            theme = str(it.get("theme") or "")
            for name in it.get("stocks") or []:
                n = str(name).replace(" ", "")
                code = codes.get(n)
                if not code:
                    rows.append({"bucket": bucket, "theme": theme, "name": n,
                                 "code": "", "pct": None, "limit_up": None})
                    continue
                hit, _reason = price_stage.stage(code)
                if not hit:
                    rows.append({"bucket": bucket, "theme": theme, "name": n,
                                 "code": code, "pct": None, "limit_up": None})
                    continue
                rows.append({
                    "bucket": bucket, "theme": theme, "name": n, "code": code,
                    "pct": hit.get("today_num"), "limit_up": hit.get("limit_up"),
                })

    ok = [r for r in rows if r["pct"] is not None]
    miss = [r for r in rows if r["pct"] is None]
    ups = [r for r in ok if (r["pct"] or 0) > 0]
    zt = [r for r in ok if r["limit_up"]]

    print(f"推荐日 {date} → 次日 {nxt}")
    print(f"推荐 {len(rows)} 只，取到次日行情 {len(ok)} 只，未取到 {len(miss)} 只")
    if ok:
        avg = sum(r["pct"] for r in ok) / len(ok)
        worst = min(ok, key=lambda r: r["pct"])
        best = max(ok, key=lambda r: r["pct"])
        print(f"涨停 {len(zt)}/{len(ok)} = {len(zt) / len(ok) * 100:.1f}%")
        print(f"上涨 {len(ups)}/{len(ok)} = {len(ups) / len(ok) * 100:.1f}%")
        print(f"平均收益 {avg:+.2f}%  最好 {best['name']} {best['pct']:+.2f}%"
              f"  最大回撑 {worst['name']} {worst['pct']:+.2f}%")
        # 两个基线：没它们，上面三个数字无法定优劣。
        base = _baseline(nxt)
        if base.get("up_ratio") is not None:
            mine = len(ups) / len(ok) * 100.0
            print(f"全市场涨跌比 {base['up_ratio']:.1f}%  推荐池 {mine:.1f}%  "
                  f"超额 {mine - base['up_ratio']:+.1f}pct")
        if base.get("limit_up_rate") is not None:
            mine_zt = len(zt) / len(ok) * 100.0
            print(f"全市场涨停率 {base['limit_up_rate']:.2f}%"
                  f"（{base['limit_up']}/{base['total']}）  推荐池 {mine_zt:.1f}%  "
                  f"超额 {mine_zt - base['limit_up_rate']:+.2f}pct")
    print()
    print("%-6s %-18s %-10s %s" % ("档位", "题材", "个股", "次日"))
    print("-" * 52)
    for r in rows:
        pct = f"{r['pct']:+.2f}%" if r["pct"] is not None else "—"
        flag = " 涨停" if r["limit_up"] else ""
        print("%-6s %-18s %-10s %s%s" % (r["bucket"], r["theme"][:18], r["name"], pct, flag))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="")
    # 自测用：强制指定次日，不传则自动找。
    ap.add_argument("--next", default="")
    args = ap.parse_args(argv)
    date = args.date
    if not date:
        ds = _dates()
        if not ds:
            print("没有推荐快照", file=sys.stderr)
            return 2
        date = ds[-1]
    return review(date, args.next)


if __name__ == "__main__":
    raise SystemExit(main())
