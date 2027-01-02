"""Per-item scoring trace: what the threshold saw, and what it dropped.

The digest keeps only the items that clear their profile's score threshold; the
rest are discarded without a record. A run that selects 25 of 392 therefore
leaves no evidence about the 367 that did not, and every later question about
the scorer — is the line too high, was this one killed by mistake — has to be
answered from memory or not at all.

This module writes that evidence once per run to ``data/analysis/YYYYMMDD.jsonl``:
one JSON object per analysed item, carrying the score the threshold actually
compared, the threshold itself, whether the item cleared it, and the A-share
themes the item maps to. The theme field is the second opinion that makes the
file useful — an item scoring under the line that still lands on a theme has the
shape of a wrongful drop, and that shape is invisible in a score alone.

Nothing here feeds back into selection. The file is written after the scores are
final and is never read by the run.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .tradability import CAP as TRADABILITY_CAP
from .tradability import applies_to as tradability_applies
from .tradability import capped_score

logger = logging.getLogger(__name__)

# 北京时间。这个文件按「哪一天的早报」命名，不是按 UTC 日期。
CST = timezone(timedelta(hours=8))

_DAY_FILE_RE = re.compile(r"^(\d{8})\.jsonl$")


def _analysis_of(item: Any) -> Any:
    processing = getattr(item, "processing", None)
    return getattr(processing, "analysis", None) if processing else None


def _tradability_of(item: Any) -> Optional[int]:
    """模型给的 0/1/2，没给就是 ``None``。落盘要原样记，不能补 0。"""
    return getattr(_analysis_of(item), "tradability", None)


def _tradability_strict_of(item: Any) -> Optional[int]:
    """严格观察口径的 0/1/2，只落盘，不参与判定。"""
    return getattr(_analysis_of(item), "tradability_strict", None)


def _evidence_of(item: Any) -> Optional[str]:
    """hard / planned / rumor。"""
    return getattr(_analysis_of(item), "evidence", None)


def _tags_of(item: Any) -> List[str]:
    """模型自己写的关键词。与 theme_names 分开：那个是对上题材表的。"""
    tags = getattr(_analysis_of(item), "tags", None)
    return [str(tag) for tag in tags] if tags else []


def _threshold_of(settings: Any) -> Optional[float]:
    """The configured cutoff for one profile, from a model or a plain dict."""
    if settings is None:
        return None
    value = getattr(settings, "threshold", None)
    if value is None and isinstance(settings, dict):
        value = settings.get("threshold")
    return value


def _profile_of(item: Any, default: str) -> str:
    """The profile this item was classified into."""
    processing = getattr(item, "processing", None)
    classification = getattr(processing, "classification", None) if processing else None
    profile = getattr(classification, "profile", None) if classification else None
    if profile:
        return str(profile)
    raw = getattr(item, "profile", None)
    return str(raw) if isinstance(raw, str) and raw else default


def _score_of(item: Any) -> Optional[float]:
    """The final score, after any theme weighting or unmatched penalty."""
    processing = getattr(item, "processing", None)
    analysis = getattr(processing, "analysis", None) if processing else None
    return getattr(analysis, "score", None) if analysis else None


def _raw_score_of(item: Any) -> Optional[float]:
    """加权之前的分。

    ``_score_of`` 返回的是榜单排序用的最终分，里面已经加上了题材加权、
    减掉了落标扣分。回查命中率要用这个：否则“过热线上的新闻没加权”
    会被算成“新闻本身弱”。落标扣分不还原：它是真实降分，不是排序手段。
    """
    processing = getattr(item, "processing", None)
    analysis = getattr(processing, "analysis", None) if processing else None
    if not analysis:
        return None
    score = getattr(analysis, "score", None)
    if score is None:
        return None
    lift = getattr(analysis, "theme_lift", 0.0) or 0.0
    try:
        return round(float(score) - float(lift), 4)
    except (TypeError, ValueError):
        return None


def _penalty_of(item: Any) -> float:
    """落标扣掉的分数。阈值判定要把它加回去，否则统计的是被扣过的分。"""
    processing = getattr(item, "processing", None)
    analysis = getattr(processing, "analysis", None) if processing else None
    value = getattr(analysis, "landing_penalty", 0.0) if analysis else 0.0
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _source_label(item: Any) -> str:
    """``source_type/sub-source``, matching the digest's own breakdown labels."""
    source_type = getattr(item, "source_type", "")
    source_type = getattr(source_type, "value", source_type)
    metadata = getattr(item, "metadata", None) or {}
    sub = ""
    if isinstance(metadata, dict):
        sub = str(metadata.get("source_name") or metadata.get("gn_query") or "")
    return f"{source_type}/{sub}" if sub else str(source_type)


def _theme_matcher():
    """A callable returning the A-share themes one item can be mapped to.

    Returns ``None`` when the theme index is unavailable, so a missing index
    degrades the record rather than the run. The lookup mirrors what the digest
    already does for china-market: match the text, then put the matches through
    the conduction gate so a theme survives only when it reaches an A-share leg.
    """
    try:
        from .ashare_themes import ThemeIndex, matching_text
        from .conduction import conduction_filter
    except Exception as exc:  # noqa: BLE001 - optional diagnostics
        logger.warning("Analysis log: theme modules unavailable (%s)", exc)
        return None
    try:
        index = ThemeIndex()
    except Exception as exc:  # noqa: BLE001 - optional diagnostics
        logger.warning("Analysis log: theme index failed (%s)", exc)
        return None
    if not getattr(index, "available", False):
        logger.warning("Analysis log: theme index not available")
        return None

    def lookup(item: Any) -> List[str]:
        try:
            text = matching_text(item)
            themes = index.match(text)
            if not themes:
                return []
            gated = conduction_filter(
                [dict(theme) for theme in themes], text, str(getattr(item, "id", ""))
            )
            return [str(theme["name"]) for theme in gated]
        except Exception:  # noqa: BLE001 - one bad item must not stop the file
            return []

    return lookup


def _prune(out_dir: Path, keep_days: Optional[int], today: str) -> None:
    """Drop trace files older than ``keep_days``, leaving anything unrecognised."""
    if not keep_days or keep_days <= 0:
        return
    try:
        cutoff = datetime.strptime(today, "%Y%m%d") - timedelta(days=keep_days)
    except ValueError:
        return
    for path in out_dir.iterdir():
        match = _DAY_FILE_RE.match(path.name)
        if not match:
            continue
        try:
            if datetime.strptime(match.group(1), "%Y%m%d") < cutoff:
                path.unlink()
        except (ValueError, OSError):
            continue


def write_analysis_log(
    items: Iterable[Any],
    profile_settings: Dict[str, Any],
    out_dir: Path,
    *,
    default_profile: str = "unclassified",
    today: Optional[str] = None,
    # 原先 30 天：一个月够看「阈值是不是定高了」。但新闻质量要等市场走完
    # D+1/D+3 才核得动，一条新闻的题材判断对不对往往一个季度才看得出，30 天
    # 连一次完整复盘都不够。改成一年：按 591 条/天、约 290 KB/天算，约 70 MB/年。
    keep_days: Optional[int] = 365,
    tradability_gate: bool = True,
    console: Any = None,
) -> Optional[Path]:
    """Write one JSON line per analysed item, and return the file's path.

    ``passed`` repeats the threshold comparison the digest makes, so the file can
    be read without re-deriving it; ``themes`` is the independent signal that
    separates a genuinely weak item from one the score cut by mistake.
    """
    items = list(items)
    if not items:
        return None
    # 北京日期，不是 UTC。早报 01:00 起跑时 UTC 还停在前一天 17:00，按 UTC
    # 取名会把 12-01 那份写成 20261130.jsonl，跨日核对时对不上，评估窗口
    # 也会整体错一天。
    day = today or datetime.now(CST).strftime("%Y%m%d")
    lookup = _theme_matcher()

    lines: List[str] = []
    passed = 0
    themed = 0
    # evidence=rumor 目前只记录、不拦截。先数一周有多少条进了正文，
    # 再决定要不要给它也加封顶——没有这个数，讨论只能靠感觉。
    rumor_passed = 0
    gated_count = 0
    # 被拦条目与代码侧题材匹配交叉记录。themes 来自 ThemeIndex 词法匹配 +
    # 传导闸门，是代码判断；tradability 是模型判断，两者来源不同，可以对照。
    # 但两者都在回答「能不能落到 A 股」，语义并不独立：T 高只说明两份判断
    # 打架，不说明闸门拦错——也可能题材匹配过宽。谁对由次日盘面判。
    #   gated_themed：被拦条目里落上题材的条数，是矛盾计数，不是误杀计数。
    #   gated_high：原始分不低于 8 的条数。高分被拦不等于误杀——美联储加息
    #     这类给 9 分、判 0 都合理；要看的是其中有没有明确 A 股主体。
    gated_themed = 0
    gated_high = 0
    strict_zero = 0
    strict_seen = 0
    # tradability 缺失计数：模型不产出这个字段时，闸门条件永远不成立，
    # 汇总行会一直显示「拦掉 0」——看起来像闸门宽松，实际是没生效。
    trad_missing = 0
    # 应判板块条数（当前仅中国股市）：缺失率分母应是它，不是全样本。
    trad_eligible = 0
    for item in items:
        profile = _profile_of(item, default_profile)
        threshold = _threshold_of(profile_settings.get(profile))
        score = _score_of(item)
        penalty = _penalty_of(item)
        tradability = _tradability_of(item)
        tradability_strict = _tradability_strict_of(item)
        if tradability_applies(profile):
            trad_eligible += 1
        if tradability_strict is not None:
            strict_seen += 1
        if tradability_strict == 0:
            strict_zero += 1
        if tradability is None and tradability_applies(profile):
            trad_missing += 1
        # tradability = 0 的条目分数封顶 4.0，与 passes_profile_filter 同一口径。
        # 少了这一步，埋点会说「过线」、判定却说「没过」，复盘时两个数对不上。
        gated_now = bool(
            tradability_gate
            and tradability == 0
            and tradability_applies(profile)
        )
        if gated_now:
            gated_count += 1
        capped = capped_score(score, tradability) if gated_now else score
        # 与 passes_profile_filter 同一个口径：扣分只排序，不决定去留。
        restored = None if capped is None else capped + penalty
        cleared = restored is not None and (threshold is None or restored >= threshold)
        themes = lookup(item) if lookup else []
        if cleared:
            passed += 1
            if _evidence_of(item) == "rumor":
                rumor_passed += 1
        if themes:
            themed += 1
        if gated_now:
            if themes:
                gated_themed += 1
            if score is not None and score >= 8.0:
                gated_high += 1
        lines.append(
            json.dumps(
                {
                    "date": day,
                    "id": str(getattr(item, "id", "")),
                    "title": str(getattr(item, "title", "") or ""),
                    "url": str(getattr(item, "url", "") or ""),
                    "source": _source_label(item),
                    "profile": profile,
                    "score": score,
                    # 基线双记：闸门开着时，score_gated 是判定实际用的分，
                    # score 是闸门关掉时会用的分。两者并排，一周后不必重跑
                    # 就能算「闸门前后入选差异」，也不用为对照再等一个周期。
                    "score_gated": capped,
                    "gated": gated_now,
                    "penalty": penalty,
                    "threshold": threshold,
                    "passed": cleared,
                    # 淘汰原因要能复盘：tradability=0 是被闸门拦的，不是分低。
                    "tradability": tradability,
                    "tradability_strict": tradability_strict,
                    "evidence": _evidence_of(item),
                    "event_key": getattr(_analysis_of(item), "event_key", None),
                    "hot_theme_match": getattr(_analysis_of(item), "hot_theme_match", "") or "",
                    "hot_boost": getattr(_analysis_of(item), "hot_boost", 0.0) or 0.0,
                    "hot_boost_applied": getattr(_analysis_of(item), "hot_boost_applied", 0.0) or 0.0,
                    "hot_reason": getattr(_analysis_of(item), "hot_reason", "") or "",
                    "market_recap": bool(getattr(_analysis_of(item), "market_recap", False)),
                    "themes": themes,
                },
                ensure_ascii=False,
            )
        )

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{day}.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _prune(out_dir, keep_days, day)

    if console is not None:
        console.print(
            f"      评分埋点：{len(items)} 条 → {path.name}"
            f"（过线 {passed}，落题材 {themed}，其中 rumor 过线 {rumor_passed}，" 
            f"tradability 拦掉 {gated_count}，其中原分≥8 的 {gated_high} 条、"
            f"落题材的 {gated_themed} 条；G={gated_count} / H={gated_high} / "
            f"T={gated_themed}）\n"
        )
        if strict_seen:
            console.print(
                f"      严格观察：tradability_strict=0 共 {strict_zero} 条（只落盘，不参与拦截）\n"
            )
        # 全缺失要报成故障，不是报成 0 条被拦。
        if trad_missing:
            if trad_eligible and trad_missing == trad_eligible:
                console.print(
                    f"[yellow]      tradability 全部缺失（{trad_missing}/{trad_eligible} 条）："
                    f"模型未产出该字段，闸门未生效[/yellow]\n"
                )
            else:
                console.print(
                    f"      tradability 缺失 {trad_missing} 条"
                    f"（应判板块 {trad_missing}/{trad_eligible}，全样本 {len(items)} 条）\n"
                )
        # 失效板块每次都报：只打一次的 WARNING 第二天就沉进滚动日志了。
        weak = [
            pid
            for pid, settings in (profile_settings or {}).items()
            if tradability_applies(pid)
            and (_threshold_of(settings) or 99) <= TRADABILITY_CAP
        ]
        # 交叉校验只报数，不判误杀。两端退化才是信号失效：全部挂上题材
        # （匹配器把一切都挂上）或一条都没挂（题材表与被拦集合无交集）。
        # 3 是防单条样本的护栏，不是效果阈值；效果阈值等一周分布再定。
        if gated_count >= 3:
            # 被拦条目的挂题材率要和整体挂题材率并排看。整体本来就有一部分
            # 条目挂题材（12-12 是 86/564），被拦条目接近这个基线说明两份
            # 判断没有分歧；偏离才值得查。比例只报不判，阈值等一周分布。
            console.print(
                f"      交叉校验：被拦 {gated_count} 条里落题材 {gated_themed} 条"
                f"（{gated_themed / gated_count:.0%}），"
                f"整体 {themed}/{len(items)}（{themed / len(items):.0%}）\n"
            )
            if gated_themed == gated_count:
                console.print(
                    f"[yellow]      交叉校验失效：被拦 {gated_count} 条全部挂上了题材，"
                    f"题材匹配可能过宽[/yellow]\n"
                )
            elif gated_themed == 0:
                console.print(
                    f"[yellow]      交叉校验空转：被拦 {gated_count} 条都没挂上题材，"
                    f"题材表与被拦集合无交集[/yellow]\n"
                )
        if weak:
            console.print(
                f"[yellow]      tradability 闸门对 {', '.join(weak)} 无效："
                f"阈值不高于封顶 {TRADABILITY_CAP}[/yellow]\n"
            )
    return path
