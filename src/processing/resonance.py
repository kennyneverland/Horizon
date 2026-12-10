"""题材与新闻的共振判定。

两侧各自回答一半：
  盘面侧（theme_streak）：这个题材连着几天被买，板块涨幅跑没跑赢当日中位数。
  新闻侧（news_pool）：这个题材最近几天有没有事实性新闻。

为什么要用候选池：一个题材完全可能每天各有两条新闻、条条都不够格进当日 33 条，
累积起来却是最硬的证据。用「今天什么最重要」的横向榜单去回答「这个题材
连续发酵了吗」，方向就错了。

判定三个条件同时满足才进候选：
  1. 盘面连续达标（涨停家数 + 占比阈值，来自 theme_streak）；
  2. 板块涨幅相对当日中位数为正（涨停家数会骗人，必须扣掉 beta）；
  3. 新闻侧近 N 天有至少 1 条命中。

只有前两条、没有第三条的，单独列为「盘面强但无新闻」——那不是共振，
但也不能直接丢，读者需要知道它是纯资金驱动。

新闻侧只看文本命中，**不看新闻分数**。分数里含题材加权，而过热线不加权，
用分数判定等于让「过热」把共振信号抹掉——而过热恰恰是共振最强的形态。
加权只应影响「该不该读」的排序，不应影响「盘面和新闻有没有对上」这个事实。
过热由 ``overheat`` 参数传入，只写进 ``hot`` 字段供渲染标注，不参与筛选。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DEFAULT_NEWS_DAYS = 7  # 新闻回查窗口：比盘面的 10 交易日短，因为太久以前的新闻解释不了今天的走强
MIN_TOKEN_LEN = 2

GENERIC_SUFFIXES = (
    "概念", "板块", "产业", "技术", "科技", "行业", "指数",
    "主题", "题材", "赛道",
)  # 太短的词会满屏匹配（「电子」两字）


def _tokens_of(name: str) -> List[str]:
    """题材名 -> 可用于文本匹配的词。

    「智算中心（AIDC）」这类带括号的，主名和括号内容都算；两个字的概念名\n    （「军工」「金融」）在新闻里几乎篇篇都有，不具区分度，只保留三字以上。
    """
    raw = str(name or "").strip()
    if not raw:
        return []
    parts = [raw]
    m = re.search(r"[（(]([^）)]+)[）)]", raw)
    if m:
        parts.append(m.group(1))
        head = re.sub(r"[（(][^）)]+[）)]", "", raw).strip()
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
    """按日期升序读候选池，只取最近 days 个文件。"""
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
                    # 原始分（加权前）。共振判定只看文本命中，
                    # 不看分；但回查统计要能拿到未被加权污染的分。
                    "score_raw": item.get("score_raw"),
                }
            )
    return rows


# 盘面复盘类标题不是事实性新闻：它复述的是当天涨跌，不是「发生了什么」。
# 2026-12-10 数字经济（量子科技）的共振证据是「A股收评：创业板指缩量跌超1%，
# 量子科技概念逆势走强」——这是盘面消息，不是催化，不能当共振。
MARKET_RECAP_MARKERS = (
    "收评", "午评", "早评", "盘前", "复盘", "异动", "涨停分析",
    "龙虎榜", "资金流向", "快讯", "收盘",
)


def match_news(
    items: Iterable[Dict[str, Any]],
    theme_name: str,
    extra_tokens: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """在候选池里找这个题材的新闻，最新的排前。"""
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
        # 只认标题命中：正文里带一句题材名太常见，虎牙那条罚没新闻就是靠正文
        # 里的「旅游」混进共振的。宁可不列，也不拿无关新闻充数。
        if any(marker in title for marker in MARKET_RECAP_MARKERS):
            continue
        for token in tokens:
            in_title = token in title
            if not in_title:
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
    overheat: Optional[Dict[str, List[str]]] = None,
    limit: int = 8,
) -> Dict[str, Any]:
    """把盘面连续表和新闻候选池合成共振候选。

    返回直接可落盘／可渲染的 dict。新闻池不存在时不报错，
    返回 ``news_available: false``，让下游只印盘面侧。
    """
    streaks = (streaks_doc or {}).get("streaks") or []
    items = load_pool(news_dir, days=news_days)
    news_available = bool(items)

    resonated: List[Dict[str, Any]] = []
    strong_only: List[Dict[str, Any]] = []
    dropped_by_flow: List[Dict[str, Any]] = []

    for s in streaks:
        theme_name = s.get("name") or ""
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
            # 过热是共振最强的形态，不是取消共振的理由。
            # 标上它，读者才知道“这条线走强但已充分交易”；不标，风险就被藏了。
            "hot": bool((overheat or {}).get(theme_name)),
        }
        if not flow_ok:
            base["reason"] = "板块涨幅落后于当日中位数，涨停家数不代表走强"
            dropped_by_flow.append(base)
            continue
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
