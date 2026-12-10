"""早报取股的第 4、5 步：护栏剔除，再按 gain10 重排。

这两步只决定「这一行留谁、谁在前」，不新造成分股：输入永远是上游已经选出的
那一行，输出是同一批名字的另一种顺序，或者更短。

停牌和主营不符没有名字特征，不在这里判：停牌由行情接口自然取不到数据，主营
不符由 ``enricher._rank_members`` 的业务闸门处理。这里只管名字一看就知道不能
写的四类。
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

# 前一日已涨停：不剔除，排到本组末尾并标出来。读者要知道它昨天已经封板，
# 否则会把「排后面」当成「不看好」。
LIMIT_UP_TAG = "（前一日已涨停）"
# gain10 ≤ 0：近十日没启动，自然沉到后面。
WEAK_TAG = "（近 10 日走弱）"
# gain10 > 40%：已经涨过一大段，提示别追。
HOT_TAG = "（近 10 日已大涨）"
# 不足 11 根 K 线：不参与排序，保持原序。不标的话次新股会被当成涨幅 0，
# 正好混在中间，比排在末尾更容易误导。
SHORT_TAG = "（10 日数据不足）"

HOT_GAIN10 = 40.0

_ST_RE = re.compile(r"^\*?ST", re.IGNORECASE)
# 壳资源：主业早已空心、靠重组预期挂在题材上的票。名单只能人工维护，
# 用财务指标反推会错杀真做主业的小市值公司。
SHELL_NAMES = frozenset({"凯瑞德"})
# 纯改名蹭概念：改名当天就上了题材页，与主营无关。
RENAME_ONLY_NAMES: frozenset = frozenset()


def base_name(name: str) -> str:
    """「工业富联（601138）」→「工业富联」。"""
    return str(name or "").split("（")[0].split("(")[0].strip()


def guard_reason(name: str) -> str:
    """命中护栏返回原因，空串表示留下。"""
    text = base_name(name)
    if not text:
        return "空名"
    if _ST_RE.match(text.replace(" ", "")):
        return "ST"
    if text.startswith("退") or "退市" in text:
        return "退市风险"
    if text in SHELL_NAMES:
        return "壳资源"
    if text in RENAME_ONLY_NAMES:
        return "纯改名"
    return ""


def guard_names(names: Iterable[str]) -> Tuple[List[str], List[str]]:
    """把一行名字拆成（留下，剔除）。剔除的只用于打日志，不进正文。"""
    kept: List[str] = []
    dropped: List[str] = []
    for name in names:
        if guard_reason(name):
            dropped.append(f"{base_name(name)}({guard_reason(name)})")
        else:
            kept.append(name)
    return kept, dropped


def _tagged(name: str, tag: str) -> str:
    """标签接在「名称（代码）」后面。

    ``_ticker_key`` 按第一个「（」切名字，所以带标签的字符串拿去查重、查成分股
    仍然得到原名，不会把同一只票当成两只。
    """
    return f"{name}{tag}"


def _sort_group(
    names: list[str], stages: dict[str, Optional[dict]]
) -> list[str]:
    """一组内部按 gain10 降序；没数据的保持原序接在后面。"""
    scored: list[tuple[float, int, str, float]] = []
    unscored: list[tuple[int, str]] = []
    for index, name in enumerate(names):
        stage = stages.get(name) or {}
        gain = stage.get("gain10_num")
        if stage.get("gain10_ok") and isinstance(gain, (int, float)):
            scored.append((-float(gain), index, name, float(gain)))
        else:
            unscored.append((index, name))
    scored.sort(key=lambda row: (row[0], row[1]))
    out: list[str] = []
    for _neg, _index, name, gain in scored:
        if gain <= 0:
            out.append(_tagged(name, WEAK_TAG))
        elif gain > HOT_GAIN10:
            out.append(_tagged(name, HOT_TAG))
        else:
            out.append(name)
    # 没数据分两种：确实不足 11 根 K 线，和根本没取到（501、网络错误）。
    # 前者要标，否则次新股会被当成涨幅 0 混在中间；后者不能标，
    # 把「取不到」写成「数据不足」是另一回事，读者会以为这只票上市不久。
    out.extend(
        _tagged(name, SHORT_TAG)
        if (stages.get(name) or {}).get("short_history")
        else name
        for _index, name in unscored
    )
    return out


def order(
    names: list[str],
    stages: dict[str, Optional[dict]],
    head_keys: frozenset = frozenset(),
) -> list[str]:
    """按 gain10 降序重排一行，前一日涨停的排末尾。

    ``stages``：名字 → ``price_stage.stage()`` 的返回（含 ``gain10_num``、
    ``gain10_ok``、``limit_up``），取不到就是 ``None``。

    ``head_keys``：台账票的名字集合。取股第 3 条要求台账票在前、池子补位票
    在后，第 5 条只在这两组内部各自排序——如果不分组，gain10 会把台账票
    重新打散，前一步白做。

    顺序：台账组 → 补位组，组内各自按 gain10 降序（没数据的保持原序接在
    组内后面），前一日已涨停的最后统一排到整行末尾。
    """
    head: list[str] = []
    tail: list[str] = []
    limit_up: list[str] = []
    for name in names:
        stage = stages.get(name) or {}
        if stage.get("limit_up"):
            limit_up.append(name)
        elif _key(name) in head_keys:
            head.append(name)
        else:
            tail.append(name)
    out = _sort_group(head, stages) + _sort_group(tail, stages)
    out.extend(_tagged(name, LIMIT_UP_TAG) for name in limit_up)
    return out


# 台账分组用同一个切名口径，不另写一份。
_key = base_name
