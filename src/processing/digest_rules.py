"""Digest selection rules: cross-group dedup, slot balancing, tech nesting.

These rules used to be installed as runtime monkey patches from
``src/processing/compat_patches.py``. They are plain functions now:
``HorizonOrchestrator.filter_items`` calls ``filter_items_with_cross_group_dedup``
and passes its own threshold pass in as ``base_filter``;
``HorizonOrchestrator.apply_balanced_digest`` calls ``apply_digest_with_rules``
with ``base_balance``. ``DailySummarizer.generate_summary`` calls
``nest_tech_sections`` on the rendered markdown.

Why the rules live here and not inline in ``src/orchestrator.py``: that file is
46 KB and was above the write limit of the tooling used to edit this repository.
Keeping the split is a deliberate maintenance trade-off; if the orchestrator is
ever edited by hand, these functions can move into it unchanged.
"""

from __future__ import annotations

import inspect
import re

from typing import List, Optional
from urllib.parse import urlsplit

from .tradability import gated


def _url_dedup_key(item) -> Optional[str]:
    """同一篇文章的 URL 归一化键：忽略协议、尾斜杠和 Google News 的 oc 参数。"""
    raw = str(getattr(item, "url", "") or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
    except Exception:  # noqa: BLE001 - 非法 URL 退回原串
        return raw.lower()
    host = (parts.netloc or "").lower()
    path = (parts.path or "").rstrip("/")
    if not host:
        return raw.lower()
    if host.endswith("news.google.com"):
        return f"{host}{path}"
    return f"{host}{path}?{parts.query}" if parts.query else f"{host}{path}"


def _dedup_same_url(items, *, log: bool = False, orchestrator=None):
    """同一 URL 的稿子只留分最高的一条，不分板块。

    同一篇文章被两个板块同时选中时，AI 语义去重按「跨板块不互并」放过，
    页面会出现两条同一链接的稿子（12-21 早报 Kaifa 稿中文、英文两个译名
    各占一条）。URL 完全相同就是同一篇文章，与板块无关，先确定性去掉。
    """
    best = {}
    for idx, item in enumerate(items):
        key = _url_dedup_key(item)
        if not key:
            continue
        prev = best.get(key)
        if prev is None or _score_of(item) > _score_of(items[prev]):
            best[key] = idx
    keep_ids = {id(items[i]) for i in best.values()}
    kept = [
        item
        for item in items
        if _url_dedup_key(item) is None or id(item) in keep_ids
    ]
    removed = len(items) - len(kept)
    if log and removed and orchestrator is not None:
        orchestrator.console.print(
            f"   [dim]dedup(url): 同一链接去重 {removed} 条[/dim]\n"
        )
    return kept, removed

# The three technology groups read as one section with sub-headings rather than
# as three peers of 财经新闻 and 中国股市.
TECH_CHILD_IDS = ("tech-news", "ai-hardware", "ai-app")
TECH_PARENT_TITLE = {"zh": "科技新闻", "en": "Technology"}

# Sources whose single daily story must survive a crowded group. Gawin Research
# publishes one stock a day as three report variants in two languages, so after
# dedup it contributes one item; losing it means losing the whole source.
_PRIORITY_SOURCES = ("Gawin Research",)
# How much score a reserved slot may give up. A larger gap means the guaranteed
# item is materially weaker than what it displaces, and the slot is not taken.
_PRIORITY_TOLERANCE = 1.0

# Groups whose configured limit is also the hard ceiling during backlog fill.
# The reader is told "每组最多 N 条" for these, so a 5-item group must never
# render 7.
_NO_OVERFLOW_GROUPS = ("ai-hardware", "ai-app")

# Explicit overflow ceilings. 其他科技动态 is configured at 5 so the balancer
# fills other groups first, but may grow to 8 when backlog items are left over.
_OVERFLOW_CAP_OVERRIDE = {"tech-news": 8}

# 配额是上限，不是目标；但连着两天出现「财经要闻 2/8」「中国股市 6/10」，说明
# 上限变成了目标的反面——不是没有候选，是候选在别的环节被拿走了。兜底补到
# limit 为止，两个来源，按优先级：
#   1. 被跨组去重并进别组的同组条目（它们本身已过阈值，只是主题重复）；
#   2. 未过阈值、但距离阈值不超过这个余量的同组条目（典型是中国股市里落标被
#      扣 0.3 分、从 6.2 掉到 5.9 的那一批——扣分本意是排序，不该变成淘汰）。
# 余量给 0.5：再多就等于把阈值往下调，而阈值是用户定的口径。
SPARE_MARGIN = 0.5


_EVENT_KEY_BAD = {"", "-", "none", "null", "unknown", "n/a", "na", "无", "未知"}


def _event_key_of(item) -> str:
    """分析模型给出的事件键（主体+事件），规范化后为空表示模型未给出。"""
    analysis = item.processing.analysis if item.processing else None
    raw = getattr(analysis, "event_key", None) if analysis else None
    if not isinstance(raw, str):
        return ""
    key = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "-", raw.strip().lower()).strip("-")
    if key in _EVENT_KEY_BAD or len(key) < 3:
        return ""
    return key


def _collapse_same_event(orchestrator, items, *, log: bool = True):
    """同事件折叠（2026-12-27 优化 1：去重前置）。

    按 event_key 在选满配额之前先折叠同事件重复：跨板块同键只留最高分主稿；
    同板块最多留 1 主稿 + 1 条第二角度。没有 event_key 的条目原样保留，
    交给 AI 语义去重兜底。返回 (kept, dropped)，均按分数降序。
    """
    if not items:
        return list(items), []
    ordered = sorted(items, key=_score_of, reverse=True)
    default = getattr(getattr(orchestrator, "profiles", None), "default_profile", "auto")
    primary: dict = {}
    extra_used: set = set()
    kept = []
    dropped = []
    for item in ordered:
        key = _event_key_of(item)
        if not key:
            kept.append(item)
            continue
        profile_id = _profile_of(item, default)
        if key not in primary:
            primary[key] = profile_id
            kept.append(item)
            continue
        if profile_id == primary[key] and (key, profile_id) not in extra_used:
            extra_used.add((key, profile_id))
            kept.append(item)
            continue
        dropped.append(item)
    if dropped and log:
        orchestrator.console.print(
            f"      event_key 折叠 {len(dropped)} 条同事件重复"
            f"（跨板块只留主稿，同板块最多 1 主 + 1 角度）\n"
        )
    if dropped:
        try:
            from .dedup_trace import write_dedup_trace

            write_dedup_trace(
                "event_collapse",
                items=list(items),
                kept=kept,
                dropped=dropped,
                cross_profile=True,
                note="event_key 折叠（跨板块留主稿，同板块最多 1 主 + 1 角度）",
            )
        except Exception:  # noqa: BLE001 - 落盘失败不影响筛选
            pass
    return kept, dropped


def _score_of(item) -> float:
    analysis = item.processing.analysis if item.processing else None
    if analysis is None or analysis.score is None:
        return -1.0
    return float(analysis.score)


def _restored_score(item) -> float:
    """阈值判定用的分：落标扣分加回去。

    扣分只该影响排序（「让能落标的排在前面」），不该把 6.2 压成 5.9 再淘汰。
    这里与 ``HorizonOrchestrator.passes_profile_filter`` 用同一个口径，否则
    「过线的条目」和「补位候选」会按两套分算，补位补进来的是判定认为没过的。
    """
    analysis = item.processing.analysis if item.processing else None
    if analysis is None or analysis.score is None:
        return -1.0
    penalty = getattr(analysis, "landing_penalty", 0.0) or 0.0
    return float(analysis.score) + float(penalty)


def _profile_of(item, default: str) -> str:
    """Resolved profile id for an item, falling back to the configured default."""
    classification = item.processing.classification if item.processing else None
    profile_id = classification.profile if classification else None
    return profile_id if isinstance(profile_id, str) and profile_id else default


def _source_name(item) -> str:
    """Feed name an item came from, as the RSS scraper records it."""
    metadata = getattr(item, "metadata", None) or {}
    return str(metadata.get("feed_name") or metadata.get("source_name") or "")


def _count_by_profile(items, default: str) -> dict:
    counts: dict = {}
    for item in items:
        profile_id = _profile_of(item, default)
        counts[profile_id] = counts.get(profile_id, 0) + 1
    return counts


def _log_profile_pass_rate(orchestrator, before, after) -> None:
    """Print how many items each profile kept out of the ones it analysed.

    A group that renders 3/10 can be short of supply or short of items clearing
    its threshold, and the run log did not say which. This line separates them:
    ``3/41`` is a threshold problem, ``3/4`` is a supply problem.
    """
    default = orchestrator.profiles.default_profile
    analysed = _count_by_profile(before, default)
    kept = _count_by_profile(after, default)
    keys = sorted(set(analysed) | set(kept), key=lambda k: -analysed.get(k, 0))
    parts = [f"{key} {kept.get(key, 0)}/{analysed.get(key, 0)}" for key in keys]
    orchestrator.console.print(
        "      profile pass-rate (kept/analysed): " + ", ".join(parts)
    )


def _trim_for_dedup(orchestrator, candidates):
    """Keep only the per-group items that could still reach the digest.

    The balancer never publishes more than ``limit`` items from a group. The
    backlog fill may use ``limit + max(2, limit // 2)`` for 财经要闻 and 中国股市,
    an explicit 8 for 其他科技动态, and ``limit`` for the two AI groups; the
    margin kept here covers all of them, plus priority slots. Trimming before the
    AI pass keeps the pairwise comparison small: 80 candidates cost 24 minutes
    on 2026-11-17, and that grows faster than the item count.
    """
    groups = orchestrator.config.digest.category_groups
    budgets = {}
    for group_key, group in groups.items():
        if group.limit:
            budgets[group_key] = group.limit + max(5, group.limit // 2)
    if not budgets:
        return candidates

    kept = []
    taken: dict = {}
    for item in candidates:
        profile_id = _profile_of(item, orchestrator.profiles.default_profile)
        budget = budgets.get(profile_id)
        if budget is None:
            kept.append(item)
            continue
        used = taken.get(profile_id, 0)
        if used >= budget:
            continue
        taken[profile_id] = used + 1
        kept.append(item)

    if len(kept) < len(candidates):
        orchestrator.console.print(
            f"      dedup pool trimmed {len(candidates)} → {len(kept)} items "
            f"(每组保留 限额+5 名)\n"
        )

    # The reserved slot is checked after the balancer, but this trim runs before
    # it. A priority source that cleared the threshold yet ranked below the
    # group budget was dropped here and could never be reserved: on 2026-11-18
    # Gawin Research fetched 6 items, china-market kept 16 above threshold, and
    # none of them reached the digest. Keep its best item in the pool; it costs
    # one extra row in the dedup pass.
    kept_ids = {id(item) for item in kept}
    for name in _PRIORITY_SOURCES:
        best = None
        for item in candidates:
            if _source_name(item) != name or id(item) in kept_ids:
                continue
            if best is None or _score_of(item) > _score_of(best):
                best = item
        if best is None:
            continue
        kept.append(best)
        kept_ids.add(id(best))
        orchestrator.console.print(
            f"      priority source {name}: kept in the dedup pool "
            f"({_score_of(best):.1f}, outside the group budget)\n"
        )
    return kept


async def filter_items_with_cross_group_dedup(
    orchestrator,
    items,
    base_filter,
    *,
    threshold: Optional[float] = None,
    topic_dedup: bool = True,
    apply_balance: bool = True,
    log: bool = True,
):
    """Threshold and sort as before, then deduplicate across every profile.

    The original ran one AI dedup pass per profile bucket, which is why the same
    event could appear in five groups at once: no two copies shared a bucket.
    """
    base = await base_filter(
        items,
        threshold=threshold,
        topic_dedup=False,
        apply_balance=False,
        log=log,
    )
    deduped = base.items

    if log:
        _log_profile_pass_rate(orchestrator, items, deduped)

    # 同一 URL 的稿子不分板块只留一条；被去掉的不回补位池，免得又从后门回来。
    before_url_ids = {id(item) for item in deduped}
    if deduped:
        deduped, _url_removed = _dedup_same_url(
            deduped, log=log, orchestrator=orchestrator
        )
    url_removed_ids = before_url_ids - {id(item) for item in deduped}

    from ..orchestrator import BalancedDigestResult, FilteringPipelineResult

    removed = 0
    dropped: List = []
    event_dropped: List = []
    if topic_dedup and deduped:

        def _enabled(item) -> bool:
            profile_id = (
                item.processing.classification.profile
                if item.processing
                else orchestrator.profiles.default_profile
            )
            settings = orchestrator.config.processing.profile_settings.get(profile_id)
            return settings is None or settings.topic_dedup

        candidates = [item for item in deduped if _enabled(item)]
        untouched = [item for item in deduped if not _enabled(item)]
        candidates.sort(key=_score_of, reverse=True)
        # 2026-12-27 优化 1：同事件去重前置。先按模型给出的事件键折叠同事件重复，
        # 再进 AI 去重与配额选择；跨板块同事件只留最高分主稿，同板块最多 1 主 + 1 角度。
        pre_dedup_count = len(candidates)
        candidates, event_dropped = _collapse_same_event(
            orchestrator, candidates, log=log
        )
        # 候选为空时不要发起去重：既浪费一次 AI 调用，也会让「本组全部关闭
        # 去重」这种情况看起来像真的去重过一遍。
        if candidates:
            trimmed = _trim_for_dedup(orchestrator, candidates)
            merged = await orchestrator.merge_topic_duplicates(trimmed, log=log)
            removed = pre_dedup_count - len(merged)
            # 被 AI 去重并走的是同事件语义重复，不再回填（以前回填会把同事件又补回来）。
            kept_ids = {id(item) for item in merged}
            dropped = [item for item in trimmed if id(item) not in kept_ids]
            dropped.sort(key=_score_of, reverse=True)
            # 被 trim 掉、但事件键与保留条目不同的过线条目仍留在去重后的候选池，
            # 配额未满时按分数回填——以前它们在 trim 时就被丢掉，名额只能空着
            # （12-24 财经 22 条过线、只入 3 条）。
            merged_event_keys = {
                _event_key_of(item) for item in merged if _event_key_of(item)
            }
            trimmed_ids = {id(item) for item in trimmed}
            trimmed_out = [
                item
                for item in candidates
                if id(item) not in trimmed_ids
                and _event_key_of(item) not in merged_event_keys
            ]
            deduped = untouched + merged + trimmed_out
            deduped.sort(key=_score_of, reverse=True)

    if log and removed:
        orchestrator.console.print(
            f"{orchestrator.icons['cleanup']} Removed {removed} topic duplicates "
            f"→ {len(deduped)} unique items (cross-group)\n"
        )

    # 差一点没过阈值的同组条目：只在配额补不满时才用，见 SPARE_MARGIN。
    passed_ids = (
        {id(item) for item in deduped}
        | {id(item) for item in dropped}
        | {id(item) for item in event_dropped}
        | url_removed_ids
    )
    below: List = []
    for item in items:
        if id(item) in passed_ids:
            continue
        threshold = _threshold_of(orchestrator, item)
        if threshold is None:
            continue
        # tradability = 0 不参与补位：它不是「差一点没过阈值」，是「落不到任何
        # A 股标的」。少了这一条，配额空着时会把刚被闸门拦下的条目又补回来。
        if _tradability_gated(orchestrator, item):
            continue
        if _restored_score(item) >= threshold - SPARE_MARGIN:
            below.append(item)
    below.sort(key=_restored_score, reverse=True)

    balanced = (
        orchestrator.apply_balanced_digest(deduped, log=log)
        if apply_balance
        else BalancedDigestResult(items=deduped)
    )
    if apply_balance:
        # dropped 是同事件语义重复，不再回填；回填只从去重后的不同事件候选与
        # below 池取，且 _fill_group_quotas 会按事件键跳过同事件条目。
        balanced = _fill_group_quotas(
            orchestrator, balanced, deduped, [], below, log=log
        )
    # 事件级跨板块去重（审计 12-22 复发项）：上面那遵 AI 去重不跨板块，同一事件
    # （如一项芯片出口管制法案）会在 4 个板块各占一条。定稿前对最终选中的条目
    # 再过一次「只按事件」的去重，被并走的直接去掉、不回补：它的内容已并入主条。
    _cross_ok = "cross_profile" in inspect.signature(
        orchestrator.merge_topic_duplicates
    ).parameters
    if topic_dedup and _cross_ok and len(balanced.items) > 1:
        before_cross = list(balanced.items)
        final_items = await orchestrator.merge_topic_duplicates(
            before_cross, log=log, cross_profile=True
        )
        cross_removed = len(before_cross) - len(final_items)
        if cross_removed:
            counts: Dict[str, int] = {}
            for item in final_items:
                key = _group_key_for(orchestrator, item)
                counts[key] = counts.get(key, 0) + 1
            balanced = BalancedDigestResult(
                items=final_items,
                enabled=balanced.enabled,
                group_counts=counts,
                group_limits=balanced.group_limits,
                duplicate_categories=balanced.duplicate_categories,
            )
            # 2026-12-27 优化 1：跨板块去重后回填空出的名额（只补不同事件的条目；
            # 被跨板块并走的同事件条目排除在回填池外）。以前这里直接丢、不回补。
            if apply_balance:
                cross_removed_ids = {id(item) for item in before_cross} - {
                    id(item) for item in final_items
                }
                refill_pool = [
                    item for item in deduped if id(item) not in cross_removed_ids
                ]
                balanced = _fill_group_quotas(
                    orchestrator, balanced, refill_pool, [], below, log=log
                )
            if log:
                orchestrator.console.print(
                    f"{orchestrator.icons['cleanup']} Removed {cross_removed} cross-section "
                    f"event duplicates → {len(final_items)} items\n"
                )
    return FilteringPipelineResult(
        items=balanced.items,
        threshold_count=base.threshold_count,
        topic_dedup_count=len(deduped),
        topic_dedup_removed=removed,
        balanced_digest=balanced,
    )


def _group_key_for(orchestrator, item) -> str:
    """Digest group an item belongs to, using the configured category mapping."""
    digest = orchestrator.config.digest
    if digest.group_by == "profile":
        category = item.processing.classification.profile if item.processing else None
    else:
        category = (getattr(item, "metadata", None) or {}).get("category")
    if isinstance(category, str):
        for group_key, group in digest.category_groups.items():
            if category in group.categories:
                return group_key
    return digest.default_group


def _group_name(group, key: str) -> str:
    """Display name of a digest group, whether it is a model or a plain dict."""
    if group is None:
        return key
    name = getattr(group, "name", None)
    if name:
        return str(name)
    if isinstance(group, dict):
        return str(group.get("name") or key)
    return key


def _tradability_gated(orchestrator, item) -> bool:
    """这条是否被 tradability 闸门拦下（开关跟着 processing 配置走）。"""
    enabled = bool(getattr(orchestrator.config.processing, "tradability_gate", True))
    analysis = item.processing.analysis if item.processing else None
    profile_id = (
        item.processing.classification.profile if item.processing else None
    )
    return gated(analysis, enabled=enabled, profile_id=profile_id)


def _threshold_of(orchestrator, item) -> Optional[float]:
    """The profile's configured threshold, or ``None`` when it has none."""
    profile_id = (
        item.processing.classification.profile
        if item.processing
        else orchestrator.profiles.default_profile
    )
    settings = orchestrator.config.processing.profile_settings.get(profile_id)
    return settings.threshold if settings is not None else None


def _fill_group_quotas(
    orchestrator, result, pool, dropped, below, *, log: bool = True
):
    """把没选满的组补到它的 limit。

    ``pool`` 是去重后已过阈值的全部条目，``dropped`` 是被跨组去重并进别组的
    同组条目，``below`` 是差一点没过阈值的同组条目。三个来源依次取，每取一条
    就把该组计数加一，取到 limit 或来源用尽为止；总数不超过 ``digest.max_items``。

    去重本身是对的——同一条新闻不该在五个板块各出现一次——但它不该把某个板块
    饿死：财经要闻的 13 条候选里有 11 条因为主题和别的组重复被并走，balanced
    只看剩下 2 条，配额 8 就空着 6 个。这里补回去的是同组条目，不是拿别的组的
    东西填。
    """
    limits = dict(result.group_limits or {})
    if not limits:
        return result

    from ..orchestrator import BalancedDigestResult

    digest = orchestrator.config.digest
    max_items = getattr(digest, "max_items", None)
    counts = dict(result.group_counts or {})
    selected = list(result.items)
    chosen = {id(item) for item in selected}
    # 回填只补不同事件：已选条目的 event_key 集合，同键候选跳过。
    chosen_events = {_event_key_of(item) for item in selected if _event_key_of(item)}

    short = []
    for group_key, limit in limits.items():
        if not limit:
            continue
        need = limit - counts.get(group_key, 0)
        if need > 0:
            short.append((group_key, need))
    if not short:
        return result

    restored = {}
    for group_key, need in short:
        if max_items and len(selected) >= max_items:
            break
        before = counts.get(group_key, 0)
        for source in (pool, dropped, below):
            if need <= 0 or (max_items and len(selected) >= max_items):
                break
            for item in source:
                if need <= 0 or (max_items and len(selected) >= max_items):
                    break
                if id(item) in chosen:
                    continue
                if _group_key_for(orchestrator, item) != group_key:
                    continue
                event_key = _event_key_of(item)
                if event_key and event_key in chosen_events:
                    continue
                selected.append(item)
                chosen.add(id(item))
                if event_key:
                    chosen_events.add(event_key)
                counts[group_key] = counts.get(group_key, 0) + 1
                need -= 1
        gained = counts.get(group_key, 0) - before
        if gained:
            restored[group_key] = (before, counts.get(group_key, 0))

    if restored and log:
        groups = getattr(digest, "category_groups", {}) or {}
        detail = "、".join(
            f"{_group_name(groups.get(key), key)} {before}→{after}"
            for key, (before, after) in restored.items()
        )
        orchestrator.console.print(
            f"{orchestrator.icons['balance']} Filled group quotas from the dedup pool: "
            f"{detail}\n"
        )

    return BalancedDigestResult(
        items=selected,
        enabled=result.enabled,
        group_counts=counts,
        group_limits=limits,
        duplicate_categories=result.duplicate_categories,
    )


SUBJECT_CAP = 2
# 2027-01-02 优化建议方案 建议一：同一前日晚报确认热点每日入报最多 2 条（软上限，只压热点命中条数，不动分数）。
HOT_THEME_CAP = 2


def _subject_of(item) -> str:
    """Normalized subject name, empty when the model named nobody."""
    analysis = getattr(getattr(item, "processing", None), "analysis", None)
    raw = getattr(analysis, "subject", None)
    if not isinstance(raw, str):
        return ""
    name = raw.strip().strip("。，,.、 ")
    if len(name) < 2 or name in {"未知", "无", "N/A", "na", "None", "未提及"}:
        return ""
    return name


def cap_by_subject(orchestrator, selected, pool, *, cap: int = SUBJECT_CAP, log: bool = True):
    """Keep at most ``cap`` items per subject, then backfill from the pool.

    2026-12-04 早报里字节 3 条、Anthropic 2 条占了两个板块的名额，同一个主体的第三条通常不带新信息。
    只压同主体，不动分数：被挤出去的位置用池子里的次选补上，总数不变。
    """
    if not selected or cap <= 0:
        return selected, 0

    counts: dict = {}
    kept = []
    removed = []
    for item in selected:
        name = _subject_of(item)
        if name:
            used = counts.get(name, 0)
            if used >= cap:
                removed.append(item)
                continue
            counts[name] = used + 1
        kept.append(item)

    if not removed:
        return selected, 0

    # 补位：同主体不超上限，且不破各组溢出上限
    chosen = {id(item) for item in kept}
    for item in sorted(pool, key=_score_of, reverse=True):
        if len(kept) >= len(selected):
            break
        if id(item) in chosen:
            continue
        name = _subject_of(item)
        if name and counts.get(name, 0) >= cap:
            continue
        kept.append(item)
        chosen.add(id(item))
        if name:
            counts[name] = counts.get(name, 0) + 1

    if log:
        detail = "、".join(_subject_of(i) for i in removed[:5])
        orchestrator.console.print(
            f"{orchestrator.icons['balance']} Subject cap {cap}: dropped "
            f"{len(removed)} item(s) ({detail}) → {len(kept)} items\n"
        )
    return kept, len(removed)


def _hot_theme_of(item) -> str:
    """2027-01-02 建议一：这条新闻命中的前日晚报确认热点题材名，空串表示未命中。

    2027-01-02 审计修复：只统计 ``hot_boost > 0`` 的驱动稿——命中热点但未给加分的
    盘面复述/非驱动稿不占热点名额，避免挤掉真正的驱动稿。
    """
    analysis = getattr(getattr(item, "processing", None), "analysis", None)
    raw = getattr(analysis, "hot_theme_match", "")
    name = str(raw or "").strip()
    if not name:
        return ""
    try:
        boost = float(getattr(analysis, "hot_boost", 0) or 0)
    except (TypeError, ValueError):
        boost = 0.0
    return name if boost > 0 else ""


def _group_limits_of(orchestrator) -> dict:
    digest = getattr(getattr(orchestrator, "config", None), "digest", None)
    groups = getattr(digest, "category_groups", {}) or {}
    out = {}
    for key, group in groups.items():
        lim = getattr(group, "limit", None)
        if lim:
            out[key] = int(lim)
    return out


def cap_by_hot_theme(orchestrator, selected, pool, *, cap: int = HOT_THEME_CAP, log: bool = True):
    """同一确认热点每日入报最多 ``cap`` 条（软上限），多出的用池子里次选补位。

    只数 ``hot_boost > 0`` 的驱动稿；未命中热点或未加分的条目不占名额。被挤出的位置
    优先由不命中该热点（或未达上限）的次高分补上，补位不破各板块配额（组内已有条数
    未达上限才补）。``FOCUS_CONTEXT=shadow`` 时不改选择。只记录、不改分数。
    """
    if not selected or cap <= 0:
        return selected, 0
    try:
        from . import morning_context

        if morning_context.mode() != "on":
            return selected, 0
    except Exception:  # noqa: BLE001 - 开关读不到按 on 处理
        pass

    counts: dict = {}
    kept = []
    removed = []
    for item in selected:
        name = _hot_theme_of(item)
        if name:
            used = counts.get(name, 0)
            if used >= cap:
                removed.append(item)
                continue
            counts[name] = used + 1
        kept.append(item)

    if not removed:
        return selected, 0

    chosen = {id(item) for item in kept}
    limits = _group_limits_of(orchestrator)
    gcounts: dict = {}
    for item in kept:
        gk = _group_key_for(orchestrator, item)
        gcounts[gk] = gcounts.get(gk, 0) + 1
    for item in sorted(pool, key=_score_of, reverse=True):
        if len(kept) >= len(selected):
            break
        if id(item) in chosen:
            continue
        name = _hot_theme_of(item)
        if name and counts.get(name, 0) >= cap:
            continue
        gk = _group_key_for(orchestrator, item)
        lim = limits.get(gk)
        if lim is not None and gcounts.get(gk, 0) >= lim:
            continue
        kept.append(item)
        chosen.add(id(item))
        gcounts[gk] = gcounts.get(gk, 0) + 1
        if name:
            counts[name] = counts.get(name, 0) + 1

    if log:
        detail = "、".join(_hot_theme_of(i) for i in removed[:5])
        orchestrator.console.print(
            f"{orchestrator.icons['balance']} Hot-theme cap {cap}: dropped "
            f"{len(removed)} item(s) ({detail}) → {len(kept)} items\n"
        )
    return kept, len(removed)


def _ensure_priority_slots(orchestrator, pool, selected, log: bool = True):
    """Reserve one slot per priority source inside its own group.

    A priority source contributes at most one distinct item a day, so the score
    ranking keeps it most days; this only matters on a crowded day. The reserved
    slot displaces the weakest selected item of the same group from another
    source, and is skipped when the score gap exceeds the tolerance.
    """
    if not selected:
        return selected, 0

    swaps = 0
    for name in _PRIORITY_SOURCES:
        if any(_source_name(item) == name for item in selected):
            continue
        candidates = [item for item in pool if _source_name(item) == name]
        if not candidates:
            # Silent skips made "never reserved" indistinguishable from "nothing
            # to reserve"; say which one it is.
            if log:
                orchestrator.console.print(
                    f"      priority source {name}: no candidate in the pool "
                    f"(below threshold or dropped earlier)\n"
                )
            continue
        best = max(candidates, key=_score_of)
        group_key = _group_key_for(orchestrator, best)

        weakest_index = None
        for index, item in enumerate(selected):
            if _source_name(item) == name:
                continue
            if _group_key_for(orchestrator, item) != group_key:
                continue
            if weakest_index is None or _score_of(item) < _score_of(
                selected[weakest_index]
            ):
                weakest_index = index
        if weakest_index is None:
            continue

        dropped = selected[weakest_index]
        if _score_of(best) < _score_of(dropped) - _PRIORITY_TOLERANCE:
            if log:
                orchestrator.console.print(
                    f"      priority source {name}: best {_score_of(best):.1f} "
                    f"vs {_score_of(dropped):.1f} exceeds tolerance "
                    f"{_PRIORITY_TOLERANCE:.1f}; slot not reserved"
                )
            continue

        selected[weakest_index] = best
        swaps += 1
        if log:
            orchestrator.console.print(
                f"      priority source {name}: slot reserved "
                f"({_score_of(best):.1f} replaces {_score_of(dropped):.1f})\n"
            )
    return selected, swaps


def apply_digest_with_rules(orchestrator, items, base_balance, *, log: bool = True):
    """Apply the per-group quotas, reserve priority slots, fill unused slots."""
    from ..orchestrator import BalancedDigestResult

    result = base_balance(items, log=log)
    selected = list(result.items)
    selected, _ = _ensure_priority_slots(orchestrator, items, selected, log=log)
    selected, _ = cap_by_subject(orchestrator, selected, items, log=log)
    selected, _ = cap_by_hot_theme(orchestrator, selected, items, log=log)

    digest = orchestrator.config.digest
    max_items = digest.max_items
    # 2027-01-02 复核：cap_by_subject / cap_by_hot_theme 换组补位后按新 selected 重算分组计数，
    # 否则后续补位循环按旧计数判断组容量，极端情况下会超出某组配额。
    counts: dict = {}
    for item in selected:
        gk = _group_key_for(orchestrator, item)
        counts[gk] = counts.get(gk, 0) + 1
    limits = dict(result.group_limits)
    duplicate_categories = result.duplicate_categories

    if max_items and len(selected) < max_items:
        groups = digest.category_groups
        category_to_group = {}
        for group_key, group in groups.items():
            for category in group.categories:
                category_to_group.setdefault(category, group_key)
        default_group = digest.default_group

        def _overflow_cap(group_key: str):
            # AI 硬件与 AI 应用是硬上限：溢出曾让这两组从 5 条变成 7 条。
            # 其他科技动态按显式上限 8 条补位，其余组按 limit + max(2, limit//2)。
            limit = limits.get(group_key)
            if limit is None:
                return None
            if group_key in _NO_OVERFLOW_GROUPS:
                return limit
            override = _OVERFLOW_CAP_OVERRIDE.get(group_key)
            if override is not None:
                return override
            return limit + max(2, limit // 2)

        chosen = {id(item) for item in selected}
        chosen_events = {_event_key_of(item) for item in selected if _event_key_of(item)}
        leftovers = [item for item in items if id(item) not in chosen]
        leftovers.sort(key=_score_of, reverse=True)

        def _group_of(item):
            if digest.group_by == "profile":
                category = (
                    item.processing.classification.profile if item.processing else None
                )
            else:
                category = item.metadata.get("category")
            return (
                category_to_group.get(category, default_group)
                if isinstance(category, str)
                else default_group
            )

        added = 0
        # 2027-01-02 审计修复：补位循环也要守热点软上限，否则被 cap_by_hot_theme
        # 挤出的热点条目会从 leftovers 原路补回。
        hot_cap = HOT_THEME_CAP
        hot_counts: dict = {}
        hot_on = False
        try:
            from . import morning_context

            hot_on = morning_context.mode() == "on"
        except Exception:  # noqa: BLE001
            hot_on = True
        if hot_on:
            for item in selected:
                hn = _hot_theme_of(item)
                if hn:
                    hot_counts[hn] = hot_counts.get(hn, 0) + 1
        # 先补未满组，再允许溢出：否则高分票会把「财经要闻 7/8」的空位跳过，
        # 补到已满的「其他科技 5→6」（2026-12-18 审计 P2）。
        for allow_overflow in (False, True):
            for item in leftovers:
                if len(selected) >= max_items:
                    break
                if id(item) in chosen:
                    continue
                event_key = _event_key_of(item)
                if event_key and event_key in chosen_events:
                    continue
                hn = _hot_theme_of(item)
                if hot_on and hn and hot_counts.get(hn, 0) >= hot_cap:
                    continue
                group_key = _group_of(item)
                limit = limits.get(group_key)
                cap = _overflow_cap(group_key)
                current = counts.get(group_key, 0)
                if not allow_overflow:
                    if limit is None or current >= limit:
                        continue
                else:
                    if cap is not None and current >= cap:
                        continue
                    if limit is not None and current < limit:
                        continue
                selected.append(item)
                chosen.add(id(item))
                if event_key:
                    chosen_events.add(event_key)
                counts[group_key] = current + 1
                if hot_on and hn:
                    hot_counts[hn] = hot_counts.get(hn, 0) + 1
                added += 1

        if added and log:
            orchestrator.console.print(
                f"{orchestrator.icons['balance']} Filled {added} unused slots from the "
                f"backlog → {len(selected)}/{max_items} items\n"
            )

    return BalancedDigestResult(
        items=selected,
        enabled=result.enabled,
        group_counts=counts,
        group_limits=limits,
        duplicate_categories=duplicate_categories,
    )


def nest_tech_sections(text: str, child_names, parent_title: str) -> str:
    """Move the technology groups one heading level down under a parent."""
    lines: List[str] = []
    opened = False
    in_tech = False
    for line in text.splitlines():
        if line.startswith("## "):
            name = line[3:].strip()
            if name in child_names:
                if not opened:
                    lines.append(f"## {parent_title}")
                    lines.append("")
                    opened = True
                lines.append(f"### {name}")
                in_tech = True
                continue
            in_tech = False
        elif in_tech and line.startswith("### ["):
            line = "#" + line
        lines.append(line)
    return "\n".join(lines)