"""What the evening brief has been calling for, over the last ten trading days.

The morning digest runs before the open and has no tape of its own. The evening
brief has already judged the previous session and filed its four buckets to
``data/focus_ledger``; this module reads that window back, so the morning can
ask "which of these lines is still building" instead of "which story is
loudest".

The score is a decayed sum::

    score = sum(0.8 ** days_ago * weight[bucket])

Days are **trading days**. The ledger holds one row per session, so the window
is the last N rows, never a calendar span — a ten-calendar-day window would
hold six or seven sessions and quietly shrink after every holiday.

Weights follow what a news catalyst can actually move. 主攻 is already running,
补涨 is the same line's untouched position, 潜伏 is structure-ready-and-waiting:
all three are one news item away from moving, so all three score 1.0. 活跃 is
half first-board and half 龙虎榜 — measured over 2026-11-19..11-30, 34.5% of its
names were 首板 and 23.6% came off the 龙虎榜, while only 14.6% were two boards
or more — so it scores 0.5.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# 交易日窗口，不是自然日：ledger 每个交易日一行。
WINDOW_DAYS = 10
# 三天前的权重 0.51，一周前 0.21，十天前 0.13：一周没再出现的线自然沉底。
DECAY = 0.8
# 主攻与补涨同属主线，同权；潜伏等的是催化，与主线同权；活跃是脉冲，半权。
WEIGHTS = {"主线": 1.0, "活跃": 0.5, "潜伏": 1.0}
# 短于两个字的名字不做包含匹配，「芯片」会命中「芯片设计」是想要的，
# 但「AI」会命中一切，所以设下限。
MIN_KEY = 2


def _norm(text: Any) -> str:
    """去括号内容、空白与「概念／板块」后缀：机器人概念与机器人是同一件事。"""
    raw = re.sub(r"[（(][^）)]*[）)]", "", str(text or ""))
    raw = re.sub(r"\s+", "", raw)
    return re.sub(r"(概念|板块|指数)$", "", raw)


def _ledger_dir() -> Path:
    return Path(os.environ.get("HORIZON_LEDGER_DIR") or "data/focus_ledger")


def load_window(days: int = WINDOW_DAYS) -> List[Dict[str, Any]]:
    """最近 ``days`` 条记录，按日期升序。不过滤 verify：回填的历史没有 verify。"""
    rows: List[Dict[str, Any]] = []
    directory = _ledger_dir()
    if not directory.is_dir():
        return rows
    for path in sorted(directory.glob("*.jsonl")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:  # noqa: BLE001 - a missing month costs history, not the digest
            logger.warning("Focus ledger unreadable (%s): %s", path, exc)
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("date"):
                rows.append(row)
    rows.sort(key=lambda r: str(r.get("date") or ""))
    return rows[-days:] if days > 0 else rows


class FocusWindow:
    """Ten trading days of 主线／活跃／潜伏, scored and indexed by theme."""

    def __init__(self, days: int = WINDOW_DAYS) -> None:
        self.rows = load_window(days)
        self.available = bool(self.rows)
        self.days = [str(r.get("date") or "") for r in self.rows]
        # theme key -> 累积分
        self._score: Dict[str, float] = {}
        # theme key -> 首次出现时的原始写法，用于日志
        self._label: Dict[str, str] = {}
        # theme key -> 每交易日的档位，按日期升序
        self._buckets: Dict[str, List[str]] = {}
        # theme key -> 每交易日的日期
        self._dates: Dict[str, List[str]] = {}
        # theme key -> 最近一次的 signal
        self._signal: Dict[str, str] = {}
        # 个股名 -> 累积分
        self._ticker_score: Dict[str, float] = {}
        # 个股名 -> 出现过的题材
        self._ticker_theme: Dict[str, set] = {}
        self._build()

    def _build(self) -> None:
        last = len(self.rows) - 1
        for index, row in enumerate(self.rows):
            ago = last - index
            decay = DECAY**ago
            day = str(row.get("date") or "")
            for bucket, items in (row.get("model") or {}).items():
                weight = WEIGHTS.get(bucket)
                if weight is None:
                    continue
                for item in items or []:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("theme") or "").strip()
                    key = _norm(name)
                    if not key:
                        continue
                    self._label.setdefault(key, name)
                    self._score[key] = self._score.get(key, 0.0) + decay * weight
                    self._buckets.setdefault(key, []).append(bucket)
                    self._dates.setdefault(key, []).append(day)
                    signal = str(item.get("signal") or "").strip()
                    if signal:
                        self._signal[key] = signal
                    for stock in item.get("stocks") or []:
                        if not isinstance(stock, dict):
                            continue
                        ticker = str(stock.get("name") or "").strip()
                        if not ticker:
                            continue
                        self._ticker_score[ticker] = (
                            self._ticker_score.get(ticker, 0.0) + decay * weight
                        )
                        self._ticker_theme.setdefault(ticker, set()).add(key)
        logger.warning(
            "Focus window: %d 个交易日（%s..%s），%d 个题材，%d 只个股",
            len(self.rows),
            self.days[0] if self.days else "-",
            self.days[-1] if self.days else "-",
            len(self._score),
            len(self._ticker_score),
        )

    def _lookup(self, *names: Any) -> Optional[str]:
        """先精确命中，再双向包含；返回 window 里的 key。"""
        for name in names:
            key = _norm(name)
            if key and key in self._score:
                return key
        for name in names:
            key = _norm(name)
            if len(key) < MIN_KEY:
                continue
            for candidate in self._score:
                if len(candidate) < MIN_KEY:
                    continue
                if key in candidate or candidate in key:
                    return candidate
        return None

    def annotate(self, theme: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """把窗口里的强度、档位轨迹与历史点名的票挂到一条题材上。"""
        if not self.available:
            return None
        mainline = theme.get("mainline") or {}
        line = mainline.get("line") if isinstance(mainline, dict) else ""
        key = self._lookup(theme.get("name"), line)
        if key is None:
            theme["focus_score"] = 0.0
            return None
        buckets = self._buckets.get(key) or []
        dates = self._dates.get(key) or []
        # 连续天数：从最近一天往前数，档位未断。
        streak = 0
        for bucket in reversed(buckets):
            if bucket in WEIGHTS:
                streak += 1
            else:
                break
        theme["focus_score"] = round(self._score.get(key, 0.0), 3)
        theme["focus_role"] = buckets[-1] if buckets else ""
        theme["focus_streak"] = streak
        theme["focus_days"] = len(dates)
        theme["focus_last"] = dates[-1] if dates else ""
        theme["focus_signal"] = self._signal.get(key, "")
        theme["focus_key"] = self._label.get(key, "")
        # 这条线历史点过名的票，按各自分数降序。
        stocks = [
            {"name": name, "score": round(score, 3)}
            for name, score in self._ticker_score.items()
            if key in self._ticker_theme.get(name, set())
        ]
        stocks.sort(key=lambda s: -s["score"])
        theme["focus_stocks"] = stocks
        return theme

    def annotate_all(self, item: Any) -> None:
        """给一条新闻下的所有题材挂窗口数据。"""
        if not self.available:
            return
        for theme in (getattr(item, "metadata", None) or {}).get("ashare_themes") or []:
            try:
                self.annotate(theme)
            except Exception as exc:  # noqa: BLE001 - 标注失败不该毁掉整条新闻
                logger.warning("Focus annotate failed for %r: %s", theme.get("name"), exc)
