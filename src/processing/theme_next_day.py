# -*- coding: utf-8 -*-
"""题材次日盘面校验：昨天那份名单，今天在涨停池里兑现了几家。

三个模块回答三个不同问题，不可互相替代：

- ``theme_streak``：这条线连着几天在走强（当日涨停 ∩ 固定成员，看趋势）；
- ``theme_verify``：今天有没有新消息（读新闻标题，出三态）；
- 本模块：按昨天那份题材名单，今天的涨停池里兑现了多少家。

**成员表固定在前一日取定。** 题材池每周刷新、成员会变；若两天各用各自的池，
「家数从 3 变 5」可能只是池子变宽了，不是盘面变强。所以前一日与次日都用
同一天解析出的成员集合去交集，差值才是真变化。

**三列宽窄对照（来自映射复核，口径不可相加）：**

- ``board_members``：板块成员数（同花顺概念成分数；回退题材池时为池成员数）
- ``lianban_members``：lianban 家数（``pool.json`` 该题材的成员数）
- ``ratio``：板块成员数 / lianban 家数，**只在两侧不同源时给**；同源恒等于 1，
  没有信息量，留空而不是印一个 1.0 让人以为对过账

**判定三档，判据只写在这里：**

- ``amplified``：次日池内涨停 ≥ 2 家，且比前一日多。单票涨停不算题材走强，
  与 ``theme_streak.DEFAULT_MIN_LIMIT_UP`` 是同一条线。
- ``flat``：有成员，但没放大（含次日 0 家、与前一日持平）。
- ``absent``：解析不到成员——名字对不上、题材已下线、映射缺失。**不参与判定**，
  由调用方汇总 WARNING。取不到就当 0 会把「没取到」说成「没涨停」，那是假事实。

名字解析只做三层精确匹配，不做包含匹配：``农业`` 与 ``农业种植``、``医药`` 与
``医药商业`` 是不同物，硬套会造出不存在的兑现。取不到就如实标 absent。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

from .theme_key import AGGREGATE_THEME_NAMES, normalize_theme_name
from .ths_members import _norm_code

logger = logging.getLogger(__name__)

POOL_PATH = Path("data/theme_pool/pool.json")
THEME_MAP_PATH = Path("data/ths_theme_map.json")
MEMBERS_PATH = Path("data/ths_concept_members.json")
ZT_POOL_DIR = Path("data/zt_pool")
OUT_DIR = Path("data") / "theme_next_day"

# 与 width_note.cover 的 tier 同名，便于两处对照
TIER_MAIN = "main"
TIER_REFERENCE = "reference"
TIER_INSUFFICIENT = "insufficient"
TIER_SUSPENDED = "suspended"
TIER_UNREVIEWED = "-"

VERDICT_AMPLIFIED = "amplified"
VERDICT_FLAT = "flat"
VERDICT_ABSENT = "absent"

VERDICT_LABELS = {
    VERDICT_AMPLIFIED: "次日放大",
    VERDICT_FLAT: "次日未放大",
    VERDICT_ABSENT: "不参与（成员取不到）",
}

SOURCE_THS = "ths"
SOURCE_POOL = "pool"
SOURCE_NONE = "unresolved"

# 单票涨停不算题材走强，与 theme_streak.DEFAULT_MIN_LIMIT_UP 同一条线
MIN_LIMIT_UP = 2


def _codes(block: Any) -> Set[str]:
    """成员块 -> 6 位代码集合。dict 带 code 或裸代码字符串两种写法都认。"""
    if not isinstance(block, dict):
        return set()
    out: Set[str] = set()
    for member in block.get("members") or []:
        code = member.get("code") if isinstance(member, dict) else member
        code = _norm_code(code)
        if code:
            out.add(code)
    return out


def load_pool(path: Optional[Path] = None) -> Dict[str, Any]:
    """读 ``data/theme_pool/pool.json`` 的 ``themes``；缺失返回空表。"""
    p = Path(path) if path else POOL_PATH
    if not p.exists():
        logger.warning("theme pool 缺失：%s", p)
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("theme pool 读取失败：%s", exc)
        return {}
    return dict(doc.get("themes") or {})


def load_tiers(path: Optional[Path] = None) -> Dict[str, str]:
    """读映射表的 ``width_note.cover.<题材>.tier``；没复核过的题材不在表里。"""
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("theme map 读取失败：%s", exc)
        return {}
    cover = ((doc.get("width_note") or {}).get("cover") or {})
    out: Dict[str, str] = {}
    for theme, row in cover.items():
        tier = (row or {}).get("tier")
        if tier:
            out[str(theme)] = str(tier)
    return out


def resolve_members(
    theme: str,
    *,
    concepts: Optional[Dict[str, Any]] = None,
    theme_map: Optional[Dict[str, str]] = None,
    alias: Optional[Dict[str, str]] = None,
    pool: Optional[Dict[str, Any]] = None,
    composite: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """题材名 -> 成员代码集合。三层精确匹配，逐层降级并留下 ``source``。

    ``concepts`` 是 ``ths_concept_members.json`` 的 ``concepts`` 段（概念名 -> 成员块），
    不是整份文档——传整份文档会在这里静默取不到任何概念。

    1. ``ths``：``theme_map`` 解析到同花顺概念，且概念在成员表里（最准，有独立成分）。
       原名查不到映射时，用 ``alias`` 归一后的名字再查一次——「算力」这类历史叫法
       归一到「算力概念」后就有映射了，不必为它再写一条 map 条目（同一概念两个 key
       迟早对不上）；
    2. ``pool``：``alias`` 归一到题材池当期叫法，或去括号／后缀后与池内名字精确相等；
    3. ``unresolved``：都不命中，返回空集合，**不猜**。

    回退与取不到的题材逐条记在 ``note`` 与返回结构里，由 ``check_themes``
    汇总成一条 WARNING 打日志——每天十几条逐条 warning 会淹掉真异常，
    而完全不记又等于静默降级。
    """
    name = str(theme or "").strip()
    out: Dict[str, Any] = {
        "theme": name,
        "source": SOURCE_NONE,
        "concept": None,
        "pool_key": None,
        "codes": set(),
        "board_members": 0,
        "lianban_members": None,
        "ratio": None,
        "note": "",
    }
    if not name:
        out["note"] = "题材名为空"
        return out

    members = concepts or {}
    tmap = theme_map or {}
    amap = alias or {}
    ptable = pool or {}

    key = amap.get(name, name)
    # 合成口径：同花顺没有同名单板块的题材，用多个概念并集近似。
    # 放在单概念 map 之前：显式 composite 是用户拍板的口径，优先于别名回落。
    comp = (composite or {}).get(name) or (composite or {}).get(key) or {}
    comp_names = [str(c).strip() for c in (comp.get("concepts") or []) if str(c).strip()]
    if comp_names:
        parts = [_codes(members.get(c)) for c in comp_names]
        if all(parts):
            codes = set().union(*parts)
            out.update(source=SOURCE_THS, concept="+".join(comp_names), codes=codes,
                       board_members=len(codes))
            if key in ptable:
                lb = len(_codes(ptable.get(key)))
                out["pool_key"] = key
                out["lianban_members"] = lb
                if lb:
                    out["ratio"] = round(len(codes) / lb, 2)
            out["note"] = comp.get("note") or ("合成口径（并集）：" + " + ".join(comp_names))
            return out
    # 原名优先：map 里已有该叫法的映射时，不拿归一名去覆盖它
    concept = tmap.get(name) or tmap.get(key)
    if concept and concept in members:
        codes = _codes(members.get(concept))
        if codes:
            out.update(source=SOURCE_THS, concept=concept, codes=codes,
                       board_members=len(codes))
            if key in ptable:
                lb = len(_codes(ptable.get(key)))
                out["pool_key"] = key
                out["lianban_members"] = lb
                if lb:
                    out["ratio"] = round(len(codes) / lb, 2)
            return out
        out["note"] = f"概念「{concept}」在成员表里但没有代码"

    # 题材名本身就是成员表里的概念（人形机器人、DeepSeek应用、华为昇腾）：
    # 回验的题材名可能直接来自新闻侧或成员表，不经过 map。缺这一层会取空，
    # 表现就是「题材明明在动，次日回验却取不到成员」。
    # 放在 map 之后：已有映射的名字仍以映射为准，不改变既有结果。
    if name != concept and name in members:
        codes = _codes(members.get(name))
        if codes:
            out.update(source=SOURCE_THS, concept=name, codes=codes,
                       board_members=len(codes))
            if key in ptable:
                lb = len(_codes(ptable.get(key)))
                out["pool_key"] = key
                out["lianban_members"] = lb
                if lb:
                    out["ratio"] = round(len(codes) / lb, 2)
            out["note"] = f"题材名即成员表概念「{name}」，未经过映射"
            return out

    if key in ptable:
        codes = _codes(ptable.get(key))
        if codes:
            out.update(source=SOURCE_POOL, pool_key=key, codes=codes,
                       board_members=len(codes), lianban_members=len(codes))
            out["note"] = "映射缺失，回退题材池成员；板块成员数与 lianban 家数同源"
            return out

    norm = normalize_theme_name(name)
    if norm:
        for cand in ptable:
            if normalize_theme_name(cand) != norm:
                continue
            codes = _codes(ptable.get(cand))
            if not codes:
                continue
            out.update(source=SOURCE_POOL, pool_key=cand, codes=codes,
                       board_members=len(codes), lianban_members=len(codes))
            out["note"] = f"归一化名「{norm}」命中题材池「{cand}」"
            return out

    out["note"] = "映射与题材池都取不到成员"
    return out


def check_one(
    resolved: Dict[str, Any],
    *,
    next_codes: Optional[Iterable[str]] = None,
    prev_codes: Optional[Iterable[str]] = None,
    market_total: Optional[int] = None,
    tier: str = TIER_UNREVIEWED,
) -> Dict[str, Any]:
    """单题材次日兑现：池内涨停家数、与前一日之差、占当日涨停的比例。

    ``prev_codes`` 传同一批成员要对照的那一天的涨停代码集合；不传则差值为空，
    不补 0——「没有前一日数据」与「前一日零家涨停」是两件事。
    """
    codes: Set[str] = set(resolved.get("codes") or ())
    next_set = {_norm_code(c) for c in (next_codes or ()) if _norm_code(c)}
    hit_next = sorted(codes & next_set)
    m_next = len(hit_next)

    m_prev: Optional[int] = None
    if prev_codes is not None:
        prev_set = {_norm_code(c) for c in prev_codes if _norm_code(c)}
        m_prev = len(codes & prev_set)

    if not codes or tier == TIER_SUSPENDED:
        verdict = VERDICT_ABSENT
    elif m_next >= MIN_LIMIT_UP and (m_prev is None or m_next > m_prev):
        verdict = VERDICT_AMPLIFIED
    else:
        verdict = VERDICT_FLAT

    total = int(market_total) if isinstance(market_total, int) else None
    n_board = int(resolved.get("board_members") or 0)
    row: Dict[str, Any] = {
        "theme": resolved.get("theme"),
        "tier": tier,
        "source": resolved.get("source"),
        "concept": resolved.get("concept"),
        "pool_key": resolved.get("pool_key"),
        # 三列宽窄对照
        "board_members": n_board,
        "lianban_members": resolved.get("lianban_members"),
        "ratio": resolved.get("ratio"),
        # 兑现
        "next_limit_up": m_next,
        "prev_limit_up": m_prev,
        "delta": (m_next - m_prev) if m_prev is not None else None,
        "next_codes": hit_next,
        "market_total": total,
        # 两个分母不同，不可互换：概念内涨停率用成员数，占比用全市场涨停
        "in_concept_rate": round(m_next / n_board, 4) if n_board else None,
        "market_share": round(m_next / total, 4) if total else None,
        "verdict": verdict,
        "verdict_label": VERDICT_LABELS[verdict],
        # 样本不足与未复核的题材照样出数，但不进主读数排名
        "in_main_reading": bool(
            verdict != VERDICT_ABSENT
            and tier in (TIER_MAIN, TIER_REFERENCE, TIER_UNREVIEWED)
        ),
        "note": resolved.get("note") or "",
    }
    return row


def check_themes(
    themes: Sequence[str],
    next_date: str,
    *,
    prev_date: Optional[str] = None,
    zt_dir: Optional[Path] = None,
    pool_path: Optional[Path] = None,
    map_path: Optional[Path] = None,
    members_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """按题材名单做一次次日校验，返回可直接落盘的结构。

    ``themes`` 是前一日给出的题材名（晚报三桶、或被拦条目的 ``themes``）；
    ``next_date`` 是兑现日，``prev_date`` 是对照日（通常是名单那天）。
    """
    from . import ths_members as _ths

    members_doc = _ths.load_members(Path(members_path) if members_path else MEMBERS_PATH)
    concept_members = (members_doc or {}).get("concepts") or {}
    theme_map = _ths.load_theme_map(Path(map_path) if map_path else THEME_MAP_PATH)
    alias = _ths.load_alias(Path(map_path) if map_path else THEME_MAP_PATH)
    composite = _ths.load_composite(Path(map_path) if map_path else THEME_MAP_PATH)
    tiers = load_tiers(Path(map_path) if map_path else THEME_MAP_PATH)
    pool = load_pool(Path(pool_path) if pool_path else POOL_PATH)
    pools = _ths.load_limit_up_pools(Path(zt_dir) if zt_dir else ZT_POOL_DIR)

    next_codes = pools.get(next_date)
    prev_codes = pools.get(prev_date) if prev_date else None
    market_total = len(next_codes) if next_codes else None

    rows: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for theme in themes or ():
        name = str(theme or "").strip()
        if not name:
            continue
        # 聚合项不是题材：它没有成员、也不该被算成「取不到成员」的缺口
        if name in AGGREGATE_THEME_NAMES:
            continue
        resolved = resolve_members(
            name,
            concepts=concept_members,
            theme_map=theme_map,
            alias=alias,
            pool=pool,
            composite=composite,
        )
        row = check_one(
            resolved,
            next_codes=next_codes,
            prev_codes=prev_codes,
            market_total=market_total,
            tier=tiers.get(name, TIER_UNREVIEWED),
        )
        rows.append(row)
        if row["verdict"] == VERDICT_ABSENT:
            warnings.append(f"{name}：{row['note'] or '成员取不到'}")
        elif row["source"] == SOURCE_POOL:
            warnings.append(f"{name}：映射缺失，已回退题材池")

    rows.sort(key=lambda r: (-(r.get("next_limit_up") or 0), r.get("theme") or ""))
    if warnings:
        logger.warning(
            "题材成员解析：%d 个需留意（回退题材池或取不到）：%s",
            len(warnings), "；".join(warnings[:6]) + ("…" if len(warnings) > 6 else ""),
        )
    result: Dict[str, Any] = {
        "next_date": next_date,
        "prev_date": prev_date or "",
        "market_total": market_total,
        "prev_market_total": len(prev_codes) if prev_codes else None,
        "themes": len(rows),
        "distribution": summarize_rows(rows),
        "warnings": warnings,
        "rows": rows,
    }
    return result


def summarize_rows(rows: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    """三档分布 + 来源分布，供日志与页面一句话概括。"""
    dist: Dict[str, int] = {VERDICT_AMPLIFIED: 0, VERDICT_FLAT: 0, VERDICT_ABSENT: 0}
    for row in rows or ():
        verdict = row.get("verdict")
        if verdict in dist:
            dist[verdict] += 1
    return dist


def dump(day: str, result: Dict[str, Any], root: Optional[Path] = None) -> Optional[Path]:
    """落盘 ``data/theme_next_day/<兑现日>.json``；失败只 warning，不弄挂上游。"""
    try:
        base = Path(root) if root else OUT_DIR
        base.mkdir(parents=True, exist_ok=True)
        payload = dict(result)
        payload["date"] = day
        path = base / f"{day}.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        return path
    except Exception as exc:  # noqa: BLE001 - 落盘失败不该弄挂晚报/校验流程
        logger.warning("theme_next_day dump failed: %s", exc)
        return None


def gated_themes(analysis_path: Path) -> List[str]:
    """从早报打分流水里取「被闸门拦掉且挂了题材」的题材名（去重保序）。

    12-14 起 ``data/analysis/<yyyymmdd>.jsonl`` 每行带 ``gated``；更早的行没有这个
    字段，取不到就返回空表——那是「闸门还没上线」，不是「今天一条都没拦」。
    """
    p = Path(analysis_path)
    if not p.exists():
        return []
    themes: List[str] = []
    seen: Set[str] = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not row.get("gated"):
            continue
        for theme in row.get("themes") or ():
            name = str(theme or "").strip()
            if name and name not in seen:
                seen.add(name)
                themes.append(name)
    return themes
