"""\u9898\u6750\u4e0e\u65b0\u95fb\u7684\u5171\u632f\u5224\u5b9a\u3002

\u4e24\u4fa7\u5404\u81ea\u56de\u7b54\u4e00\u534a\uff1a
  \u76d8\u9762\u4fa7\uff08theme_streak\uff09\uff1a\u8fd9\u4e2a\u9898\u6750\u8fde\u7740\u51e0\u5929\u88ab\u4e70\uff0c\u677f\u5757\u6da8\u5e45\u8dd1\u6ca1\u8dd1\u8d62\u5f53\u65e5\u4e2d\u4f4d\u6570\u3002
  \u65b0\u95fb\u4fa7\uff08news_pool\uff09\uff1a\u8fd9\u4e2a\u9898\u6750\u6700\u8fd1\u51e0\u5929\u6709\u6ca1\u6709\u4e8b\u5b9e\u6027\u65b0\u95fb\u3002

\u4e3a\u4ec0\u4e48\u8981\u7528\u5019\u9009\u6c60\uff1a\u4e00\u4e2a\u9898\u6750\u5b8c\u5168\u53ef\u80fd\u6bcf\u5929\u5404\u6709\u4e24\u6761\u65b0\u95fb\u3001\u6761\u6761\u90fd\u4e0d\u591f\u683c\u8fdb\u5f53\u65e5 33 \u6761\uff0c
\u7d2f\u79ef\u8d77\u6765\u5374\u662f\u6700\u786c\u7684\u8bc1\u636e\u3002\u7528\u300c\u4eca\u5929\u4ec0\u4e48\u6700\u91cd\u8981\u300d\u7684\u6a2a\u5411\u699c\u5355\u53bb\u56de\u7b54\u300c\u8fd9\u4e2a\u9898\u6750
\u8fde\u7eed\u53d1\u9175\u4e86\u5417\u300d\uff0c\u65b9\u5411\u5c31\u9519\u4e86\u3002

\u5224\u5b9a\u4e09\u4e2a\u6761\u4ef6\u540c\u65f6\u6ee1\u8db3\u624d\u8fdb\u5019\u9009\uff1a
  1. \u76d8\u9762\u8fde\u7eed\u8fbe\u6807\uff08\u6da8\u505c\u5bb6\u6570 + \u5360\u6bd4\u9608\u503c\uff0c\u6765\u81ea theme_streak\uff09；
  2. \u677f\u5757\u6da8\u5e45\u76f8\u5bf9\u5f53\u65e5\u4e2d\u4f4d\u6570\u4e3a\u6b63\uff08\u6da8\u505c\u5bb6\u6570\u4f1a\u9a97\u4eba\uff0c\u5fc5\u987b\u6263\u6389 beta\uff09\uff1b
  3. \u65b0\u95fb\u4fa7\u8fd1 N \u5929\u6709\u81f3\u5c11 1 \u6761\u547d\u4e2d\u3002

\u53ea\u6709\u524d\u4e24\u6761\u3001\u6ca1\u6709\u7b2c\u4e09\u6761\u7684\uff0c\u5355\u72ec\u5217\u4e3a\u300c\u76d8\u9762\u5f3a\u4f46\u65e0\u65b0\u95fb\u300d\u2014\u2014\u90a3\u4e0d\u662f\u5171\u632f\uff0c
\u4f46\u4e5f\u4e0d\u80fd\u76f4\u63a5\u4e22\uff0c\u8bfb\u8005\u9700\u8981\u77e5\u9053\u5b83\u662f\u7eaf\u8d44\u91d1\u9a71\u52a8\u3002
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DEFAULT_NEWS_DAYS = 7  # \u65b0\u95fb\u56de\u67e5\u7a97\u53e3\uff1a\u6bd4\u76d8\u9762\u7684 10 \u4ea4\u6618\u65e5\u77ed\uff0c\u56e0\u4e3a\u592a\u4e45\u4ee5\u524d\u7684\u65b0\u95fb\u89e3\u91ca\u4e0d\u4e86\u4eca\u5929\u7684\u8d70\u5f3a
MIN_TOKEN_LEN = 2

GENERIC_SUFFIXES = (
    "概念", "板块", "产业", "技术", "科技", "行业", "指数",
    "主题", "题材", "赛道",
)  # \u592a\u77ed\u7684\u8bcd\u4f1a\u6ee1\u5c4f\u5339\u914d\uff08\u300c\u7535\u5b50\u300d\u4e24\u5b57\uff09


def _tokens_of(name: str) -> List[str]:
    """\u9898\u6750\u540d -> \u53ef\u7528\u4e8e\u6587\u672c\u5339\u914d\u7684\u8bcd\u3002

    \u300c\u667a\u7b97\u4e2d\u5fc3\uff08AIDC\uff09\u300d\u8fd9\u7c7b\u5e26\u62ec\u53f7\u7684\uff0c\u4e3b\u540d\u548c\u62ec\u53f7\u5185\u5bb9\u90fd\u7b97\uff1b\u4e24\u4e2a\u5b57\u7684\u6982\u5ff5\u540d\n    \uff08\u300c\u519b\u5de5\u300d\u300c\u91d1\u878d\u300d\uff09\u5728\u65b0\u95fb\u91cc\u51e0\u4e4e\u7bc7\u7bc7\u90fd\u6709\uff0c\u4e0d\u5177\u533a\u5206\u5ea6\uff0c\u53ea\u4fdd\u7559\u4e09\u5b57\u4ee5\u4e0a\u3002
    """
    raw = str(name or "").strip()
    if not raw:
        return []
    parts = [raw]
    m = re.search(r"[\uff08(]([^\uff09)]+)[\uff09)]", raw)
    if m:
        parts.append(m.group(1))
        head = re.sub(r"[\uff08(][^\uff09)]+[\uff09)]", "", raw).strip()
        if head:
            parts.append(head)
    out: List[str] = []
    for p in parts:
        p = p.strip()
        if len(p) >= MIN_TOKEN_LEN and p not in out:
            out.append(p)
    # 剥通用后缀得核心词：量子科技 -> 量子。
    # 东财体系里没有「量子计算」「量子通信」这些名字，新闻写这些词就命中不了原名，
    # 只能靠核心词兜住。它比原名宽，命中时要单独记一个标记。
    core = raw
    for suf in GENERIC_SUFFIXES:
        if core.endswith(suf) and len(core) - len(suf) >= MIN_TOKEN_LEN:
            core = core[: -len(suf)]
            break
    if core != raw and core not in out:
        out.append(core)
    return out


def load_pool(out_dir: Path, *, days: int = DEFAULT_NEWS_DAYS) -> List[Dict[str, Any]]:
    """\u6309\u65e5\u671f\u5347\u5e8f\u8bfb\u5019\u9009\u6c60\uff0c\u53ea\u53d6\u6700\u8fd1 days \u4e2a\u6587\u4ef6\u3002"""
    out_dir = Path(out_dir)
    if not out_dir.exists():
        return []
    files = sorted(out_dir.glob("*.json"))[-days:]
    rows: List[Dict[str, Any]] = []
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        day = str(doc.get("date") or path.stem)
        for item in doc.get("items") or []:
            if not isinstance(item, dict):
                continue
            rows.append(
                {
                    "date": day,
                    "title": str(item.get("title") or ""),
                    "excerpt": str(item.get("excerpt") or ""),
                    "url": str(item.get("url") or ""),
                    "source": str(item.get("source") or item.get("profile") or ""),
                    "published_at": str(item.get("published_at") or ""),
                }
            )
    return rows


def match_news(
    items: Iterable[Dict[str, Any]],
    theme_name: str,
    extra_tokens: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """\u5728\u5019\u9009\u6c60\u91cc\u627e\u8fd9\u4e2a\u9898\u6750\u7684\u65b0\u95fb\uff0c\u6700\u65b0\u7684\u6392\u524d\u3002"""
    tokens = _tokens_of(theme_name)
    # 同义表里的别名（半导体<->芯片 这类成员不重合的）。
    # 别名不是原名，命中一律算 loose。
    for extra in extra_tokens or []:
        extra = str(extra or "").strip()
        if len(extra) >= MIN_TOKEN_LEN and extra not in tokens:
            tokens.append(extra)
    if not tokens:
        return []
    hits: List[Dict[str, Any]] = []
    name = str(theme_name or "").strip()
    for item in items:
        title = (item.get("title") or "")
        excerpt = (item.get("excerpt") or "")
        if not title and not excerpt:
            continue
        for token in tokens:
            in_title = token in title
            if not in_title and token not in excerpt:
                continue
            hit = dict(item)
            hit["matched"] = token
            # 标题命中可能是硬证据；正文命中一律 loose。
            # 正文里提一句“量子科技”很常见，不能当硬证据。
            hit["match_kind"] = "full" if (in_title and token == name) else "loose"
            hit["in_title"] = bool(in_title)
            hits.append(hit)
            break
    hits.sort(key=lambda x: (x.get("date") or "", x.get("published_at") or ""), reverse=True)
    return hits


def build_resonance(
    streaks_doc: Dict[str, Any],
    news_dir: Path,
    *,
    news_days: int = DEFAULT_NEWS_DAYS,
    require_flow_positive: bool = True,
    alias_map: Optional[Dict[str, List[str]]] = None,
    limit: int = 8,
) -> Dict[str, Any]:
    """\u628a\u76d8\u9762\u8fde\u7eed\u8868\u548c\u65b0\u95fb\u5019\u9009\u6c60\u5408\u6210\u5171\u632f\u5019\u9009\u3002

    \u8fd4\u56de\u76f4\u63a5\u53ef\u843d\u76d8\uff0f\u53ef\u6e32\u67d3\u7684 dict\u3002\u65b0\u95fb\u6c60\u4e0d\u5b58\u5728\u65f6\u4e0d\u62a5\u9519\uff0c\n    \u8fd4\u56de ``news_available: false``\uff0c\u8ba9\u4e0b\u6e38\u53ea\u5370\u76d8\u9762\u4fa7\u3002
    """
    streaks = (streaks_doc or {}).get("streaks") or []
    items = load_pool(news_dir, days=news_days)
    news_available = bool(items)

    resonated: List[Dict[str, Any]] = []
    strong_only: List[Dict[str, Any]] = []
    dropped_by_flow: List[Dict[str, Any]] = []

    for s in streaks:
        rel = s.get("latest_board_pct_rel")
        flow_ok = not (require_flow_positive and isinstance(rel, (int, float)) and rel < 0)
        base = {
            "key": s.get("key"),
            "name": s.get("name"),
            "days": s.get("days"),
            "latest_limit_up": s.get("latest_limit_up"),
            "latest_share_pct": s.get("latest_share_pct"),
            "latest_board_pct": s.get("latest_board_pct"),
            "latest_board_pct_rel": rel,
            "latest_net": s.get("latest_net"),
            "flow_conflict_days": s.get("flow_conflict_days") or [],
        }
        if not flow_ok:
            base["reason"] = "\u677f\u5757\u6da8\u5e45\u843d\u540e\u4e8e\u5f53\u65e5\u4e2d\u4f4d\u6570\uff0c\u6da8\u505c\u5bb6\u6570\u4e0d\u4ee3\u8868\u8d70\u5f3a"
            dropped_by_flow.append(base)
            continue
        theme_name = s.get("name") or ""
        aliases = (alias_map or {}).get(theme_name) or []
        hits = match_news(items, theme_name, aliases)
        if hits:
            base["news_count"] = len(hits)
            base["news_strict_count"] = sum(
                1 for h in hits if h.get("match_kind") == "full"
            )
            base["news_days"] = sorted({h["date"] for h in hits}, reverse=True)
            base["news"] = hits[:3]
            resonated.append(base)
        else:
            base["news_count"] = 0
            strong_only.append(base)

    resonated.sort(key=lambda x: (-(x.get("days") or 0), -(x.get("latest_share_pct") or 0)))
    strong_only.sort(key=lambda x: (-(x.get("days") or 0), -(x.get("latest_share_pct") or 0)))

    return {
        "date": (streaks_doc or {}).get("date") or "",
        "news_available": news_available,
        "news_days": news_days,
        "news_total": len(items),
        "require_flow_positive": require_flow_positive,
        "resonated": resonated[:limit],
        "strong_only": strong_only[:limit],
        "dropped_by_flow": dropped_by_flow[:limit],
        "counts": {
            "streaks": len(streaks),
            "resonated": len(resonated),
            "strong_only": len(strong_only),
            "dropped_by_flow": len(dropped_by_flow),
        },
    }
