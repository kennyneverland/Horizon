"""\u9898\u6750\u540d\u540c\u4e49\u8868\uff1a\u4e24\u5c42\uff0c\u4e00\u5c42\u81ea\u4e3e\u3001\u4e00\u5c42\u663e\u5f0f\u3002

\u4e3a\u4ec0\u4e48\u8981\u4e24\u5c42\uff1a2026-12-06 \u5b9e\u6d4b\uff0c\u300c\u534a\u5bfc\u4f53\u6982\u5ff5\u300d115 \u53ea\u3001\u300c\u82af\u7247\u6982\u5ff5\u300d96 \u53ea\uff0c
\u4e24\u8fb9\u90fd\u6302\u7684\u53ea\u6709 46 \u53ea\uff0cJaccard 0.279\u3002**\u5b83\u4eec\u5728\u6210\u5458\u5c42\u9762\u4e0d\u662f\u540c\u4e00\u6279\u7968**\uff08\u534a\u5bfc\u4f53\u504f
\u5236\u9020\u6750\u6599\u3001\u82af\u7247\u504f\u8bbe\u8ba1\u5e94\u7528\uff09\uff0c\u6240\u4ee5\u9760\u91cd\u5408\u5ea6\u81ea\u4e3e\u6c38\u8fdc\u53d1\u73b0\u4e0d\u4e86\u5b83\u4eec\u3002
\u4f46\u5bf9\u65b0\u95fb\u5339\u914d\u800c\u8a00\uff0c\u300c\u82af\u7247\u6da8\u4ef7\u300d\u548c\u300c\u534a\u5bfc\u4f53\u6da8\u4ef7\u300d\u8bf4\u7684\u662f\u540c\u4e00\u4ef6\u4e8b\uff0c\u5fc5\u987b\u4e92\u8ba4\u3002

\u6240\u4ee5\uff1a
  - **\u81ea\u4e3e**\uff08`build_from_members`\uff09\uff1a\u6210\u5458\u51e0\u4e4e\u5b8c\u5168\u91cd\u5408\u7684\u4e24\u4e2a\u540d\u5b57\uff0c\u81ea\u52a8\u5408\u5e76\u3002\u89e3\u51b3 IT\u670d\u52a1\u2161/\u2162\u3001
    \u6c7d\u8f66/\u6c7d\u8f66\u96f6\u90e8\u4ef6\u3001\u589e\u53d1\u9884\u6848\u6307\u6570/\u5b9a\u589e\u9884\u6848 \u8fd9\u7c7b\u540c\u4e00\u4e1c\u897f\u4e24\u4e2a\u5199\u6cd5\u3002
  - **\u663e\u5f0f\u8868**\uff08`MANUAL`\uff09\uff1a\u6210\u5458\u4e0d\u91cd\u5408\u4f46\u4ea7\u4e1a\u4e0a\u6307\u540c\u4e00\u4ef6\u4e8b\u7684\uff0c\u4eba\u5de5\u786e\u8ba4\u3002
    **\u6bcf\u6761\u90fd\u8981\u5199\u4f9d\u636e\uff0c\u53ef\u6838\u5bf9\u53ef\u63a8\u7ffb**\uff1b\u4e0d\u653e\u4e0a\u4e0b\u4f4d\u5173\u7cfb\uff08\u4eba\u5f62\u673a\u5668\u4eba\u4e0d\u5e76\u5165\u673a\u5668\u4eba\uff0c
    \u90a3\u4f1a\u628a\u7cbe\u7ec6\u9898\u6750\u62c9\u5e73\u5230\u6cdb\u6982\u5ff5\uff09\u3002

\u672c\u6a21\u5757\u53ea\u7ba1\u300c\u4e24\u4e2a\u540d\u5b57\u662f\u4e0d\u662f\u540c\u4e00\u4ef6\u4e8b\u300d\uff0c\u4e0d\u7ba1\u9898\u6750\u5f3a\u5ea6\u3001\u4e0d\u7ba1\u5f52\u7c7b\u3002
"""

from __future__ import annotations

import base64
import itertools
import json
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

# \u81ea\u4e3e\u9608\u503c\uff1a\u51e0\u4e4e\u5b8c\u5168\u91cd\u5408\u624d\u7b97\u540c\u4e00\u4ef6\u4e8b\u3002\u8fc7\u4f4e\u4f1a\u628a\u4e0a\u4e0b\u4f4d\u5e76\u6389\u3002
AUTO_MIN_JACCARD = 0.85
AUTO_MIN_CONTAIN = 0.95
AUTO_MIN_MEMBERS = 5

# \u663e\u5f0f\u540c\u4e49\uff1a\u6210\u5458\u4e0d\u91cd\u5408\uff0c\u4f46\u4ea7\u4e1a\u4e0a\u6307\u540c\u4e00\u4ef6\u4e8b\u3002\n# \u6bcf\u6761\u5e26\u4f9d\u636e\uff0c\u4e0d\u662f\u51ed\u7a7a\u5199\u7684\u522b\u540d\u3002
MANUAL: Dict[str, Dict[str, Any]] = {
    "\u534a\u5bfc\u4f53": {
        "aliases": ["\u82af\u7247"],
        "basis": "\u534a\u5bfc\u4f53\u4e0e\u82af\u7247\u5728\u4ea7\u4e1a\u94fe\u4e0a\u6307\u540c\u4e00\u6761\u94fe\uff08\u8bbe\u8ba1-\u5236\u9020-\u5c01\u6d4b\uff09\uff0c"
                 "\u65b0\u95fb\u4e24\u79cd\u5199\u6cd5\u6307\u540c\u4e00\u4ef6\u4e8b\uff1b\u4f46\u6210\u5458\u53ea\u91cd\u53e0\u4e00\u534a",
    },
    "\u82af\u7247": {
        "aliases": ["\u534a\u5bfc\u4f53"],
        "basis": "\u540c\u4e0a\uff0c\u53cc\u5411",
    },
    "\u4eba\u5de5\u667a\u80fd": {
        "aliases": ["AI"],
        "basis": "AI \u662f\u4eba\u5de5\u667a\u80fd\u7684\u901a\u7528\u82f1\u6587\u7f29\u5199\uff0c\u65b0\u95fb\u91cc\u4e24\u79cd\u5199\u6cd5\u6df7\u7528\uff1b"
                 "\u4f46 AI \u53ea\u6709\u4e24\u4e2a\u5b57\u6bcd\uff0c\u547d\u4e2d\u5f52 loose",
    },
}


def build_from_members(
    members: Dict[str, Set[str]],
    *,
    min_jaccard: float = AUTO_MIN_JACCARD,
    min_contain: float = AUTO_MIN_CONTAIN,
    min_members: int = AUTO_MIN_MEMBERS,
) -> Dict[str, Any]:
    """\u4ece\u6210\u5458\u96c6\u5408\u81ea\u4e3e\u540c\u4e49\u540d\u3002\u8fd4\u56de\u53ef\u843d\u76d8\u7684 dict\u3002"""
    items = [(k, v) for k, v in members.items() if len(v) >= min_members]
    pairs: List[Dict[str, Any]] = []
    for (a, sa), (b, sb) in itertools.combinations(items, 2):
        inter = len(sa & sb)
        if inter < min_members:
            continue
        jac = inter / len(sa | sb)
        contain = inter / min(len(sa), len(sb))
        if jac < min_jaccard or contain < min_contain:
            continue
        pairs.append(
            {
                "a": a,
                "b": b,
                "jaccard": round(jac, 3),
                "contain": round(contain, 3),
                "inter": inter,
                "a_size": len(sa),
                "b_size": len(sb),
            }
        )
    pairs.sort(key=lambda x: -x["jaccard"])

    mapping: Dict[str, List[str]] = defaultdict(list)
    for p in pairs:
        mapping[p["a"]].append(p["b"])
        mapping[p["b"]].append(p["a"])
    return {
        "params": {
            "min_jaccard": min_jaccard,
            "min_contain": min_contain,
            "min_members": min_members,
        },
        "pairs": pairs,
        "mapping": {k: sorted(set(v)) for k, v in mapping.items()},
    }


def load_members(cache_path: Path) -> Dict[str, Set[str]]:
    """\u4ece concept_cache.json \u53d6\u6bcf\u4e2a\u9898\u6750\u7684\u6210\u5458\u96c6\u5408\u3002\u8bfb\u4e0d\u4e86\u5c31\u8fd4\u56de\u7a7a\u3002"""
    try:
        doc = json.loads(Path(cache_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    members: Dict[str, Set[str]] = defaultdict(set)
    for code, row in (doc or {}).items():
        if not isinstance(row, dict):
            continue
        for t in row.get("themes") or []:
            members[str(t)].add(str(code))
    return members


def combined_mapping(auto: Dict[str, Any]) -> Dict[str, List[str]]:
    """\u81ea\u4e3e + \u663e\u5f0f\uff0c\u5408\u6210\u4e00\u5f20\u5b8c\u6574\u5bf9\u7167\u8868\u3002"""
    out: Dict[str, List[str]] = defaultdict(list)
    for k, v in ((auto or {}).get("mapping") or {}).items():
        out[k].extend(v)
    for k, spec in MANUAL.items():
        out[k].extend(spec.get("aliases") or [])
    return {k: sorted(set(v)) for k, v in out.items()}


# ---------------------------------------------------------------------------
# 2027-01-03：题材名对齐到当前索引 + 同名词去重（写方与共振自举共用）
#
# 背景：成员重合度自举会把「同名反推」当成别名：两个题材名字不同但成员几乎相同
# （汽车 / 汽车零部件），反推后就会把「另一题材的正名」写成别名，新闻里提
# 「汽车零部件」时两个题材同时被挂上；另外旧题材名（IT服务Ⅱ、昨日涨停、
# 增发预案指数）已不在当前索引里，读方按索引名精确匹配永远命不中。
#
# 口径（2027-01-03 定）：
#   1. 题材名不在当前索引：先按 THEME_RENAMES 对齐，再去罗马数字后缀（Ⅱ/Ⅲ）；
#      仍对不上就整组丢弃，不猜；
#   2. 别名词对齐后等于本组题材名，或本身就是索引里另一题材的正名 → 去重；
#      （正名由索引自己匹配，不再当别名的词；不做「降权保留」）
#   3. 对齐后题材、权重、来源相同的组合并词表。
# ---------------------------------------------------------------------------

THEME_RENAMES = {"增发预案指数": "定增预案"}
ROMAN_SUFFIXES = ("Ⅱ", "Ⅲ", "Ⅱ", "Ⅲ")


def load_index_names(path: Path) -> Set[str]:
    """读题材索引（base64 + zlib，分片拼接）里的全部题材名；读不到返回空集。"""
    path = Path(path)
    parts = [path] + sorted(path.parent.glob(path.name + ".p[0-9]*"))
    try:
        raw = b"".join(p.read_bytes() for p in parts if p.exists())
    except OSError:
        return set()
    if not raw:
        return set()
    try:
        doc = json.loads(zlib.decompress(base64.b64decode(raw)))
    except (ValueError, zlib.error):
        return set()
    return {str(r[1]) for r in (doc.get("themes") or []) if isinstance(r, list) and len(r) > 1}


def align_theme_name(name: str, index_names: Set[str]) -> str:
    """把旧题材名对齐到当前索引名；对不上返回空串。"""
    name = str(name or "").strip()
    if not name:
        return ""
    if name in index_names:
        return name
    renamed = THEME_RENAMES.get(name)
    if renamed and renamed in index_names:
        return renamed
    for suffix in ROMAN_SUFFIXES:
        if name.endswith(suffix):
            base = name[: -len(suffix)]
            if base in index_names:
                return base
    return ""


def normalize_groups(groups: List[Dict[str, Any]], index_names: Set[str]) -> tuple:
    """对齐到当前索引名 + 同名词去重 + 同题材同权同源合并。返回 (groups, report)。"""
    merged: Dict[tuple, Dict[str, Any]] = {}
    report: Dict[str, List[Any]] = {
        "aligned": [],
        "dropped_theme_missing": [],
        "dropped_term_same_name": [],
        "dropped_empty": [],
    }
    for g in groups:
        if not isinstance(g, dict):
            continue
        themes: List[str] = []
        for name in g.get("themes") or []:
            aligned = align_theme_name(name, index_names)
            if aligned and aligned not in themes:
                themes.append(aligned)
            if aligned and aligned != str(name):
                report["aligned"].append([str(name), aligned])
        if not themes:
            report["dropped_theme_missing"].append([str(t) for t in (g.get("themes") or [])])
            continue
        terms: List[str] = []
        for term in g.get("terms") or []:
            raw_term = str(term or "").strip()
            if not raw_term:
                continue
            aligned_term = align_theme_name(raw_term, index_names)
            if (aligned_term and aligned_term in themes) or raw_term in index_names:
                report["dropped_term_same_name"].append([",".join(themes), raw_term])
                continue
            kept_term = aligned_term or raw_term
            if kept_term not in terms:
                terms.append(kept_term)
        if not terms:
            report["dropped_empty"].append(",".join(themes))
            continue
        key = (tuple(themes), round(float(g.get("w", 1.0)), 4), g.get("source"))
        if key in merged:
            for t in terms:
                if t not in merged[key]["terms"]:
                    merged[key]["terms"].append(t)
        else:
            ng = dict(g)
            ng["themes"] = themes
            ng["terms"] = terms
            merged[key] = ng
    return list(merged.values()), report


def normalize_mapping(
    mapping: Dict[str, List[str]], index_names: Set[str]
) -> Dict[str, List[str]]:
    """同义表（题材名 → 同义词）与别名表同口径：对齐到当前索引名 + 去同名对。

    - 键对不上索引：按 THEME_RENAMES / 去罗马数字后缀对齐，仍对不上整条丢弃；
    - 值对齐后等于键，或值本身就是索引里另一题材的正名 → 去重；
    - 去重后无值的键丢弃。
    """
    out: Dict[str, List[str]] = {}
    for name, vals in (mapping or {}).items():
        key = align_theme_name(name, index_names)
        if not key:
            continue
        keep: List[str] = []
        for val in vals or []:
            raw = str(val or "").strip()
            if not raw:
                continue
            aligned = align_theme_name(raw, index_names)
            if (aligned and aligned == key) or raw in index_names:
                continue
            token = aligned or raw
            if token not in keep:
                keep.append(token)
        if keep:
            out[key] = sorted(keep)
    return out
