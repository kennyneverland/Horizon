"""入报条目的结构化档案：新闻 → 题材 → 个股，一天一份。

页面渲染完，条目对象就没了——`ashare_themes.py` 里那句注释写着
``items are never serialised, so nothing else survives the run``。于是第二天想问
「这条新闻点到的题材、题材点到的个股，市场认不认」就无据可查：页面上的
「医药 — 常山北明、茂莱光学」只是文本，程序读不回来。

这个模块把入报条目连同它们的题材、方向、理由与个股名单写进
``data/morning_history/YYYY-MM-DD.json``，与晚报的 ``data/market_history`` 同构：
一天一份、长期保留、只写不读，不参与当天任何判定。

次日的命中率由 ``scripts/morning_eval.py`` 回填到同一份文件的 ``eval`` 字段。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .analysis_log import _analysis_of, _profile_of, _score_of, _source_label

logger = logging.getLogger(__name__)

CST = timezone(timedelta(hours=8))


def _themes_of(item: Any) -> List[Dict[str, Any]]:
    """把 ``item.metadata["ashare_themes"]`` 压成落盘要的那几列。

    只留 name / direction / reason / members：direction 决定命中方向（负向题材
    跌了才算对），members 是「题材 → 个股」那一跳的唯一记录。渲染时的三只上限
    不适用于这里——落盘要全量，回填才有足够样本。
    """
    themes = (getattr(item, "metadata", None) or {}).get("ashare_themes") or []
    out: List[Dict[str, Any]] = []
    for theme in themes:
        if not isinstance(theme, dict):
            continue
        name = str(theme.get("name") or "").strip()
        if not name:
            continue
        members = [
            str(m).strip()
            for m in (theme.get("members") or [])
            if str(m).strip()
        ]
        out.append(
            {
                "name": name,
                "direction": str(theme.get("direction") or ""),
                "reason": str(theme.get("reason") or ""),
                "members": members,
            }
        )
    return out


def write_morning_history(
    items: Iterable[Any],
    out_dir: Path,
    *,
    today: Optional[str] = None,
    analyzed: Optional[int] = None,
    fetched: Optional[int] = None,
    merged: Optional[int] = None,
    console: Any = None,
) -> Optional[Path]:
    """写当天一份档案，返回路径；写不进去返回 ``None``，不影响出报。"""
    items = list(items)
    if not items:
        return None
    day = today or datetime.now(CST).strftime("%Y-%m-%d")
    rows: List[Dict[str, Any]] = []
    themed = 0
    stocks = 0
    for item in items:
        themes = _themes_of(item)
        if themes:
            themed += 1
        stocks += sum(len(theme["members"]) for theme in themes)
        rows.append(
            {
                "id": str(getattr(item, "id", "") or ""),
                "title": str(getattr(item, "title", "") or ""),
                "url": str(getattr(item, "url", "") or ""),
                "source": _source_label(item),
                "profile": _profile_of(item, "unclassified"),
                "score": _score_of(item),
                "themes": themes,
                "hot_theme_match": str(
                    getattr(_analysis_of(item), "hot_theme_match", "") or ""
                ),
                "hot_boost": getattr(_analysis_of(item), "hot_boost", 0.0) or 0.0,
                "hot_boost_applied": getattr(_analysis_of(item), "hot_boost_applied", 0.0) or 0.0,
                "hot_reason": str(
                    getattr(_analysis_of(item), "hot_reason", "") or ""
                ),
                "market_recap": bool(getattr(_analysis_of(item), "market_recap", False)),
            }
        )
    doc = {
        "date": day,
        "counts": {
            # 2026-12-22 P1-12 对账：四个时点一起落盘（抓取→去重后→分析后→入报），
            # 不再只靠 Actions 日志里的 Counts 行。
            "fetched": fetched,
            "merged": merged,
            "analyzed": analyzed,
            "reported": len(rows),
            "themed": themed,
            "stocks": stocks,
        },
        "items": rows,
    }
    path = Path(out_dir) / f"{day}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as exc:
        logger.warning("Morning history: 写不进去（%s），这一天缺档", exc)
        return None
    if console is not None:
        console.print(
            f"  Morning history: {len(rows)} 条入报，{themed} 条带题材，"
            f"{stocks} 个个股名 -> {path}"
        )
    return path


def write_rendered_pairs(out_dir: Path, day: str, pairs: Iterable[Any]) -> Optional[Path]:
    """把当日早报正文实际渲染的 (题材, 代码) 成员对补写进 morning_history 的 rendered_pairs 字段。

    2026-12-29：资金承载覆盖率分母改为「实际渲染成员行」，由渲染时 `_stock_lines` 收集
    （同题材去重不重印、neutral 方向不渲染的成员不计）；渲染发生在 write_morning_history
    之后，只能渲染完再回写。写失败只告警，不影响出报。
    """
    path = Path(out_dir) / f"{day}.json"
    try:
        rows = []
        for x in (pairs or []):
            if not isinstance(x, (list, tuple)) or len(x) != 2:
                continue
            t, c = str(x[0] or "").strip(), str(x[1] or "").strip()
            if t and len(c) == 6:
                rows.append((t, c))
        norm = sorted(set(rows))
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return None
        doc["rendered_pairs"] = [[t, c] for t, c in norm]
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        return path
    except (OSError, ValueError) as exc:
        logger.warning("Morning history rendered_pairs: 写不进去（%s）", exc)
        return None
