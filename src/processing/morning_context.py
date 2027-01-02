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
  ``shadow`` 严格只留痕：不注入 prompt、不改分、不改筛选；``off`` 不注入也不留痕）。
  ``on`` 时才把清单写进分析 prompt。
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
DEMOTE_MISS_DAYS = 3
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


def _sessions_before(date: str, n: int) -> List[str]:
    """``date`` 之前最近的 n 个交易日，倒序（第 0 个＝前一日）。"""
    out: List[str] = []
    try:
        d = datetime.strptime(date, "%Y-%m-%d").date() - timedelta(days=1)
    except ValueError:
        return out
    for _ in range(40):
        if len(out) >= n:
            break
        ds = d.isoformat()
        if market_calendar.is_session(ds):
            out.append(ds)
        d -= timedelta(days=1)
    return out


def _next_session(day: str) -> Optional[str]:
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date() + timedelta(days=1)
    except ValueError:
        return None
    for _ in range(20):
        ds = d.isoformat()
        if market_calendar.is_session(ds):
            return ds
        d += timedelta(days=1)
    return None


def _focus_themes_of(root: Path, day: str) -> List[str]:
    doc = _load(root / "data" / "focus_themes" / ("%s.json" % day))
    if not isinstance(doc, dict):
        return []
    out: List[str] = []
    for rows in (doc.get("buckets") or {}).values():
        for row in rows or []:
            if isinstance(row, dict) and row.get("theme"):
                out.append(str(row["theme"]).strip())
    return out


def _pct_on(root: Path, day: Optional[str], theme: str) -> Optional[float]:
    if not day:
        return None
    mh = _load(root / "data" / "market_history" / ("%s.json" % day))
    if not isinstance(mh, dict):
        return None
    for row in mh.get("strength_all") or []:
        if isinstance(row, dict) and str(row.get("name") or "") == theme:
            return _num(row.get("pct"))
    return None


def _line_today(root: Path, day: str, theme: str) -> Optional[float]:
    """``data/market_history/<day>.json`` 的 ``lines`` 里该题材当日涨停家数。"""
    mh = _load(root / "data" / "market_history" / ("%s.json" % day))
    if not isinstance(mh, dict):
        return None
    for row in mh.get("lines") or []:
        if isinstance(row, dict) and str(row.get("line") or "") == theme:
            return _num(row.get("today"))
    return None


def _missed_streak(root: Path, date: str, theme: str, days: int = DEMOTE_MISS_DAYS) -> int:
    """从最近一个交易日往前数：连续多少日「进了焦点题材但次日未兑现」。

    未兑现＝次日 ``strength_all`` 涨幅 ≤0 **或** 次日涨停家数回落（``lines.today``
    比前日少）；两个数据都取不到时才跳过该日不计。主题不在次日 ``strength_all``
    时仍用涨停家数判断，不再直接跳过。
    """
    missed = 0
    for d in _sessions_before(date, days + 2):
        nxt = _next_session(d)
        if not nxt or nxt >= date:
            continue  # 次日行情还没出（或就是今天），不计入未兑现
        if theme not in _focus_themes_of(root, d):
            break
        pct = _pct_on(root, nxt, theme)
        lu_prev = _line_today(root, d, theme)
        lu_next = _line_today(root, nxt, theme)
        signals = []
        if pct is not None:
            signals.append(pct <= 0)
        if lu_prev is not None and lu_next is not None:
            signals.append(lu_next < lu_prev)
        if not signals:
            continue  # 两套数据都缺，无法判断该日是否兑现
        if any(signals):
            missed += 1
            if missed >= days:
                break
        else:
            break
    return missed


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
    if isinstance(concepts, dict):
        concepts = list(concepts.values())
    concepts = concepts if isinstance(concepts, list) else []
    # 2027-01-02 审计修复：同花顺板块资金实际字段是 net（亿元），不是 main_force_net；
    # 兼容旧测试/旧档案里的 main_force_net，两者取到哪个用哪个。
    net_of: Dict[str, Optional[float]] = {}
    net_rows: List[Dict[str, Any]] = []
    for x in concepts:
        if not isinstance(x, dict):
            continue
        nm = str(x.get("name") or "")
        if not nm:
            continue
        raw_net = x.get("main_force_net")
        if raw_net is None:
            raw_net = x.get("net")
        val = _num(raw_net)
        net_of[nm] = val
        net_rows.append({"name": nm, "net_value": val})
    net_rank = _rank_map(net_rows, "net_value")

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
    # 2027-01-02 建议一：连续 3 日未兑现（次日涨幅回落）的热点降权，不再进确认清单
    for t in themes:
        if not t["is_confirmed"]:
            continue
        missed = _missed_streak(root, date, t["theme"])
        t["missed_streak"] = missed
        if missed >= DEMOTE_MISS_DAYS:
            t["is_confirmed"] = False
            t["demote_reason"] = "连续 %d 日未兑现（次日回落）" % missed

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
        "评分口径：score 填不含热点加分的基础分，按本板块评分口径正常打分。新闻若针对以上热点给出新增事实或催化"
        "（政策/预算、订单/中标、业绩、数据公布、公司公告、海外映射、价格/供需变化、攻击事件、技术路线），"
        "在 hot_theme_match 写热点题材名、hot_boost 写 0-2 的加分额、hot_reason 写依据，由程序加到基础分："
        "单条加分上限 +2、最终不超过 7 分（基础分已达 8 分以上不加分）；不要自行把热点加分计入 score。"
        "仅盘面复盘、板块拉升、涨停潮、收评、ETF 推介、券商评级/目标价复述仍按低分处理，不因热点加分（hot_boost 写 0）。"
    )
    return "\n".join(lines)


def focus_prompt(doc: Optional[Dict[str, Any]]) -> str:
    """分析 prompt 里的热点段落：仅 ``on`` 注入；``shadow``/``off`` 返回空串（严格只留痕不改筛选）。"""
    if mode() != "on":
        return ""
    return prompt_block(doc)


def filter_cited(items, doc: Optional[Dict[str, Any]]):
    """按晚报当晚已引新闻标题指纹剔除候选（返回 kept, dropped）。

    2027-01-02 审计修复：is_cited 接入分析前候选过滤；doc 无 cited_news 时原样返回。
    """
    items = list(items or [])
    titles = [str(t) for t in ((doc or {}).get("cited_news") or []) if str(t).strip()]
    if not titles:
        return items, []
    kept, dropped = [], []
    for item in items:
        title = str(getattr(item, "title", "") or "")
        if is_cited(title, titles):
            dropped.append(item)
        else:
            kept.append(item)
    return kept, dropped


def apply_hot_boost(analysis, *, allowed=None, cap: float = 2.0, ceiling: float = 7.0):
    """把模型给的 ``hot_boost`` 落到基础分：单条上限 +2、最终不超过 7 分。

    2027-01-02 审计修复：仅 ``mode()=="on"`` 时由分析器调用；独立已达 8 分以上不加分
    也不设 7 分上限；未命中热点或 hot_boost<=0 原样返回。
    2027-01-02 复核：``allowed`` 为当日 confirmed 热点集合，模型写错/幻觉的热点名不在其中时
    清空命中与申报加分（不占软上限名额）；``hot_boost_applied`` 记实际加分差（非申报值）。
    """
    score = getattr(analysis, "score", None)
    if score is None:
        return analysis
    theme = str(getattr(analysis, "hot_theme_match", "") or "").strip()
    try:
        boost = float(getattr(analysis, "hot_boost", 0) or 0)
    except (TypeError, ValueError):
        boost = 0.0
    if theme and allowed is not None and theme not in allowed:
        try:
            return analysis.model_copy(
                update={
                    "hot_theme_match": "",
                    "hot_boost": 0.0,
                    "hot_boost_applied": 0.0,
                    "hot_reason": "",
                }
            )
        except AttributeError:
            analysis.hot_theme_match = ""
            analysis.hot_boost = 0.0
            analysis.hot_boost_applied = 0.0
            analysis.hot_reason = ""
            return analysis
    if not theme or boost <= 0:
        return analysis
    if float(score) >= 8.0:
        return analysis
    amount = min(boost, cap)
    new_score = round(min(float(score) + amount, ceiling), 1)
    if new_score == float(score):
        return analysis
    applied = round(new_score - float(score), 1)
    reason = getattr(analysis, "reason", "") or ""
    note = "前日晚报确认热点「%s」驱动新闻，按上限 +%g 分" % (theme, applied)
    try:
        return analysis.model_copy(
            update={
                "score": new_score,
                "hot_boost_applied": applied,
                "reason": f"{reason}；{note}" if reason else note,
            }
        )
    except AttributeError:
        analysis.score = new_score
        analysis.hot_boost_applied = applied
        analysis.reason = f"{reason}；{note}" if reason else note
        return analysis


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
