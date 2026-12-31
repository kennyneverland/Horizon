"""What the evening brief has been calling for, over the last ten trading days.

The morning digest runs before the open and has no tape of its own. The evening
brief has already judged the previous session and filed its four buckets to
``data/focus_ledger``; this module reads that window back and turns it into a
**stock pool**: names the brief has called 主攻 / 主线低位补涨 / 蓄势 / 活跃,
with how often and how recently.

Two things happen to that pool before the morning can use it.

**Ranking.** Base weight follows the bucket (主攻 1.2, 补涨 and 蓄势 1.0, 活跃
0.4). A name that showed up twice or more gets a repeat multiplier — 补涨 ×2.2 >
主攻 ×1.6 > 蓄势 ×1.3 — because being called the same thing on several days is
the strongest evidence the brief has. Sorting is lexicographic on tier first, so
a 补涨×2 from five days ago still outranks today's single 主攻: a single score
with decay would quietly invert the order the tier is meant to guarantee.

**Filtering.** Each bucket carries its own risk filter, and the evening brief
uses the *same* thresholds on its own close (see ``docs/risk-filters.md``):

    主攻    不筛
    补涨    未涨停 + from_high60 ≤ −5% + gain60 ≤ +100%
    蓄势    未涨停 + gain60 ≤ +30% + from_high60 ≤ −10%
    活跃    不筛
    监管名单 硬删除，四档全删

The morning runs at 09:45 and may only use the **previous close**, so it asks
``price_stage`` for each pool name and applies the same numbers to that close.
A name that fails is dropped from the pool — not demoted.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .theme_key import unescape_markdown_label

logger = logging.getLogger(__name__)

# 交易日窗口，不是自然日：ledger 每个交易日一行。
WINDOW_DAYS = 10
# 三天前的权重 0.51，一周前 0.21，十天前 0.13：一周没再出现的线自然沉底。
DECAY = 0.8
# 基础权重：主攻加权，补涨与蓄势平权，活跃降权。
BASE_WEIGHT = {"主攻": 1.2, "补涨": 1.0, "蓄势": 1.0, "活跃": 0.4}
# 题材强度按档位算一次：主线与潜伏同权，活跃半权（与个股权重的口径分开）。
THEME_WEIGHT = {"主线": 1.0, "潜伏": 1.0, "蓄势": 1.0, "活跃": 0.4}
# 重复出现加成，只取命中的最高一档，不叠乘：补涨×2 > 主攻×2 > 蓄势×2。
REPEAT_COEF = {"补涨": 2.2, "主攻": 1.6, "蓄势": 1.3}
# 出现两次及以上才进入高层级，数字越大排序越前。活跃不参与。
TIER = {"补涨": 4, "主攻": 3, "蓄势": 2}
REPEAT_MIN = 2
# 风险筛子：晚报与早报共用这一组数，改这里就是两边一起改。
BUCHANG_HIGH = -5.0
BUCHANG_GAIN = 100.0
XUSHI_GAIN = 30.0
# 蓄势的语义是「回踩后待启动」，已创 60 日新高的是突破位，不是蓄势。
# 2026-12-08 审计：百济神州、西麦食品、乔治白三只全部距 60 日高 0.0%，
# 却都挂在「蓄势」下。与早报 prompt 里「距 60 日高不足 3% 不许写蓄势」同一个阈值。
# 2026-12-08 用户拍定用 -10%，比审计建议的 -5% 至 -15% 下沿更严。
# 蓄势的语义是「回踩后待启动」，距 60 日高不足 10% 的已经贴在高位，
# 不是蓄势。早报 prompt 里那条「距高不足 3% 不许写蓄势」是文案层的兜底，
# 管的不只是本池，两者不是同一个阈值，不要合并。
XUSHI_HIGH = -10.0
# 短于两个字的名字不做包含匹配，「芯片」会命中「芯片设计」是想要的，
# 但「AI」会命中一切，所以设下限。
MIN_KEY = 2


def _norm(text: Any) -> str:
    """去括号内容、空白与「概念／板块」后缀：机器人概念与机器人是同一件事。"""
    raw = re.sub(r"[（(][^）)]*[）)]", "", unescape_markdown_label(text))
    raw = re.sub(r"\s+", "", raw)
    return re.sub(r"(概念|板块|指数)$", "", raw)


def _pct(value: Any) -> Optional[float]:
    """``"+85.0%"`` → ``85.0``；空串或解析不了返回 None（未知，不是 0）。"""
    text = str(value or "").strip().rstrip("%")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _ticker_key(name: Any) -> str:
    """去掉全部空白：台账里的「苏 泊 尔」与名单里的「苏泊尔」是同一只。"""
    return re.sub(r"\s+", "", str(name or ""))


def _category(bucket: str, role: str) -> str:
    """台账的档位与 role 映射到四类之一。老行 role 为空，按主攻记。"""
    if bucket == "主线":
        return "补涨" if role == "补涨" else "主攻"
    if bucket in ("潜伏", "蓄势"):
        return "蓄势"
    return "活跃"


def _ledger_dir() -> Path:
    return Path(os.environ.get("HORIZON_LEDGER_DIR") or "data/focus_ledger")


def _snapshot_path() -> Path:
    return Path(os.environ.get("HORIZON_SNAPSHOT") or "data/mainline_snapshot.json")


def load_overheat() -> Dict[str, List[str]]:
    """lianban 标过过热的线，``{线名: [MM-DD]}``。读不到就当没有。"""
    try:
        doc = json.loads(_snapshot_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    raw = doc.get("overheat") if isinstance(doc, dict) else None
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, List[str]] = {}
    for line, days in raw.items():
        if isinstance(days, list) and days:
            out[str(line)] = [str(d) for d in days]
    return out


def recent_risk_names(days: int = WINDOW_DAYS) -> set:
    """窗口内出现过的监管异动名单（去空白后的票名）。读不到就是空集。"""
    out: set = set()
    for row in load_window(days):
        for item in row.get("risk") or []:
            if isinstance(item, dict):
                key = _ticker_key(item.get("name"))
                if key:
                    out.add(key)
    return out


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
    """Ten trading days of the evening brief, read back as a ranked stock pool."""

    def __init__(self, days: int = WINDOW_DAYS) -> None:
        self.rows = load_window(days)
        self.available = bool(self.rows)
        self.days = [str(r.get("date") or "") for r in self.rows]
        # 过热：只认最近 2 个交易日，与 theme_weight.OVERHEAT_WINDOW 同口径。
        # 台账日期是 YYYY-MM-DD，矩阵的 overheat 是 MM-DD，取后 5 位比。
        recent = {d[-5:] for d in self.days[-2:] if len(d) >= 5}
        self._hot = {
            line: [d for d in days if d in recent]
            for line, days in load_overheat().items()
        }
        self._hot = {k: v for k, v in self._hot.items() if v}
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
        # 个股名 -> 窗口累积分
        self._ticker_score: Dict[str, float] = {}
        # 个股名 -> 出现过的题材
        self._ticker_theme: Dict[str, set] = {}
        # 个股名 -> 四类各出现几次
        self._count: Dict[str, Dict[str, int]] = {}
        # 个股名 -> 最近一次出现时的档位／role／位置／日期
        self._last: Dict[str, Dict[str, Any]] = {}
        # 个股名 -> price_stage 返回的前收位置（早报侧刷新后才有）
        self._stage: Dict[str, Dict[str, Any]] = {}
        # 窗口内出现过的监管异动名单（交易所已点名）：硬删除
        self._risk: set = set()
        # theme key -> 强度排名（1 为最强）
        self._rank: Dict[str, int] = {}
        self._build()

    # ---------- 建池 ----------

    def _build(self) -> None:
        last = len(self.rows) - 1
        for index, row in enumerate(self.rows):
            ago = last - index
            decay = DECAY**ago
            day = str(row.get("date") or "")
            for item in row.get("risk") or []:
                if isinstance(item, dict):
                    risk_key = _ticker_key(item.get("name"))
                    if risk_key:
                        self._risk.add(risk_key)
            for bucket, items in (row.get("model") or {}).items():
                # 台账档位是「主线／活跃／潜伏」，个股按四类算权重，题材按档位算一次。
                if bucket not in THEME_WEIGHT:
                    continue
                for item in items or []:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("theme") or "").strip()
                    key = _norm(name)
                    if not key:
                        continue
                    self._label.setdefault(key, name)
                    self._score[key] = (
                        self._score.get(key, 0.0) + decay * THEME_WEIGHT[bucket]
                    )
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
                        role = str(stock.get("role") or "").strip()
                        cat = _category(bucket, role)
                        weight = BASE_WEIGHT.get(cat, 1.0)
                        self._ticker_score[ticker] = (
                            self._ticker_score.get(ticker, 0.0) + decay * weight
                        )
                        self._ticker_theme.setdefault(ticker, set()).add(key)
                        counts = self._count.setdefault(ticker, {})
                        counts[cat] = counts.get(cat, 0) + 1
                        self._last[ticker] = {
                            "bucket": bucket,
                            "role": role,
                            "category": cat,
                            "gain60": str(stock.get("gain60") or ""),
                            "from_high60": str(stock.get("from_high60") or ""),
                            "date": day,
                        }
        logger.warning(
            "Focus window: %d 个交易日（%s..%s），%d 个题材，%d 只个股，名单 %d 只",
            len(self.rows),
            self.days[0] if self.days else "-",
            self.days[-1] if self.days else "-",
            len(self._score),
            len(self._count),
            len(self._risk),
        )
        # 强度排名：分数本身对读者是黑盒，排名是相对位置，不需要阈值也能读。
        ranked = sorted(self._score.items(), key=lambda kv: -kv[1])
        self._rank = {k: i + 1 for i, (k, _v) in enumerate(ranked)}

    # ---------- 排序 ----------

    def _primary(self, name: str) -> tuple:
        """主类别与层级：层级最高者优先，同层级看次数，再看最近日期。"""
        counts = self._count.get(name) or {}
        last = self._last.get(name) or {}
        best = ("活跃", 0, 0, "")
        for cat, count in counts.items():
            tier = TIER.get(cat, 0) if count >= REPEAT_MIN else 0
            candidate = (cat, tier, count, str(last.get("date") or ""))
            if (candidate[1], candidate[2], candidate[3]) > (best[1], best[2], best[3]):
                best = candidate
        return best[0], best[1], best[2]

    def weight(self, name: str) -> float:
        """加权分 = 基础权重 × 重复加成。台账票的排序主键就是它。"""
        cat, _, count = self._primary(name)
        base = BASE_WEIGHT.get(cat, 0.4)
        coef = REPEAT_COEF.get(cat, 1.0) if count >= REPEAT_MIN else 1.0
        return round(base * coef, 3)

    def _sort_key(self, name: str) -> tuple:
        """四档权重优先，其余字段只做同权重内的次序。

        权重 = 基础权重（主攻 1.2／补涨 1.0／蓄势 1.0／活跃 0.4）× 重复加成，
        所以补涨×2.2 会压过主攻×1.6。早报要求「台账票按四档权重排序」，
        以前这里按 -tier 排，权重只进展示列，排序跟权重无关。
        """
        cat, tier, count = self._primary(name)
        last = self._last.get(name) or {}
        return (
            -self.weight(name),
            -tier,
            -count,
            "".join(chr(0x10FFFF - ord(c)) for c in str(last.get("date") or "")),
            -self._ticker_score.get(name, 0.0),
            name,
        )

    # ---------- 风险筛子 ----------

    def stage_of(self, name: str) -> Dict[str, Any]:
        """这只票的前收位置：优先用早报刷新过的，没有就退回台账记的值。"""
        hit = self._stage.get(name)
        if hit and not hit.get("short_history"):
            return hit
        last = self._last.get(name) or {}
        return {
            "gain60_num": _pct(last.get("gain60")),
            "from_high_num": _pct(last.get("from_high60")),
            "limit_up": None,
        }

    def is_risky(self, name: str) -> bool:
        """是否在监管异动名单里（交易所已点名）。

        早报的题材成分股也要走这一道：名单上的票刚被点名，第二天还挂进某个
        题材的成员列表，等于把风险标的当机会。四档筛子用的是同一个名单。
        """
        return _ticker_key(name) in self._risk

    def needs_stage(self, name: str) -> bool:
        """这只票的位置数据会不会被用到：只有补涨与蓄势看位置。

        主攻与活跃不筛位置，取来也是白花一次 HTTP——池子里一百多只票，早报
        本来就要跑四十多分钟，不能在这里再添两分钟。
        """
        cat, _, _ = self._primary(name)
        return cat in ("补涨", "蓄势")

    def drop_reason(self, name: str) -> Optional[str]:
        """返回剔除原因；空表示留下。监管名单先于一切。"""
        if _ticker_key(name) in self._risk:
            return "在监管异动名单"
        cat, _, _ = self._primary(name)
        if cat in ("主攻", "活跃"):
            return None
        st = self.stage_of(name)
        gain = st.get("gain60_num")
        high = st.get("from_high_num")
        limit_up = st.get("limit_up")
        if cat == "补涨":
            if limit_up:
                return "补涨但前一日已涨停"
            if high is not None and high > BUCHANG_HIGH:
                return "补涨但已贴高"
            if gain is not None and gain > BUCHANG_GAIN:
                return "补涨但60日涨幅过大"
            return None
        if limit_up:
            return "蓄势但前一日已涨停"
        if high is not None and high > XUSHI_HIGH:
            return "蓄势但已贴 60 日高"
        if gain is not None and gain > XUSHI_GAIN:
            return "蓄势但涨幅已大"
        return None

    def apply_stage(self, fetch: Callable[[str], Optional[Dict[str, Any]]]) -> Dict[str, int]:
        """早报侧：给池内每只票取前收位置，返回（取到、未取到）计数。

        ``fetch`` 收名字、返回 ``price_stage.stage()`` 的第一个返回值；取不到返回
        None，此时该票保留台账里的旧值，不因为取数失败就被误删。
        """
        ok = miss = skipped = 0
        missed: list[str] = []
        for name in self._count:
            if not self.needs_stage(name):
                skipped += 1
                continue
            hit = fetch(name)
            if hit and not hit.get("short_history"):
                self._stage[name] = hit
                ok += 1
            else:
                miss += 1
                last_date = str((self._last.get(name) or {}).get("date") or "?")
                missed.append(f"{name}({last_date})")
        if miss:
            logger.warning(
                "Focus stage: %d 只取到前收位置，%d 只沿用台账旧值：%s",
                ok,
                miss,
                "、".join(missed),
            )
        if skipped:
            logger.warning("Focus stage: 跳过 %d 只不筛位置的票（主攻／活跃）", skipped)
        return {"ok": ok, "miss": miss, "skipped": skipped}

    # ---------- 对外 ----------

    @property
    def pool(self) -> List[Dict[str, Any]]:
        """排序后的个股池。被筛掉的票也在里面，带 ``drop`` 原因。"""
        out = []
        for name in self._count:
            cat, tier, count = self._primary(name)
            last = self._last.get(name) or {}
            st = self.stage_of(name)
            out.append(
                {
                    "name": name,
                    "category": cat,
                    "tier": tier,
                    "count": count,
                    "counts": dict(self._count.get(name) or {}),
                    "weight": self.weight(name),
                    "score": round(self._ticker_score.get(name, 0.0), 3),
                    "last_date": last.get("date") or "",
                    "gain60": last.get("gain60") or "",
                    "from_high60": last.get("from_high60") or "",
                    "limit_up": st.get("limit_up"),
                    "drop": self.drop_reason(name),
                }
            )
        out.sort(key=lambda s: self._sort_key(s["name"]))
        return out

    def annotate(self, theme: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """把窗口里的强度、档位轨迹与该题材点过名的票挂上去。

        题材名没进窗口时会用主线名兜底命中，``focus_via`` 记下来源供渲染区分。
        """
        if not self.available:
            return None
        mainline = theme.get("mainline") or {}
        line = mainline.get("line") if isinstance(mainline, dict) else ""
        key, via = self._lookup_sourced(theme.get("name"), line)
        if key is None:
            theme["focus_score"] = 0.0
            theme["focus_via"] = ""
            return None
        buckets = self._buckets.get(key) or []
        dates = self._dates.get(key) or []
        streak = 0
        for bucket in reversed(buckets):
            # 连续被点名的天数：主线是最强档，必须计入。
            # 旧写法用 BASE_WEIGHT（主攻/补涨/蓄势/活跃）判定，而档位取值是
            # 主线/活跃/潜伏，主线落在表外反而打断计数。
            if bucket in THEME_WEIGHT:
                streak += 1
            else:
                break
        theme["focus_score"] = round(self._score.get(key, 0.0), 3)
        # 满分随可用交易日变化：窗口不足 10 天时分母不能写死 4.46，
        # 否则读者会把一个满分当成低分。
        theme["focus_window"] = len(self.rows)
        theme["focus_rank"] = self._rank.get(key, 0)
        theme["focus_total"] = len(self._score)
        theme["focus_full"] = round(
            sum(DECAY ** k for k in range(len(self.rows))), 2
        )
        theme["focus_role"] = buckets[-1] if buckets else ""
        theme["focus_streak"] = streak
        theme["focus_days"] = len(dates)
        theme["focus_last"] = dates[-1] if dates else ""
        theme["focus_signal"] = self._signal.get(key, "")
        theme["focus_key"] = self._label.get(key, "")
        theme["focus_via"] = via
        # 过热的线：盘面极强但已充分交易。标出来是提示追高风险，
        # 不是要把它从共振里拿掉。按主线名查，拿不到才用展示名兜底。
        hot_days = self._hot.get(line or self._label.get(key, "")) or []
        theme["focus_hot"] = bool(hot_days)
        theme["focus_hot_day"] = hot_days[-1] if hot_days else ""
        stocks = []
        dropped = []
        for name in [n for n in self._count if key in self._ticker_theme.get(n, set())]:
            why = self.drop_reason(name)
            if why:
                dropped.append({"name": name, "why": why})
                continue
            cat, tier, count = self._primary(name)
            last = self._last.get(name) or {}
            stocks.append(
                {
                    "name": name,
                    "category": cat,
                    "tier": tier,
                    "count": count,
                    "weight": self.weight(name),
                    "score": round(self._ticker_score.get(name, 0.0), 3),
                    "rank_score": self.weight(name),
                    "bucket": last.get("bucket") or "",
                    "role": last.get("role") or "",
                    "gain60": last.get("gain60") or "",
                    "from_high60": last.get("from_high60") or "",
                    "why": "",
                }
            )
        stocks.sort(key=lambda s: self._sort_key(s["name"]))
        theme["focus_stocks"] = stocks
        theme["focus_excluded"] = len(dropped)
        theme["focus_dropped"] = dropped
        return theme

    def _lookup_sourced(self, *names: Any) -> Tuple[Optional[str], str]:
        """先精确命中，再双向包含；返回 window 里的 key 与命中来源。

        ``via`` 标记这组数字是题材名自己命中（``"theme"``）还是主线名兜底
        命中（``"line"``）。兜底是台账票（``focus_stocks``）的来源通道，
        不能删；挂同一条主线的多个题材会拿到同一组强度，渲染层靠 ``via``
        把它标成主线口径，免得几个题材各自「发酵」出同一组数字。
        """
        for index, name in enumerate(names):
            key = _norm(name)
            if key and key in self._score:
                return key, "theme" if index == 0 else "line"
        for index, name in enumerate(names):
            key = _norm(name)
            if len(key) < MIN_KEY:
                continue
            for candidate in self._score:
                if len(candidate) < MIN_KEY:
                    continue
                if key in candidate or candidate in key:
                    return candidate, "theme" if index == 0 else "line"
        return None, ""

    def annotate_all(self, item: Any) -> None:
        """给一条新闻下的所有题材挂窗口数据。"""
        if not self.available:
            return
        for theme in (getattr(item, "metadata", None) or {}).get("ashare_themes") or []:
            try:
                self.annotate(theme)
            except Exception as exc:  # noqa: BLE001 - 标注失败不该毁掉整条新闻
                logger.warning("Focus annotate failed for %r: %s", theme.get("name"), exc)
