# -*- coding: utf-8 -*-
"""前日晚报热点上下文（2027-01-02 优化建议方案 建议一，P0）。

把前一交易日「市场确认」的热点落盘到 ``data/morning_context/<date>.json``，
供分析阶段作为上下文（不是必选指令）：

- 输入：``data/focus_themes/<前日>.json``（晚报三档题材与引用新闻）、
  ``data/market_history/<前日>.json``（``lines`` 连续天数/涨停家数、
  ``strength_all`` 涨幅、``board_flow`` 主力净额）；可选 ``data/theme_next_day``。
- 只取市场确认热点：满足「主线连续 ≥2 日」或「涨停 ≥5 家」或「涨幅前 10」或
  「主力净额前 10」之一，记 ``is_confirmed=True``；不取晚报主观推荐。
- 开关 ``FOCUS_CONTEXT=off|shadow|on``（默认 ``on``，用户 2027-01-02 要求直接落地；
  ``shadow`` 只记录不改分，``off`` 不注入）。``on`` 时才把清单写进分析 prompt。
- 晚报当晚已引用的新闻（``cited_news``）按标题指纹剔除（相似度 ≥0.8），
  避免拿晚报证明晚报。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import market_calendar

CST = timezone(timedelta(hours=8))
SWITCH_ENV = "FOCUS_CONTEXT"
MODES = ("off", "shadow", "on")
TOP_N = 10
STREAK_MIN = 2
LIMIT_UP_MIN = 5
CITED_SIMILARITY = 0.8
REPO_ROOT = Path(__file__).resolve().parents[2]


def mode(env: Optional[str] = None) -> str:
    """``off`` / ``shadow`` / ``on``；认不出的值按 ``on``（默认直接落地）。"""
    raw = env if env is not None else os.environ.get(SWITCH_ENV, "on")
    raw = str(raw or "on").strip().lower()
    return raw if raw in MODES else "on"


def prev_session(date: str) -> Optional[str]:
    """``date`` 之前最近的一个 A 股交易日（``YYYY-MM-DD``），找不到返回 None。"""
    try:
        d = datetime.strptime(date, "%Y-%m-%d").date() - timedelta(days=1)
    except ValueError:
        return None
    for _ in range(20):
        ds = d.isoformat()
        if market_calendar.is_session(ds):
            return ds
        d -= timedelta(days=1)
    return None


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _rank_map(rows: List[Dict[str, Any]], key: str, name_key: str = "name") -> Dict[str, int]:
    usable = [(str(r.get(name_key) or ""), _num(r.get(key))) for r in rows if isinstance(r, dict)]
    usable = [(n, v) for n, v in usable if n and v is not None]
    usable.sort(key=lambda pair: -pair[1])
    return {name: i + 1 for i, (name, _) in enumerate(usable)}


def build(date: str, root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """生成并落盘 ``data/morning_context/<date>.json``；前日档案缺失返回 None。"""
    root = Path(root) if root is not None else REPO_ROOT
    prev = prev_session(date)
    if not prev:
        return None
    ft = _load(root / "data" / "focus_themes" / ("%s.json" % prev))
    if not isinstance(ft, dict):
        return None
    mh = _load(root / "data" / "market_history" / ("%s.json" % prev)) or {}
    if not isinstance(mh, dict):
        mh = {}
    lines = {
        str(x.get("line") or ""): x
        for x in (mh.get("lines") or [])
        if isinstance(x, dict) and x.get("line")
    }
    strength = [x for x in (mh.get("strength_all") or []) if isinstance(x, dict)]
    pct_of = {str(x.get("name") or ""): _num(x.get("pct")) for x in strength}
    pct_rank = _rank_map(strength, "pct")
    bf = mh.get("board_flow_ths") or mh.get("board_flow") or {}
    concepts = bf.get("concept") if isinstance(bf, dict) else None
    concepts = concepts if isinstance(concepts, list) else []
    net_of = {str(x.get("name") or ""): _num(x.get("main_force_net")) for x in concepts if isinstance(x, dict)}
    net_rank = _rank_map(concepts, "main_force_net")

    themes: List[Dict[str, Any]] = []
    seen = set()
    for bucket, rows in (ft.get("buckets") or {}).items():
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            theme = str(row.get("theme") or "").strip()
            if not theme or theme in seen:
                continue
            seen.add(theme)
            ln = lines.get(theme) or {}
            streak = ln.get("streak")
            limit_up = ln.get("today")
            pct = pct_of.get(theme)
            net = net_of.get(theme)
            pr = pct_rank.get(theme)
            nr = net_rank.get(theme)
            reasons: List[str] = []
            if isinstance(streak, (int, float)) and streak >= STREAK_MIN:
                reasons.append("主线连续 %d 日" % int(streak))
            if isinstance(limit_up, (int, float)) and limit_up >= LIMIT_UP_MIN:
                reasons.append("涨停 %d 家" % int(limit_up))
            if pr is not None and pr <= TOP_N:
                reasons.append("涨幅第 %d" % pr)
            if nr is not None and nr <= TOP_N:
                reasons.append("主力净额第 %d" % nr)
            themes.append(
                {
                    "theme": theme,
                    "line": theme if ln else "",
                    "streak": streak,
                    "limit_up": limit_up,
                    "pct": pct,
                    "net": net,
                    "focus_bucket": str(bucket),
                    "source_date": prev,
                    "is_confirmed": bool(reasons),
                    "confirm_reasons": reasons,
                }
            )
    doc = {
        "schema": 1,
        "date": date,
        "source_date": prev,
        "generated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "source": "data/focus_themes/%s.json + data/market_history/%s.json（lines/strength_all/board_flow）" % (prev, prev),
        "switch": mode(),
        "confirmed": [t["theme"] for t in themes if t["is_confirmed"]],
        "cited_news": [str(x.get("title") or "") for x in (ft.get("cited_news") or []) if isinstance(x, dict) and x.get("title")],
        "themes": themes,
    }
    out_dir = root / "data" / "morning_context"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ("%s.json" % date)).write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return doc


def load(date: str, root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    root = Path(root) if root is not None else REPO_ROOT
    doc = _load(root / "data" / "morning_context" / ("%s.json" % date))
    return doc if isinstance(doc, dict) else None


def ensure(date: str, root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """有档案读档案，没有就按前日落盘现算一份；都没有返回 None。"""
    doc = load(date, root)
    if doc is not None:
        return doc
    return build(date, root)


def prompt_block(doc: Optional[Dict[str, Any]]) -> str:
    """分析 prompt 里的「前日晚报市场确认热点清单」段落；没有确认热点返回空串。"""
    if not isinstance(doc, dict):
        return ""
    rows = [t for t in (doc.get("themes") or []) if isinstance(t, dict) and t.get("is_confirmed")]
    if not rows:
        return ""
    lines = [
        "",
        "前一交易日（%s）晚报与盘面确认的热点（只作上下文，不是必选指令）：" % doc.get("source_date", ""),
    ]
    for t in rows:
        bits = []
        if t.get("streak") is not None:
            bits.append("连续 %s 日" % t.get("streak"))
        if t.get("limit_up") is not None:
            bits.append("涨停 %s 家" % t.get("limit_up"))
        if t.get("pct") is not None:
            bits.append("涨幅 %s%%" % t.get("pct"))
        if t.get("net") is not None:
            bits.append("主力净额 %s" % t.get("net"))
        lines.append("- %s（%s；%s）" % (t.get("theme"), t.get("focus_bucket") or "", "，".join(bits) or "市场确认"))
    lines.append(
        "评分口径：新闻若针对以上热点给出新增事实或催化（政策/预算、订单/中标、业绩、数据公布、公司公告、"
        "海外映射、价格/供需变化、攻击事件、技术路线），可评 5-7 分并在 hot_reason 写明依据；"
        "仅盘面复盘、板块拉升、涨停潮、收评、ETF 推介、券商评级/目标价复述仍按低分处理，不因热点加分。"
    )
    return "\n".join(lines)


def is_cited(title: str, cited_titles: List[str], threshold: float = CITED_SIMILARITY) -> bool:
    """标题是否与晚报当晚已引用的新闻重复（标题指纹相似度 ≥ threshold）。"""
    title = str(title or "").strip()
    if not title:
        return False
    try:
        from .theme_verify_brief import title_similarity
    except Exception:  # noqa: BLE001
        return False
    for cand in cited_titles or []:
        cand = str(cand or "").strip()
        if not cand:
            continue
        try:
            if title_similarity(title, cand) >= threshold:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False
