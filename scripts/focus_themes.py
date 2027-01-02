"""晚报三档题材与当日被引新闻的落盘。

为什么需要这份文件：早报要回答「昨晚说的主线，今天还成不成立」。判据必须能
区分两件事——「今天确实有新消息」和「只是把晚报的话换个说法再说一遍」。前者
需要独立证据，后者应被判成「今日无新消息」。要做到这一点，早报必须知道晚报
当晚到底引用了哪些新闻，否则只能拿晚报自己的结论去证明晚报对（自洽）。

catalysts 是晚报唯一可引用的当日快讯源，条目里没有 URL，只有发布时间、标题与
来源，所以这里存标题指纹；去重时按标题相似度比对，口径与 theme_verify.is_increment
的 0.8 一致。

字段（schema=1）：
    schema      1
    date        YYYY-MM-DD，晚报当日
    buckets     主线 / 活跃 / 蓄势 三档（JSON 键名仍是 潜伏），每档 [{theme, role, stocks}]
    cited_news  当日 catalysts 全部条目 [{time, title, source}]；catalysts 只有 text，
                title 取正文开头【】里的标题（无【】时退回全文）
    counts      各档题材数、个股数、被引新闻条数

空值写空数组或空串，不补 0，不造数据。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = 1
# 蓄势是 2026-11-29 之前的旧名，兼容历史台账
BUCKETS = ("主线", "活跃", "潜伏", "蓄势")
DEFAULT_ROOT = Path("data") / "focus_themes"


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _theme_of(row: Dict[str, Any]) -> str:
    """题材名。活跃档的 tag 形如「食品安全 · 龙虎榜」，取分隔符前那半截。"""
    theme = _text(row.get("theme")) or _text(row.get("name"))
    if theme:
        return theme
    tag = _text(row.get("tag"))
    return tag.split("·")[0].strip() if tag else ""


def _stocks_of(row: Dict[str, Any]) -> List[str]:
    raw = row.get("stocks")
    if isinstance(raw, str):
        raw = raw.replace("、", ",").split(",")
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[str] = []
    for item in raw:
        name = _text(item.get("name") if isinstance(item, dict) else item)
        if name and name not in out:
            out.append(name)
    return out


def _bucket_rows(read: Any, bucket: str) -> List[Dict[str, Any]]:
    focus = ((read or {}).get("focus") or {}) if isinstance(read, dict) else {}
    rows = focus.get(bucket)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _headline(text: str) -> str:
    """catalysts 的 text 形如「【标题】正文…」，取【】内标题做指纹；没有【】退回全文。"""
    t = _text(text)
    if t.startswith("【"):
        end = t.find("】")
        if end > 1:
            return t[1:end].strip()
    return t


def _cited_news(payload: Any) -> List[Dict[str, str]]:
    items = ((payload or {}).get("catalysts") or {}).get("items") or []
    out: List[Dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        # 2027-01-02 审计修复：catalysts 条目字段是 text（不是 title），
        # 此前只读 title 导致 19 期 cited_news 全为 0。
        title = _headline(
            _text(item.get("title")) or _text(item.get("text")) or _text(item.get("content"))
        )
        if not title:
            continue
        out.append(
            {
                "time": _text(item.get("time") or item.get("publish_time")),
                "title": title,
                "source": _text(item.get("source")),
            }
        )
    return out


def build(date: str, read: Any, payload: Any = None) -> Dict[str, Any]:
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for bucket in BUCKETS:
        rows = _bucket_rows(read, bucket)
        if not rows:
            continue
        kept = [
            {
                "theme": _theme_of(r),
                "role": _text(r.get("role")),
                "stocks": _stocks_of(r),
            }
            for r in rows
        ]
        kept = [r for r in kept if r["theme"] or r["stocks"]]
        if kept:
            buckets[bucket] = kept
    cited = _cited_news(payload)
    themes = sum(len(v) for v in buckets.values())
    stocks = sum(len(item["stocks"]) for v in buckets.values() for item in v)
    return {
        "schema": SCHEMA,
        "date": date,
        "buckets": buckets,
        "cited_news": cited,
        "counts": {"themes": themes, "stocks": stocks, "cited_news": len(cited)},
    }


def dump(
    date: str, read: Any, payload: Any = None, root: Optional[Path] = None
) -> Optional[Path]:
    data = build(date, read, payload)
    if not data["buckets"] and not data["cited_news"]:
        print(f"focus_themes: {date} 三档与被引新闻皆空，不落盘")
        return None
    base = Path(root) if root else DEFAULT_ROOT
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{date}.json"
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    c = data["counts"]
    print(
        f"focus_themes: {date} 题材{c['themes']}个/个股{c['stocks']}只"
        f"/被引新闻{c['cited_news']}条 -> {path}"
    )
    return path


def load(date: str, root: Optional[Path] = None) -> Dict[str, Any]:
    base = Path(root) if root else DEFAULT_ROOT
    path = base / f"{date}.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"focus_themes: 读 {path} 失败 {exc}")
        return {}
