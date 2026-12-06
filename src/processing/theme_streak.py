"""题材连续强度：某个题材到底连续几天在走强。

晚报的矩阵说「这条线今天被买了」，但说不出「是不是连着第三天被买」。而后者才是
判断一条线能不能续的关键——单日涨停可能是消息刺激，连着三天才叫资金在持续认。

**以盘面为锚，不用新闻。** 涨停家数是结构化数据，每天都有、口径固定、可回算；
新闻名子对不上就断了。所以先把盘面侧的连续强度算出来，新闻端只做后续验证。

**用占比而不是绝对家数。** 涨停总数逐日差很大（同一周内可以从 417 家掉到 37 家），
绝对家数跨日不可比。这里用「该题材涨停家数 / 当日涨停总数」。这也正好处理了
PQC 案例里那个陷阱：11-27 三未信安 +13.20% 但当天大盘普涨，单票不能算题材走强。

**题材名先归一化。** 「数字经济」与「数字经济(量子科技)」是同一个东西，不归一化
连续链就断在中间。归一化与 ``post_market._norm_theme`` 是同一份实现。

阈值是初值，尚未用真实数据验证：本地只有两个交易日的历史，而「连续 N 天」至少要
N+1 天才验得了。下游拿到 ``enough_history=false`` 时应把结论当观察项。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from .theme_key import normalize_theme_name

# 「其他」是聚合项，不是题材，算连续强度没有意义。
_AGGREGATE_NAMES = {"其他", "其它", "未分类"}

DEFAULT_WINDOW = 10
DEFAULT_MIN_LIMIT_UP = 2      # 单票涨停不算题材走强
DEFAULT_MIN_SHARE_PCT = 5.0   # 占当日涨停总数 5% 以上，过滤普涨日的噪声
DEFAULT_MIN_DAYS = 2          # 至少连续两天，第一天不判断


def _themes_of_doc(doc: Dict[str, Any]) -> tuple:
    """取一份 market_history 里的 (日期, 涨停总数, [(名字, 家数), ...])。"""
    date = str(doc.get("date") or "")
    kpi = doc.get("kpi") or {}
    total = kpi.get("limit_up")
    try:
        total = int(total) if total is not None else 0
    except (TypeError, ValueError):
        total = 0
    rows = []
    for item in kpi.get("_themes") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        try:
            count = int(item.get("limit_up") or 0)
        except (TypeError, ValueError):
            count = 0
        rows.append((name, count))
    return date, total, rows


def compute_streaks(
    docs: Iterable[Dict[str, Any]],
    *,
    window: int = DEFAULT_WINDOW,
    min_limit_up: int = DEFAULT_MIN_LIMIT_UP,
    min_share_pct: float = DEFAULT_MIN_SHARE_PCT,
    min_days: int = DEFAULT_MIN_DAYS,
) -> Dict[str, Any]:
    """把多天的 market_history 文档算成题材连续强度表。

    ``docs`` 按日期升序传入。返回可直接落盘的 dict。
    """
    docs = [d for d in docs if isinstance(d, dict)]
    docs = sorted(docs, key=lambda d: str(d.get("date") or ""))
    if window and len(docs) > window:
        docs = docs[-window:]

    # key -> {"display": 最新一天的原名, "series": [(date, count, share)]}
    acc: Dict[str, Dict[str, Any]] = {}
    day_totals: List[tuple] = []
    for doc in docs:
        date, total, rows = _themes_of_doc(doc)
        if not date:
            continue
        day_totals.append((date, total))
        for name, count in rows:
            if name in _AGGREGATE_NAMES:
                continue
            key = normalize_theme_name(name)
            if not key:
                continue
            share = (100.0 * count / total) if total else 0.0
            slot = acc.setdefault(key, {"display": name, "series": []})
            slot["display"] = name  # 最新的名字优先，用作展示
            slot["series"].append((date, count, share))

    streaks: List[Dict[str, Any]] = []
    for key, slot in acc.items():
        series = slot["series"]
        # 从最新一天往前数连续满足条件的天数
        run = 0
        for _date, count, share in reversed(series):
            if count >= min_limit_up and share >= min_share_pct:
                run += 1
            else:
                break
        if run < min_days:
            continue
        hit = [
            {
                "date": d,
                "limit_up": c,
                "share_pct": round(s, 1),
            }
            for d, c, s in series[-run:]
        ]
        streaks.append(
            {
                "key": key,
                "name": slot["display"],
                "days": run,
                "latest_limit_up": hit[-1]["limit_up"],
                "latest_share_pct": hit[-1]["share_pct"],
                "peak_share_pct": max(x["share_pct"] for x in hit),
                "series": hit,
            }
        )

    streaks.sort(key=lambda s: (-s["days"], -s["latest_share_pct"]))
    days_available = len(day_totals)
    return {
        "date": day_totals[-1][0] if day_totals else "",
        "window": window,
        "days_available": days_available,
        # 「连续 N 天」至少要 N+1 天才验得了：只有 2 天时，run=2 分不清是刚开
        # 始还是已经持续很久，下游要把结论当观察项。
        "enough_history": days_available > min_days,
        "params": {
            "min_limit_up": min_limit_up,
            "min_share_pct": min_share_pct,
            "min_days": min_days,
        },
        "day_totals": [{"date": d, "limit_up": t} for d, t in day_totals],
        "streaks": streaks,
    }


def load_history(history_dir, *, window: int = DEFAULT_WINDOW) -> List[Dict[str, Any]]:
    """读最近 window 份 market_history 文档，按日期升序返回。读不了就少给，不抛。"""
    import json
    from pathlib import Path

    root = Path(history_dir)
    if not root.is_dir():
        return []
    paths = sorted(root.glob("*.json"))
    if window and len(paths) > window:
        paths = paths[-window:]
    docs: List[Dict[str, Any]] = []
    for path in paths:
        try:
            docs.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001 - 单份坏了不该让整张表为空
            continue
    return docs
