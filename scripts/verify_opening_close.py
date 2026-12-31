# -*- coding: utf-8 -*-
"""早盘强度审计 P1：收盘对照（09:45 早盘强度 → 当日收盘实际）。

独立回验脚本，不改早报/晚报出报流程，只读落盘文件：

- ``data/opening/<YYYYMMDD>.json``            09:45 快照（sealed_open_rows / concepts）
- ``data/opening/<YYYYMMDD>_strength.json``   P0-3 评分明细（前 5 与分档）；
  文件不存在时用当日快照重算并标注 ``strength_source=recomputed``
- ``data/zt_pool/<YYYY-MM-DD>.json``          收盘涨停池（同花顺口径）
- ``data/focus_themes/<YYYY-MM-DD>.json``     晚报收盘后主线名单（buckets.主线）
- ``data/market_history/<YYYY-MM-DD>.json``   收盘全量概念涨幅/净额（strength_all）

输出 ``data/verify/opening/<YYYYMMDD>.json``；``--summary`` 扫全部已落盘日期输出滚动回验表
（``data/verify/opening/summary.json`` 并打印 Markdown）。

口径（2026-12-23 用户拍板：主口径①同花顺可复算，另留未开板子口径）：
- 封板股留存率（主口径）= 09:45 封板名单（sealed_open_rows）中收盘仍在同花顺收盘涨停池
  （data/zt_pool）的只数 ÷ 09:45 封板只数。
- 未开板（子口径）= 收盘仍在涨停池且 first_seal == last_seal（全天一封到底、盘中未炸板回封）
  的只数 ÷ 09:45 封板只数。
- 主线命中 = 早盘前 5 概念（或分档候选）与收盘主线名单（focus_themes.buckets.主线）同名，
  去「概念/板块/指数」后缀后相等或互相包含即算命中。
- 收盘涨幅均值 = 候选概念在 market_history.strength_all 的同名收盘涨幅均值；匹配不到的
  不计入均值，另记 matched/missing 数，不补 0。
- 分档留存率 = 该档候选概念下的 09:45 封板股（sealed_open_rows 的 concepts；旧快照无此
  字段时用当前成员表回填并标 members_fallback）收盘仍涨停的比例。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path("data")
OUT_DIR = ROOT / "verify" / "opening"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.processing.theme_key import unescape_markdown_label  # noqa: E402


def _key(day: str) -> str:
    return re.sub(r"\D", "", str(day or ""))


def _dash(day: str) -> str:
    k = _key(day)
    return f"{k[:4]}-{k[4:6]}-{k[6:8]}" if len(k) == 8 else str(day)


_FOLD_RE = re.compile(r"[\s\-_/·、，,。.：:（）()【】\[\]“”\"'！!？?]")
_SUFFIX = ("概念", "板块", "指数")


def _fold(name: Any) -> str:
    s = _FOLD_RE.sub("", unescape_markdown_label(name)).lower()
    for suf in _SUFFIX:
        if s.endswith(suf) and len(s) > len(suf):
            s = s[: -len(suf)]
    return s


def _name_match(a: Any, b: Any) -> bool:
    """去后缀后同名才算命中；不做包含匹配（「人形机器人」≠「机器人」）。"""
    fa, fb = _fold(a), _fold(b)
    if not fa or not fb:
        return False
    return fa == fb


def _load(path: Path) -> Optional[Dict[str, Any]]:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _member_map() -> Dict[str, List[str]]:
    """code(6 位) → 同花顺概念名列表；成员表缺失返回空表。"""
    raw = _load(ROOT / "ths_concept_members.json") or {}
    concepts = raw.get("concepts") if isinstance(raw.get("concepts"), dict) else {}
    out: Dict[str, List[str]] = {}
    for name, entry in concepts.items():
        if not isinstance(entry, dict):
            continue
        for m in entry.get("members") or []:
            if isinstance(m, dict):
                c = str(m.get("code") or "").split(".")[0].strip()
                if c:
                    out.setdefault(c, []).append(str(name))
    return out


def _strength_doc(day_key: str, opening: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """读 P0-3 明细；缺失时用快照重算（承接行不可得，全部按新晋候选）。"""
    doc = _load(ROOT / "opening" / f"{day_key}_strength.json")
    if doc and isinstance(doc.get("candidates"), list):
        return doc, "strength_file"
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from src.processing import next_day  # type: ignore

        detail = next_day.watch_strength_detail({"rows": []}, opening, limit=5)
        return detail, "recomputed"
    except Exception:  # noqa: BLE001
        return None, "missing"


def build(day: str, root: Path = ROOT) -> Optional[Dict[str, Any]]:
    global ROOT
    ROOT = root
    key, dash = _key(day), _dash(day)
    opening = _load(root / "opening" / f"{key}.json")
    if not opening:
        return None
    missing: List[str] = []

    # ---- 收盘涨停池 ----
    zt = _load(root / "zt_pool" / f"{dash}.json") or {}
    zt_rows = zt.get("rows") if isinstance(zt.get("rows"), list) else []
    if not zt_rows:
        missing.append("zt_pool")
    close_zt: Dict[str, Dict[str, Any]] = {}
    for r in zt_rows:
        if isinstance(r, dict):
            c = str(r.get("code") or "").split(".")[0].strip()
            if c:
                close_zt[c] = r

    # ---- 收盘主线名单 ----
    ft = _load(root / "focus_themes" / f"{dash}.json") or {}
    buckets = ft.get("buckets") if isinstance(ft.get("buckets"), dict) else {}
    mainline: List[str] = []
    for it in buckets.get("主线") or []:
        if isinstance(it, dict) and it.get("theme"):
            mainline.append(str(it["theme"]))
    if not mainline:
        missing.append("close_mainline")

    # ---- 收盘全量概念涨幅/净额 ----
    mh = _load(root / "market_history" / f"{dash}.json") or {}
    sa = mh.get("strength_all") if isinstance(mh.get("strength_all"), list) else []
    close_pct: Dict[str, float] = {}
    for it in sa:
        if isinstance(it, dict) and it.get("name") and isinstance(it.get("pct"), (int, float)):
            close_pct.setdefault(str(it["name"]), float(it["pct"]))
    if not sa:
        missing.append("close_concept_pct")
    lines = [
        str(l.get("line")) for l in (mh.get("lines") or [])
        if isinstance(l, dict) and l.get("line")
    ]

    # ---- 09:45 封板股与收盘状态 ----
    today = opening.get("today") if isinstance(opening.get("today"), dict) else {}
    sealed_rows = today.get("sealed_open_rows") if isinstance(today.get("sealed_open_rows"), list) else []
    members = None
    def _hhmmss(v: Any) -> str:
        """'09:25' / 92500 / 150000 → '092500' / '092500' / '150000'；空返回空串。"""
        x = re.sub(r"\D", "", str(v or ""))
        if not x:
            return ""
        return (x.zfill(4) + "00") if len(x) <= 4 else x.zfill(6)

    sealed_out: List[Dict[str, Any]] = []
    for r in sealed_rows:
        if not isinstance(r, dict):
            continue
        code = str(r.get("c") or "").split(".")[0].strip()
        hit = close_zt.get(code)
        concepts = r.get("concepts") if isinstance(r.get("concepts"), list) else None
        if concepts is None:
            if members is None:
                members = _member_map()
            concepts = members.get(code, [])
            if "sealed_concepts_fallback" not in missing:
                missing.append("sealed_concepts_fallback")
        sealed_out.append({
            "code": code,
            "name": str(r.get("n") or (hit or {}).get("name") or ""),
            "lbc": r.get("lbc"),
            "still_limit_up": bool(hit),
            "unbroken": bool(
                hit
                and _hhmmss(hit.get("first_seal"))
                and _hhmmss(hit.get("first_seal")) == _hhmmss(hit.get("last_seal"))
            ),
            "first_seal": (hit or {}).get("first_seal"),
            "last_seal": (hit or {}).get("last_seal"),
            "close_pct": float(hit["pct"]) if hit and isinstance(hit.get("pct"), (int, float)) else None,
            "concepts": [str(x) for x in concepts],
        })
    n_open = len(sealed_out)
    n_still = sum(1 for x in sealed_out if x["still_limit_up"])
    n_unbroken = sum(1 for x in sealed_out if x["unbroken"])
    sealed_block = {
        "open_count": n_open,
        "still_limit_up": n_still,
        "retention_rate": round(n_still / n_open, 3) if n_open else None,
        "unbroken_count": n_unbroken,
        "unbroken_rate": round(n_unbroken / n_open, 3) if n_open else None,
        "rows": sealed_out,
    }

    # ---- 早盘评分明细（前 5 + 分档） ----
    detail, strength_source = _strength_doc(key, opening)
    candidates: List[Dict[str, Any]] = []
    if detail:
        candidates = [c for c in (detail.get("candidates") or []) if isinstance(c, dict)]
    else:
        missing.append("strength_detail")

    def hit_mainline(name: Any) -> bool:
        return any(_name_match(name, m) for m in mainline)

    def avg_close_pct(name: Any) -> Optional[float]:
        for n, v in close_pct.items():
            if _name_match(name, n):
                return v
        return None

    top = [c for c in candidates if c.get("selected")][:5]
    top_items = []
    for c in top:
        cp = avg_close_pct(c.get("theme"))
        top_items.append({
            "rank": c.get("rank"),
            "theme": c.get("theme"),
            "board": c.get("board"),
            "tag": c.get("tag"),
            "score": c.get("score"),
            "grade": c.get("grade"),
            "hit_mainline": hit_mainline(c.get("theme")),
            "close_pct": cp,
        })
    top_hits = sum(1 for x in top_items if x["hit_mainline"])

    # ---- 分档统计 ----
    grades: Dict[str, Dict[str, Any]] = {}
    for g in ("强", "中", "弱"):
        rows_g = [c for c in candidates if c.get("grade") == g]
        names_g = [str(c.get("theme") or "") for c in rows_g]
        pcts = [p for p in (avg_close_pct(n) for n in names_g) if p is not None]
        # 该档概念下的 09:45 封板股
        s_rows = [x for x in sealed_out if any(_name_match(cn, n) for cn in x["concepts"] for n in names_g)]
        s_still = sum(1 for x in s_rows if x["still_limit_up"])
        s_unbroken = sum(1 for x in s_rows if x["unbroken"])
        hits = sum(1 for c in rows_g if hit_mainline(c.get("theme")))
        grades[g] = {
            "concepts": len(rows_g),
            "hit_mainline": hits,
            "hit_rate": round(hits / len(rows_g), 3) if rows_g else None,
            "avg_close_pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
            "close_pct_matched": len(pcts),
            "close_pct_missing": len(rows_g) - len(pcts),
            "sealed_open": len(s_rows),
            "sealed_still_limit_up": s_still,
            "sealed_retention_rate": round(s_still / len(s_rows), 3) if s_rows else None,
            "sealed_unbroken": s_unbroken,
            "sealed_unbroken_rate": round(s_unbroken / len(s_rows), 3) if s_rows else None,
        }

    return {
        "date": dash,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources": {
            "opening": f"data/opening/{key}.json",
            "strength": f"data/opening/{key}_strength.json" if strength_source == "strength_file" else strength_source,
            "zt_pool": f"data/zt_pool/{dash}.json",
            "close_mainline": f"data/focus_themes/{dash}.json",
            "close_concept_pct": f"data/market_history/{dash}.json#strength_all",
        },
        "sealed": sealed_block,
        "top5": {
            "items": top_items,
            "count": len(top_items),
            "hit_count": top_hits,
            "hit_rate": round(top_hits / len(top_items), 3) if top_items else None,
        },
        "close_mainline": mainline,
        "close_mainline_lines": lines[:10],
        "grades": grades,
        "candidate_count": len(candidates),
        "strength_source": strength_source,
        "missing": missing,
    }


def dump(day: str, doc: Dict[str, Any], out_dir: Path = OUT_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{_key(day)}.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def summary(out_dir: Path = OUT_DIR) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for p in sorted(out_dir.glob("[0-9]*.json")):
        doc = _load(p)
        if not doc:
            continue
        s = doc.get("sealed") or {}
        t = doc.get("top5") or {}
        g = doc.get("grades") or {}
        rows.append({
            "date": doc.get("date"),
            "sealed_open": s.get("open_count"),
            "still_limit_up": s.get("still_limit_up"),
            "retention_rate": s.get("retention_rate"),
            "unbroken_count": s.get("unbroken_count"),
            "unbroken_rate": s.get("unbroken_rate"),
            "top5_count": t.get("count"),
            "top5_hit": t.get("hit_count"),
            "top5_hit_rate": t.get("hit_rate"),
            "grades": {
                k: {
                    "concepts": (g.get(k) or {}).get("concepts"),
                    "hit_rate": (g.get(k) or {}).get("hit_rate"),
                    "avg_close_pct": (g.get(k) or {}).get("avg_close_pct"),
                    "sealed_retention_rate": (g.get(k) or {}).get("sealed_retention_rate"),
                    "sealed_unbroken_rate": (g.get(k) or {}).get("sealed_unbroken_rate"),
                }
                for k in ("强", "中", "弱")
            },
            "missing": doc.get("missing") or [],
        })
    return rows


def _print_summary(rows: List[Dict[str, Any]]) -> None:
    print("| 日期 | 09:45 封板 | 收盘仍涨停 | 留存率 | 未开板 | 前5命中主线 | 强档命中/留存 | 中档命中/留存 | 弱档命中/留存 |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        g = r["grades"]

        def cell(k: str) -> str:
            x = g.get(k) or {}
            hr = x.get("hit_rate")
            rr = x.get("sealed_retention_rate")
            return f"{('—' if hr is None else f'{hr:.0%}')}/{('—' if rr is None else f'{rr:.0%}')}"

        rate = r.get("retention_rate")
        urate = r.get("unbroken_rate")
        print(
            f"| {r['date']} | {r['sealed_open']} | {r['still_limit_up']} | "
            f"{('—' if rate is None else f'{rate:.1%}')} | "
            f"{r.get('unbroken_count')}（{('—' if urate is None else f'{urate:.1%}')}） | "
            f"{r['top5_hit']}/{r['top5_count']} | "
            f"{cell('强')} | {cell('中')} | {cell('弱')} |"
        )


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="早盘强度收盘对照（P1）")
    ap.add_argument("date", nargs="?", help="YYYY-MM-DD 或 YYYYMMDD")
    ap.add_argument("--summary", action="store_true", help="汇总已落盘日期，输出滚动回验表")
    ap.add_argument("--root", default="data")
    args = ap.parse_args(argv)
    root = Path(args.root)
    out_dir = root / "verify" / "opening"
    if args.summary:
        rows = summary(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        _print_summary(rows)
        return 0
    if not args.date:
        ap.error("date is required unless --summary")
    doc = build(args.date, root=root)
    if not doc:
        print(f"opening snapshot not found for {args.date}")
        return 1
    path = dump(args.date, doc, out_dir)
    s = doc["sealed"]
    t = doc["top5"]
    print(
        f"{doc['date']}: sealed {s['open_count']} -> still {s['still_limit_up']} ({s['retention_rate']}); "
        f"unbroken {s['unbroken_count']} ({s['unbroken_rate']})"
    )
    print(f"top5 hit close mainline {t['hit_count']}/{t['count']} ({t['hit_rate']}); mainline={doc['close_mainline']}")
    for g, x in doc["grades"].items():
        print(f"  {g}: concepts={x['concepts']} hit={x['hit_mainline']} avg_close_pct={x['avg_close_pct']} sealed_retention={x['sealed_retention_rate']}")
    print(f"missing={doc['missing']}; strength_source={doc['strength_source']}; wrote {path}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "buffer"):
        import io

        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    raise SystemExit(main())
