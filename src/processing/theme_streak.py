"""题材连续强度：某个题材到底连续几天在走强。

晚报的矩阵说「这条线今天被买了」，但说不出「是不是连着第三天被买」。而后者才是
判断一条线能不能续的关键——单日涨停可能是消息刺激，连着三天才叫资金在持续认。

**以盘面为锚，不用新闻。** 涨停家数是结构化数据，每天都有、口径固定、可回算；
新闻名子对不上就断了。所以先把盘面侧的连续强度算出来，新闻端只做后续验证。

**用占比而不是绝对家数。** 涨停总数逐日差很大（同一周内可以从 417 家掉到 37 家），
绝对家数跨日不可比。这里用「该题材涨停家数 / 当日涨停总数」。这也正好处理了
PQC 案例里那个陷阱：11-27 三未信安 +13.20% 但当天大盘普涨，单票不能算题材走强。

**涨停家数必须和资金流交叉验证。** 2026-12-04 实测：「数字经济(量子科技)」
11 家涨停、占当日 29.7%，是题材榜第一；同日「量子科技」板块 −0.87%、
净流出 71.89 亿。涨停家数多不等于赚钱效应好，可能是高位分化、少数票掩护撤退。
只看家数会给反信号，所以同步记录板块涨幅与净流入，并标出两者打架的日子。

**题材名与板块名不总是同一个字。** 「数字经济(量子科技)」归一化后是「数字经济」，
而板块叫「量子科技」，归一化后对不上。所以先按归一化名精确匹配，匹配不到再用
原始名做子串匹配（括号里的那个别名往往才是板块名）。

**占比阈值是「扩散确认」，不是「启动识别」。** 2026-12-06 的抗量子密码（PQC）案例
实测：量子科技在 11-23 至 12-03 的涨停家数连续为 0，12-04 才第一次出现 11 家（占当日
已归类涨停 29.7%）。启动日（11-27 资金首次介入、11-30 首板）这条线在占比表上根本不
存在，任何阈值都看不见它。阈值能做的只有「已经扩散成涨停潮之后，确认它是不是当日
最集中的方向」。下游不得把「今天没上榜」读成「没有题材在启动」。

阈值 5% 的依据写在 DEFAULT_MIN_SHARE_PCT 的注释里。``enough_history=false`` 时
「连续 N 天」分不清是刚开始还是已持续很久，下游应把结论当观察项。
"""

from __future__ import annotations

import re
import statistics

from typing import Any, Dict, Iterable, List, Optional, Tuple

from .theme_key import AGGREGATE_THEME_NAMES, normalize_theme_name, unescape_markdown_label
from . import theme_tape
from .ths_members import (
    E_RESONANCE,
    M_SMALL_DENOM,
    M_STAR_DENOM,
    N_MAX_FOR_C,
    Z_RESONANCE,
    concept_stats,
    judge as judge_level,
    judge_v3,
    resolve_concept,
)

# 「其他」是聚合项，不是题材，算连续强度没有意义。定义在 theme_key，
# 与 theme_next_day 共用一份。
_AGGREGATE_NAMES = AGGREGATE_THEME_NAMES

DEFAULT_WINDOW = 10
DEFAULT_MIN_LIMIT_UP = 2      # 单票涨停不算题材走强
# 5% 是拿 2026-12-03~12-10 六个交易日、三档阈值回放定下来的（分母＝当日已归类涨停）：
#   3%：六天放行 61 条，12-07 一天就放行 15 个题材（当日题材全过），等于不筛；
#       2 家票在 46 家涨停的冰点日也算「走强」，噪声最大。
#   8%：六天放行 23 条，会挡掉 12-07 华为（3 家、6.5%、已连续 7 天）、12-03 芯片
#       （6 家、6.8%）这类真在延续的线，误杀代价高于噪声代价。
#   5%：六天放行 36 条，挡住 4.3% 以下的普涨噪声，保留 3 家以上且占比够的线。
# 冰点日（涨停 <40）里 2 家票仍会过线（12-04 农业、并购重组各 2 家 5.4%），这是占比法
# 的固有形状，不靠加条件去修——把「2 家」原样标给读者，比再叠一层判定更可信。
DEFAULT_MIN_SHARE_PCT = 5.0
DEFAULT_MIN_DAYS = 1          # 2026-12-11 起不要求连续：连续性交给回验统计，不进准入

# 共振口径 v2（见 docs/DECISION_2026-12-11_resonance_caliber.md）：
# 能映射到同花顺概念的题材，分母换成成分股数，免疫全市场涨停家数波动。
# 10% 与 8 家来自量子科技 11-27~12-10 九日回放：12-03 首波高潮 C=13.68%/16 家、
# 12-09 二波 C=10.26%/12 家过线；11-27 搭车日 8.55%/10 家落观察；
# 12-07、12-08、12-10 退潮日 5.13%/6 家落观察。阈值按季度校准，人工确认后改。
C_MIN_RATE_PCT = 10.0
C_MIN_LIMIT_UP = 8


def _strength_map(doc: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], Optional[float]]:
    """板块名 -> {pct, main_force_net}（只取主力净额，不取资金净额），以及当日全部板块涨跌的中位数。

    中位数是为了把大盘 beta 剔掉：2026-12-04 全市场退潮，
    四个题材的板块涨幅全为负，用绝对值判会把它们全划成「冲突」。
    """
    out: Dict[str, Dict[str, Any]] = {}
    pcts: List[float] = []
    for row in doc.get("strength_all") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        out[name] = {"pct": row.get("pct"), "main_force_net": row.get("main_force_net")}
        if isinstance(row.get("pct"), (int, float)):
            pcts.append(float(row["pct"]))
    median = statistics.median(pcts) if pcts else None
    return out, median


def _match_strength(
    raw_name: str, strength: Dict[str, Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """题材名 -> 板块行。先归一化精确匹配，再用原始名做子串。

    「数字经济(量子科技)」归一化后是「数字经济」，与板块名「量子科技」对不上；
    但原始名包含「量子科技」，所以子串匹配能接上。反过来也试一次，防止板块名
    比题材名更长。
    """
    if not strength:
        return None
    # 括号里的才是细分方向：「数字经济(量子科技)」对应的是
    # 「量子科技」板块，不是「数字经济」板块。两者等长时取最长匹配会选错
    # —— 2026-12-04 实测：数字经济 −3.42%，量子科技 −0.87%。
    raw_name = unescape_markdown_label(raw_name)
    inner = re.findall(r"[（(]([^）)]+)[）)]", str(raw_name or ""))
    for piece in reversed(inner):
        piece = piece.strip()
        if piece and piece in strength:
            return strength[piece]
    key = normalize_theme_name(raw_name)
    for name, row in strength.items():
        if normalize_theme_name(name) == key:
            return row
    # 原始名子串：取最长的那个匹配，避免「芯片」抢走「存储芯片」。
    hits = [
        (name, row)
        for name, row in strength.items()
        if name and (name in raw_name or raw_name in name)
    ]
    if not hits:
        return None
    hits.sort(key=lambda x: -len(x[0]))
    return hits[0][1]


def _themes_of_doc(
    doc: Dict[str, Any]
) -> Tuple[
    str, int, List[Tuple[str, int]], Dict[str, Dict[str, Any]], Optional[float], int
]:
    """取一份 market_history 里的
    (日期, 分母, [(名字, 家数), ...], 板块表现, 板块中位数, 当日涨停总数)。

    分母是「当日已归类涨停家数」，即 ``kpi._themes`` 各条家数之和，不是
    ``kpi.limit_up``。分子只从 ``_themes`` 里取，两边必须同源：2026-12-08 实测
    kpi.limit_up=108 而 _themes 合计只有 92，16 家涨停没有题材归类；拿 108 当分母，
    当天所有题材的占比会被凭空压低 15%，同一条线跨日就不可比了。
    """
    date = str(doc.get("date") or "")
    kpi = doc.get("kpi") or {}
    market_total = kpi.get("limit_up")
    try:
        market_total = int(market_total) if market_total is not None else 0
    except (TypeError, ValueError):
        market_total = 0
    rows: List[Tuple[str, int]] = []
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
    total = sum(count for _name, count in rows)
    strength, median = _strength_map(doc)
    return date, total, rows, strength, median, market_total


def _norm(code: Any) -> str:
    """代码归一成 6 位，与 zt_pool 对齐。"""
    from .ths_members import _norm_code

    return _norm_code(code)


def tape_of(
    rows: Optional[List[Dict[str, Any]]], codes: set
) -> Dict[str, Any]:
    """当日筹码质量；没有整行数据时返回空 dict（不是全 None 的假字段）。"""
    if not rows or not codes:
        return {}
    return theme_tape.aggregate(rows, codes)


def _member_count(members: Dict[str, Any], concept: Optional[str]) -> int:
    """概念块里的成分股数；概念不存在返回 0。"""
    if not concept:
        return 0
    block = (members or {}).get(concept) or {}
    return int(block.get("member_count") or len(block.get("members") or []))


def compute_streaks(
    docs: Iterable[Dict[str, Any]],
    *,
    window: int = DEFAULT_WINDOW,
    min_limit_up: int = DEFAULT_MIN_LIMIT_UP,
    min_share_pct: float = DEFAULT_MIN_SHARE_PCT,
    min_days: int = DEFAULT_MIN_DAYS,
    members_doc: Optional[Dict[str, Any]] = None,
    theme_map: Optional[Dict[str, str]] = None,
    limit_up_pools: Optional[Dict[str, set]] = None,
    dedupe_map: Optional[Dict[str, str]] = None,
    concept_merge: Optional[Dict[str, Dict[str, Any]]] = None,
    limit_up_rows: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """把多天的 market_history 文档算成题材连续强度表。

    ``docs`` 按日期升序传入。返回可直接落盘的 dict。

    口径 v2（2026-12-11）：能映射到同花顺概念的题材，用「概念内涨停率」
    C = 涨停家数 / 成分股数 判定——分母固定，免疫全市场涨停家数波动；
    映射不到的回落旧口径（占当日已归类涨停），并在 ``caliber`` 标 industry。
    两套口径不可相加、不可互相比较，下游按 caliber 分开呈现。
    """
    docs = [d for d in docs if isinstance(d, dict)]
    docs = sorted(docs, key=lambda d: str(d.get("date") or ""))
    if window and len(docs) > window:
        docs = docs[-window:]

    members = (members_doc or {}).get("concepts") or {}
    tmap = theme_map or {}
    pools = limit_up_pools or {}
    dedupe = dedupe_map or {}
    cmerge = concept_merge or {}
    rows_by_date = limit_up_rows or {}
    # 概念侧能否接管：要有成员表，且当日有涨停代码可交集。
    # 只有成员表没有代码时算不出 m，硬算会把「lianban 没归类」误读成「0 家涨停」。
    concept_ready = bool(members) and bool(pools)

    streaks: List[Dict[str, Any]] = []
    acc: Dict[str, Dict[str, Any]] = {}
    day_totals: List[Tuple[str, int, int]] = []
    for doc in docs:
        date, total, rows, strength, median, market_total = _themes_of_doc(doc)
        if not date:
            continue
        day_totals.append((date, total, market_total))
        for name, count in rows:
            if name in _AGGREGATE_NAMES:
                continue
            concept = resolve_concept(name, tmap) if tmap else None
            concept_n = _member_count(members, concept) if concept in members else 0
            # 概念过宽时 C 口径不适用（见 N_MAX_FOR_C）：分母太大，10% 线要几十家
            # 同日涨停，现实里到不了，硬算只会让这条线永远「不共振」。
            # 这种题材继续走行业口径，并在条目上留下概念名与规模，供页面说明。
            concept_wide = bool(concept in members and concept_n > N_MAX_FOR_C)
            # 能映射到有成员表的概念、且当天有涨停代码：交给下面的概念扫描按 C 口径出结论，
            # 这里不再用 lianban 归类家数算一遍，否则同一条线会出现两个数。
            if (
                concept_ready
                and concept
                and concept in members
                and not concept_wide
                and pools.get(date)
            ):
                continue
            # 去重：该题材是某概念的 lianban 别名（如「数字经济」之于「量子科技」），
            # 概念条目已覆盖同一批票时，行业口径不再重复出现。
            alias_of = dedupe.get(name)
            if (
                concept_ready
                and alias_of
                and alias_of in members
                and pools.get(date)
            ):
                continue
            key = normalize_theme_name(name)
            if not key:
                continue
            share = (100.0 * count / total) if total else 0.0
            flow = _match_strength(name, strength) or {}
            pct = flow.get("pct")
            # 相对中位数的强弱：正数才是跑赢当日大部分板块。
            # 只作并列事实记录，不参与共振判定（盘面不决定题材成不成立）。
            rel = (
                round(float(pct) - float(median), 2)
                if isinstance(pct, (int, float)) and median is not None
                else None
            )
            # 行业口径：没有成分股分母，算不出 C，因此 latest_in_concept_rate 留空，
            # 不能拿 share 冒充——两者分母不同，混排会骗人。
            caliber = "industry"
            rate: Optional[float] = None
            # 冰点日分母小，2 家票就能以 5% 过关（12-04 农业、并购重组各 2 家 5.4%）。
            # 全市场涨停不足 60 家时要求至少 3 家，别把「2 家票的偶然」当成题材走强。
            # 这条只在冰点日起作用：M >= 40 时 2/M < 5%，2 家本来就被占比挡掉了。
            floor = 3 if market_total and market_total < M_SMALL_DENOM else min_limit_up
            ok = count >= floor and share >= min_share_pct

            slot = acc.setdefault(key, {"display": name, "series": []})
            slot["display"] = name  # 最新的名字优先，用作展示
            slot["series"].append(
                {
                    "date": date,
                    "limit_up": count,
                    "share_pct": share,
                    "rate_pct": rate,
                    "caliber": caliber,
                    "level": "watch" if ok else "none",
                    "concept": None,
                    "concept_members": 0,
                    "ok": ok,
                    "board_pct": pct,
                    "board_pct_rel": rel,
                    "main_force_net": flow.get("main_force_net"),
                    # 行业口径印的是「占当日已归类涨停」。分母偏小时占比不可跨日
                    # 比较，这里按全市场涨停家数打标，线在 M_STAR_DENOM（40）。
                    "market_total": market_total,
                    # 星号说的是「这个占比的分母偏小」，所以判据必须用占比自己的分母
                    # （当日已归类涨停 total），不能用 kpi.limit_up——12-07 是 46 vs 51、
                    # 12-08 是 92 vs 108，用后者判会和页面上印的分母打架。
                    "classified_total": total,
                    "share_comparable": total >= M_STAR_DENOM,
                    "wide_concept": concept if concept_wide else None,
                    "wide_concept_members": concept_n if concept_wide else None,
                }
            )

    # ── 概念侧扫描 ────────────────────────────────────────────────
    # 不看 lianban 归不归类：只要成员表里有这个概念、当天有涨停代码，
    # 就用「成分股 ∩ 涨停」算 m。这样 lianban 漏归类的日子（如 12-08 量子）
    # 不会把连续走势打断，也是 C 口径免疫归类覆盖率的实现方式。
    #
    # 2026-12-11 起并列跑口径 v3（富集倍数 + 超几何显著性），结果只落
    # ``shadow_v3``，**不进 streaks、不改页面任何档位**。v2 的 C 线只在
    # N 属于 [80,150] 这条窄带里生效（见 ths_members.N_MAX_FOR_C 注释），
    # 影子期的任务就是逐日记录「换成规模无关判据会怎么说」，两周后人工对照
    # 命中/漏报再决定是否切换。
    shadow_v3: List[Dict[str, Any]] = []
    if concept_ready:
        for concept in members:
            block = members.get(concept) or {}
            n_members = int(
                block.get("member_count") or len(block.get("members") or [])
            )
            if not n_members:
                continue
            # 同源概念合并：从属概念（如「机器人概念」1234 只）与主口径
            # （「人形机器人」502 只）成员交集 434 只、占后者 86.5%，
            # 两条线会把同一次抱团各报一遍。这里只做标记：v3 影子点照算，
            # 留作「不去重会报什么」的对照；v2 与页面条目在下面统一跳过。
            merge_info = cmerge.get(concept) or {}
            merged_into = str(merge_info.get("primary") or "") or None
            # 过宽的概念不走 C：分母太大，10% 线要几十家同日涨停，判出来永远是
            # 「不共振」，还会把行业口径那条挤掉（行业侧见到有成员表就让位）。
            # 交给行业口径，由它带出概念名与规模。v3 没有这条上界，影子照样算。
            wide = n_members > N_MAX_FOR_C
            member_codes = {
                _norm(m.get("code"))
                for m in (block.get("members") or [])
                if isinstance(m, dict)
            }
            points: List[Dict[str, Any]] = []
            v3_points: List[Dict[str, Any]] = []
            for doc in docs:
                date = str(doc.get("date") or "")
                codes = pools.get(date)
                if not date or not codes:
                    continue
                stat = concept_stats(concept, members_doc, codes)
                level = judge_level(stat)["level"]
                v3 = judge_v3(stat)
                v3_points.append(
                    {
                        "date": date,
                        "m": int(stat.get("matched") or 0),
                        "enr": stat.get("enrichment"),
                        "z": stat.get("z_score"),
                        "level_v2": level,
                        "level_v3": v3["level"],
                    }
                )
                if wide:
                    # v2 不适用，只积累影子点；行业口径那条照旧由上面产出。
                    continue
                strength, median = _strength_map(doc)
                flow = _match_strength(concept, strength) or {}
                pct = flow.get("pct")
                rel = (
                    round(float(pct) - float(median), 2)
                    if isinstance(pct, (int, float)) and median is not None
                    else None
                )
                m = int(stat.get("matched") or 0)
                points.append(
                    {
                        "date": date,
                        "limit_up": m,
                        "share_pct": 100.0 * stat.get("market_share", 0.0),
                        "rate_pct": 100.0 * stat.get("in_concept_rate", 0.0),
                        "caliber": "concept",
                        "level": level,
                        "concept": concept,
                        "concept_members": n_members,
                        # 筹码质量：换手/封单/首封/开板/连板，只并列不判定
                        **tape_of(rows_by_date.get(date), member_codes),
                        "market_total": stat.get("market_total"),
                        "share_comparable": stat.get("market_share_comparable"),
                        "ok": level != "none",
                        "board_pct": pct,
                        "board_pct_rel": rel,
                        "main_force_net": flow.get("main_force_net"),
                    }
                )
            # v3 影子条目：连续在 v3 非 none 的天数。只记录，不参与排序与页面。
            run3 = 0
            for point in reversed(v3_points):
                if point["level_v3"] != "none":
                    run3 += 1
                else:
                    break
            if run3 >= min_days:
                hit3 = v3_points[-run3:]
                last3 = hit3[-1]
                shadow_v3.append(
                    {
                        "key": "v3:" + concept,
                        "name": concept,
                        "concept": concept,
                        "concept_members": n_members,
                        # wide=true 表示这条线 v2 根本进不了概念口径（N > 150），
                        # 若 v3 判出档位，那就是纯粹的「v2 规模上限造成的漏报」。
                        "wide": wide,
                        "days_v3": run3,
                        "level_v3": last3["level_v3"],
                        "latest_m": last3["m"],
                        "latest_enr": last3["enr"],
                        "latest_z": last3["z"],
                        # 同日 v2 判成什么，供回验直接看两套判据的分歧
                        "latest_level_v2": last3["level_v2"],
                        # 非空表示这条线已并入主口径，不再单独出条目
                        "merged_into": merged_into,
                        "series": hit3,
                    }
                )
            if merged_into:
                # 同源从属概念：v3 影子点已记（带 merged_into），不再产出 v2 条目。
                # 不这么做的话，「人形机器人」与「机器人概念」会在同一天各报一次。
                continue
            if not points:
                continue
            # 连续在观察线以上（level != none）的天数；跌破 5% 即断。
            run = 0
            for point in reversed(points):
                if point["ok"]:
                    run += 1
                else:
                    break
            if run < min_days:
                continue
            hit = points[-run:]
            latest = hit[-1]
            conflicts = [
                x["date"]
                for x in hit
                if isinstance(x["board_pct_rel"], (int, float))
                and x["board_pct_rel"] < 0
            ]
            # 筹码质量与动量：只在概念口径算，全部是并列字段。
            tape_series = [
                {
                    "m": x.get("limit_up"),
                    "head_turnover": x.get("head_turnover"),
                    "boards_max": x.get("boards_max"),
                }
                for x in hit
            ]
            prev_head = (hit[-2].get("head_codes") or []) if len(hit) >= 2 else []
            today_codes = pools.get(latest["date"]) or set()
            head_lost = len([c for c in prev_head if c not in today_codes])
            head_turnover_5d = [
                x.get("head_turnover")
                for x in hit[-6:-1]
                if isinstance(x.get("head_turnover"), (int, float))
            ]
            streaks.append(
                {
                    "key": "concept:" + concept,
                    "name": concept,
                    "days": run,
                    "caliber": "concept",
                    "level": latest["level"],
                    "concept": concept,
                    "concept_members": latest["concept_members"],
                    "latest_limit_up": latest["limit_up"],
                    "latest_share_pct": round(latest["share_pct"], 1),
                    "latest_share_comparable": latest["share_comparable"],
                    "latest_market_total": latest.get("market_total"),
                    "latest_classified_total": latest.get("market_total"),
                    "latest_wide_concept": None,
                    "latest_wide_concept_members": None,
                    "latest_in_concept_rate": round(latest["rate_pct"], 2),
                    # 动量与筹码：全部并列呈现，不参与 judge。
                    "m_delta": theme_tape.delta_vs_prev(tape_series),
                    "m_vs_peak5": theme_tape.vs_peak(tape_series),
                    "head_lost": head_lost,
                    "head_turnover_vs_5d": (
                        round(
                            float(latest["head_turnover"])
                            / (sum(head_turnover_5d) / len(head_turnover_5d)),
                            2,
                        )
                        if isinstance(latest.get("head_turnover"), (int, float))
                        and head_turnover_5d
                        else None
                    ),
                    "latest_tape": {
                        k: latest.get(k)
                        for k in (
                            "boards_max",
                            "boards_dist",
                            "head_turnover",
                            "tail_turnover",
                            "head_amount",
                            "open_times_mean",
                            "first_seal_median",
                            "seal_ratio_mean",
                            "head_amount_share",
                            "broken_ratio",
                            "tail_head_ratio",
                            "head_names",
                        )
                    },
                    # 页面与模型共用的同一段话（theme_tape.describe），
                    # 不在两处各拼一遍，免得数字对不上。
                    "latest_tape_note": theme_tape.describe(latest),
                    # 观察档离共振线还有多远：页面直接印这个数，不自己减阈值。
                    "gap_to_resonance": round(
                        max(0.0, C_MIN_RATE_PCT - latest["rate_pct"]), 2
                    )
                    if latest["level"] != "resonance"
                    else 0.0,
                    "latest_board_pct": latest["board_pct"],
                    "latest_board_pct_rel": latest["board_pct_rel"],
                    "latest_main_force_net": latest["main_force_net"],
                    "peak_share_pct": max(round(x["share_pct"], 1) for x in hit),
                    "peak_in_concept_rate": max(
                        round(x["rate_pct"], 2) for x in hit
                    ),
                    "flow_conflict_days": conflicts,
                    "series": [
                        {
                            "date": x["date"],
                            "limit_up": x["limit_up"],
                            "share_pct": round(x["share_pct"], 1),
                            "in_concept_rate": round(x["rate_pct"], 2),
                            "level": x["level"],
                            "board_pct": x["board_pct"],
                            "board_pct_rel": x["board_pct_rel"],
                            "main_force_net": x["main_force_net"],
                        }
                        for x in hit
                    ],
                }
            )

    # 行业口径：把 acc 里累积的 series 收成 streak。
    doc_dates = [d for d, _c, _t in day_totals]
    day_market_total = {d: t for d, _c, t in day_totals}
    # 空点那天该题材没被归类，但当日全市场已归类合计仍在，用它判可比性。
    day_classified = {d: c for d, c, _t in day_totals}
    for key, slot in acc.items():
        # 行业口径的 series 只在 lianban 当天归类了才有这个点：题材某天没被归类，
        # 那一天是整行缺失，不是 ok=False。不补空点，连续就不会断——12-03 之后
        # 再没出现过的题材会带着 12-03 的数字和「连续 1 天」留在 12-10 的页面上
        # （实测 基础建设(民用爆破) 就是这样混进观察区的，数字比当日早 5 个交易日）。
        # 按交易日补齐空点，缺一天就断一天。
        by_date = {point["date"]: point for point in slot["series"]}
        series = [
            by_date.get(
                day,
                {
                    "date": day,
                    "limit_up": 0,
                    "share_pct": 0.0,
                    "rate_pct": None,
                    "caliber": "industry",
                    "level": "none",
                    "concept": None,
                    "concept_members": 0,
                    "ok": False,
                    "board_pct": None,
                    "board_pct_rel": None,
                    "main_force_net": None,
                    "market_total": day_market_total.get(day),
                    "classified_total": day_classified.get(day),
                    "share_comparable": (day_classified.get(day) or 0)
                    >= M_STAR_DENOM,
                    "wide_concept": None,
                    "wide_concept_members": None,
                },
            )
            for day in doc_dates
        ]
        run = 0
        for point in reversed(series):
            if point["ok"]:
                run += 1
            else:
                break
        if run < min_days:
            continue
        hit = series[-run:]
        latest = hit[-1]
        conflicts = [
            x["date"]
            for x in hit
            if isinstance(x["board_pct_rel"], (int, float)) and x["board_pct_rel"] < 0
        ]
        streaks.append(
            {
                "key": key,
                "name": slot["display"],
                "days": run,
                "caliber": "industry",
                "level": "watch",
                "concept": None,
                "concept_members": 0,
                "latest_limit_up": latest["limit_up"],
                "latest_share_pct": round(latest["share_pct"], 1),
                "latest_share_comparable": latest.get("share_comparable"),
                "latest_market_total": latest.get("market_total"),
                "latest_classified_total": latest.get("classified_total"),
                "latest_wide_concept": latest.get("wide_concept"),
                "latest_wide_concept_members": latest.get("wide_concept_members"),
                "latest_in_concept_rate": None,
                "latest_board_pct": latest["board_pct"],
                "latest_board_pct_rel": latest["board_pct_rel"],
                "latest_main_force_net": latest["main_force_net"],
                "peak_share_pct": max(round(x["share_pct"], 1) for x in hit),
                "flow_conflict_days": conflicts,
                "series": [
                    {
                        "date": x["date"],
                        "limit_up": x["limit_up"],
                        "share_pct": round(x["share_pct"], 1),
                        "in_concept_rate": None,
                        "board_pct": x["board_pct"],
                        "board_pct_rel": x["board_pct_rel"],
                        "main_force_net": x["main_force_net"],
                    }
                    for x in hit
                ],
            }
        )

    # concept 口径优先，同一口径内「共振」先于「观察」，再按概念内涨停率、连续天数。
    # 不按 days 优先：口径 v2 已不要求连续，单日爆发也要排得上来。
    level_order = {"resonance": 0, "watch": 1, "none": 2}
    streaks.sort(
        key=lambda s: (
            0 if s["caliber"] == "concept" else 1,
            level_order.get(s.get("level"), 9),
            -(s["latest_in_concept_rate"] or 0),
            -(s["days"] or 0),
        )
    )
    # 影子条目：共振档在前，同档按富集倍数降序（v3 的主序量）。
    shadow_v3.sort(
        key=lambda x: (
            level_order.get(x.get("level_v3"), 9),
            -(x.get("latest_enr") or 0),
        )
    )
    days_available = len(day_totals)
    return {
        "date": day_totals[-1][0] if day_totals else "",
        "window": window,
        "days_available": days_available,
        "enough_history": days_available > max(min_days, 1),
        "params": {
            "min_limit_up": min_limit_up,
            "min_share_pct": min_share_pct,
            "min_days": min_days,
            "c_min_rate_pct": C_MIN_RATE_PCT,
            "c_min_limit_up": C_MIN_LIMIT_UP,
            "e_resonance": E_RESONANCE,
            "z_resonance": Z_RESONANCE,
        },
        # classified 是旧口径分母（已归类家数），limit_up 是当日全部涨停家数；
        # 两者差额就是没进任何题材的票，下游可据此判断当天旧口径占比的可信度。
        # concept 口径不用这两个分母。
        "day_totals": [
            {"date": d, "classified": c, "limit_up": t} for d, c, t in day_totals
        ],
        "streaks": streaks,
        # 口径 v3 影子（2026-12-11 起并列跑两周）。页面不读这个字段，
        # 回验脚本用它对照「v2 漏报 / v2 误报 / 两套一致」。
        "shadow_v3": shadow_v3,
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
