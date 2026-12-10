# -*- coding: utf-8 -*-
"""同花顺概念成员表（只读，仅服务共振块）。

边界（重要）：
- 成员表与概念名映射独立落盘，**不写入** theme_pool / theme_index /
  concept_cache / theme_crosswalk / theme_alias 任何一个。
- 本模块只做读取与统计，不改变任何既有板块的题材归属。
- 关联强度（strength）当前一律为空：关键词规则实测 76/117 未命中，
  核心票也漏（三未信安、电科网安、格尔软件），自动分档会制造假精度。
  标注由人工或模型另行完成，标注前所有统计按全量成员计算。

口径说明（分母不同，不可相加、不可互换）：
- in_concept_rate = 概念内当日涨停家数 / 该概念成分股数
- market_share    = 概念内当日涨停家数 / 当日全市场涨停家数
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

MEMBERS_PATH = Path("data/ths_concept_members.json")
THEME_MAP_PATH = Path("data/ths_theme_map.json")

# strength 为空时归入 unknown；标注后可用 core/related/nominal 分档统计
STRENGTH_LEVELS = ("core", "related", "nominal", "unknown")


def load_members(path: Optional[Path] = None) -> Dict[str, Any]:
    """读取成员表；文件缺失时返回空结构，调用方按"无成员表"处理。"""
    p = Path(path) if path else MEMBERS_PATH
    if not p.exists():
        return {"schema": 1, "concepts": {}}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    doc.setdefault("concepts", {})
    return doc


def load_theme_map(path: Optional[Path] = None) -> Dict[str, str]:
    """读取 lianban 题材名 -> 同花顺概念名 的映射；缺失时返回空表。"""
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    mapping = doc.get("map") if isinstance(doc, dict) else None
    return dict(mapping or {})


def resolve_concept(theme_name: str, theme_map: Dict[str, str]) -> Optional[str]:
    """把 lianban 题材名解析到同花顺概念名；解析不到返回 None（不做模糊匹配）。"""
    if not theme_name:
        return None
    return theme_map.get(theme_name.strip())


def _norm_code(code: str) -> str:
    """统一成 6 位数字，便于与 zt_pool 的 code 字段对齐。"""
    c = str(code or "").strip().upper()
    for suffix in (".SH", ".SZ", ".BJ"):
        if c.endswith(suffix):
            c = c[: -len(suffix)]
            break
    return c


def _select(members: Sequence[Dict[str, Any]], levels: Iterable[str]) -> List[Dict[str, Any]]:
    keep = set(levels)
    return [m for m in members if (m.get("strength") or "unknown") in keep]


def limit_up_code_set(rows: Sequence[Dict[str, Any]]) -> Set[str]:
    """从 zt_pool 的 rows 取当日涨停代码集合。"""
    codes = set()
    for row in rows or []:
        code = _norm_code((row or {}).get("code"))
        if code:
            codes.add(code)
    return codes


def concept_stats(
    concept: str,
    members_doc: Dict[str, Any],
    limit_up_codes: Set[str],
    *,
    levels: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """算单概念当日两个口径的涨停强度。

    limit_up_codes 为当日全市场涨停的 6 位代码集合，market_total 取其长度。
    levels 为 None 表示全量成员；传 core/related 等则只在该档内统计。
    """
    concepts = (members_doc or {}).get("concepts") or {}
    block = concepts.get(concept) or {}
    all_members = block.get("members") or []
    members = all_members if levels is None else _select(all_members, levels)

    name_by_code = {}
    for m in members:
        code = _norm_code(m.get("code"))
        if code:
            name_by_code[code] = m.get("name") or ""
    codes = set(name_by_code)
    hit = sorted(codes & set(limit_up_codes))
    member_count = len(codes)
    market_total = len(limit_up_codes)

    return {
        "concept": concept,
        "levels": "all" if levels is None else "+".join(sorted(levels)),
        "member_count": member_count,
        "matched": len(hit),
        "matched_codes": hit,
        "matched_names": [name_by_code.get(c, "") for c in hit],
        "market_total": market_total,
        "in_concept_rate": (len(hit) / member_count) if member_count else 0.0,
        "market_share": (len(hit) / market_total) if market_total else 0.0,
    }


def strength_breakdown(
    concept: str,
    members_doc: Dict[str, Any],
    limit_up_codes: Set[str],
) -> Dict[str, Dict[str, Any]]:
    """按关联强度分档统计；strength 未标注时全部落在 unknown 档。"""
    out: Dict[str, Dict[str, Any]] = {}
    for level in STRENGTH_LEVELS:
        out[level] = concept_stats(concept, members_doc, limit_up_codes, levels=(level,))
    return out
