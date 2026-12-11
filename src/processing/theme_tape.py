# -*- coding: utf-8 -*-
"""题材内涨停股的筹码质量：把 zt_pool 里已经采到、却一直没用的字段算成指标。

背景：`zt_pool` 每天落盘就带换手率、成交额、封单额、首封/最后封板时间、开板次数、
连板数、行业，但共振模型一个都没读——判定只看「涨停家数 / 成分股数」。结果是一条
线从扩散到退潮，模型只能看到家数从 16 掉到 6，看不到「头部换手放大、开板次数上升、
首封时间后移」这些更早的信号。

边界：
- 本模块**只算不判**。输出进 streak 的并列字段，页面与模型都能看，但档位仍由
  ``ths_members.judge`` 决定，这里不产生 level。
- 单位统一：换手率与封单比用百分数（5.2 表示 5.2%），成交额用亿元，时间用「开盘后
  分钟数」（09:30 = 0）。
- 字段缺失一律返回 ``None``，不补 0——补 0 会让「没采到」看起来像「零换手」。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Set

HEAD_N = 3


def _num(value: Any) -> Optional[float]:
    """把 ``"5.23"``／``"5.23%"``／``5.23`` 统一成 float；认不出返回 None。"""
    text = str(value if value is not None else "").replace("%", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _seal_minutes(value: Any) -> Optional[int]:
    """首封时间 -> 开盘后分钟数。认不出返回 None。"""
    text = str(value if value is not None else "").strip().replace(":", "")
    if len(text) < 4 or not text[:4].isdigit():
        return None
    hour, minute = int(text[:2]), int(text[2:4])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute - (9 * 60 + 30)


def _mean(values: Sequence[Optional[float]]) -> Optional[float]:
    kept = [v for v in values if isinstance(v, (int, float))]
    return round(sum(kept) / len(kept), 2) if kept else None


def _norm(code: Any) -> str:
    text = str(code or "").strip().upper()
    for suffix in (".SH", ".SZ", ".BJ"):
        if text.endswith(suffix):
            return text[: -len(suffix)]
    return text


def aggregate(
    rows: Sequence[Dict[str, Any]],
    codes: Set[str],
    *,
    head_n: int = HEAD_N,
) -> Dict[str, Any]:
    """在 ``codes`` 限定的涨停股里聚合筹码质量。

    ``rows`` 是当日 zt_pool 全量行；``codes`` 是该概念的成分股代码集合。
    """
    hit: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if _norm(row.get("code")) in codes:
            hit.append(row)
    if not hit:
        return {
            "m": 0,
            "boards_max": None,
            "boards_dist": {},
            "head_turnover": None,
            "head_amount": None,
            "tail_turnover": None,
            "open_times_mean": None,
            "first_seal_median": None,
            "seal_ratio_mean": None,
            "head_amount_share": None,
            "broken_ratio": None,
            "tail_head_ratio": None,
        }

    def boards(row: Dict[str, Any]) -> int:
        value = _num(row.get("boards"))
        return int(value) if value else 1

    # 头部：连板最高优先，同板按成交额。成交额缺的排后面。
    ordered = sorted(
        hit,
        key=lambda r: (boards(r), _num(r.get("amount")) or 0.0),
        reverse=True,
    )
    head = ordered[:head_n]
    tail = ordered[head_n:]

    dist: Dict[str, int] = {}
    for row in hit:
        b = boards(row)
        key = "1" if b <= 1 else ("2" if b == 2 else "3+")
        dist[key] = dist.get(key, 0) + 1

    first_seals = sorted(
        v for v in (_seal_minutes(r.get("first_seal")) for r in hit) if v is not None
    )
    median_seal = None
    if first_seals:
        mid = len(first_seals) // 2
        median_seal = (
            first_seals[mid]
            if len(first_seals) % 2
            else round((first_seals[mid - 1] + first_seals[mid]) / 2, 1)
        )

    seal_ratios = []
    for row in hit:
        seal = _num(row.get("seal_amount"))
        float_mv = _num(row.get("float_mv"))
        if seal and float_mv:
            # 封单额 / 流通市值。两者单位一致（东财同单位），比例本身无量纲。
            seal_ratios.append(round(100.0 * seal / float_mv, 2))

    head_amounts = [_num(r.get("amount")) for r in head]
    all_amounts = [_num(r.get("amount")) for r in hit]
    amount_sum = sum(a for a in head_amounts if isinstance(a, (int, float)))

    # ── 三个规模无关的质量比例（分子分母都在同一批涨停股内） ──
    # 头部成交额占比：资金是不是只押在 1~2 只票上。高＝少数票扛指数（不可持续），
    # 低＝全面开花（真扩散）。与题材大小无关，10 只票和 100 只票都能比。
    # 严格要求整批都有成交额：缺一只就把分母算小、占比虚高，读起来正好是
    # 「比实际更扩散」的假信号，所以宁可留空。
    total_amount = sum(a for a in all_amounts if isinstance(a, (int, float)))
    head_amount_share = (
        round(amount_sum / total_amount, 3)
        if total_amount
        and amount_sum
        and all(isinstance(a, (int, float)) for a in all_amounts)
        else None
    )
    # 炸板比例：开过板的票占多少。比 open_times_mean 更直观——均值会被
    # 「多数票零开板」压平，比例直接说「这一波有几成没封住」。
    # 只在有 open_times 读数的行里统计：缺字段不等于「没开板」，补 0 会把
    # 采集缺口伪装成封板质量好。
    opened = [
        _num(r.get("open_times"))
        for r in hit
        if isinstance(_num(r.get("open_times")), (int, float))
    ]
    broken_ratio = (
        round(sum(1 for v in opened if v > 0) / len(opened), 3) if opened else None
    )
    # 尾部/头部换手比：>1 说明资金在往低位票扩散（接力），<1 说明只剩头部硬撑。
    head_turn = _mean([_num(r.get("turnover")) for r in head])
    tail_turn = _mean([_num(r.get("turnover")) for r in tail])
    tail_head_ratio = (
        round(tail_turn / head_turn, 2)
        if isinstance(head_turn, (int, float)) and head_turn and tail_turn is not None
        else None
    )

    return {
        "m": len(hit),
        "boards_max": max(boards(r) for r in hit),
        "boards_dist": dist,
        # 头部换手与尾部换手：头部高、尾部低＝资金抱团；两者同高＝全面扩散
        "head_turnover": _mean([_num(r.get("turnover")) for r in head]),
        "tail_turnover": _mean([_num(r.get("turnover")) for r in tail]),
        # 成交额单位随源（东财为元），这里只做相对比较，不换算
        "head_amount": round(amount_sum, 2) if amount_sum else None,
        "open_times_mean": _mean([_num(r.get("open_times")) for r in hit]),
        "first_seal_median": median_seal,
        "seal_ratio_mean": _mean(seal_ratios),
        "head_amount_share": head_amount_share,
        "broken_ratio": broken_ratio,
        "tail_head_ratio": tail_head_ratio,
        "head_codes": [_norm(r.get("code")) for r in head],
        "head_names": [str(r.get("name") or "") for r in head],
    }


def delta_vs_prev(
    series: Sequence[Dict[str, Any]], field: str = "m"
) -> Optional[float]:
    """最后一个点相对前一个点的变化；不足两个点返回 None。"""
    if len(series) < 2:
        return None
    cur, prev = series[-1].get(field), series[-2].get(field)
    if not isinstance(cur, (int, float)) or not isinstance(prev, (int, float)):
        return None
    return round(float(cur) - float(prev), 2)


def vs_peak(
    series: Sequence[Dict[str, Any]], field: str = "m", window: int = 5
) -> Optional[float]:
    """最后一个点 / 窗口内峰值。小于 1 表示已从峰值回落。"""
    values = [
        p.get(field)
        for p in series[-window:]
        if isinstance(p.get(field), (int, float))
    ]
    if len(values) < 2 or not values[-1]:
        return None
    peak = max(values)
    return round(float(values[-1]) / peak, 3) if peak else None


def _clock(minutes: Any) -> Optional[str]:
    """开盘后分钟数 -> 时钟时刻。分钟数按自然时钟计（含午休），加回 570 即得。"""
    if not isinstance(minutes, (int, float)):
        return None
    total = int(570 + minutes)
    if not (0 <= total < 24 * 60):
        return None
    return f"{total // 60:02d}:{total % 60:02d}"


def describe(tape: Dict[str, Any]) -> str:
    """把筹码字段拼成一句给人读的话。

    页面和模型读同一段文案——两处各写一份，迟早会出现页面说「头部换手 12%」、
    模型看到的是另一个数。缺的字段直接跳过，不补 0。
    """
    if not tape:
        return ""
    parts: List[str] = []

    boards_max = tape.get("boards_max")
    dist = tape.get("boards_dist") or {}
    if isinstance(boards_max, int) and boards_max >= 1:
        if boards_max <= 1:
            parts.append("全部首板")
        else:
            detail = []
            if dist.get("3+"):
                detail.append(f"3 板以上 {dist['3+']} 只")
            if dist.get("2"):
                detail.append(f"2 板 {dist['2']} 只")
            if dist.get("1"):
                detail.append(f"首板 {dist['1']} 只")
            parts.append(
                f"连板最高 {boards_max} 板"
                + (f"（{'、'.join(detail)}）" if detail else "")
            )

    head = tape.get("head_turnover")
    tail = tape.get("tail_turnover")
    if isinstance(head, (int, float)):
        parts.append(
            f"头部换手 {head:.1f}%、尾部 {tail:.1f}%"
            if isinstance(tail, (int, float))
            else f"头部换手 {head:.1f}%"
        )

    ratio = tape.get("broken_ratio")
    total = tape.get("m")
    if isinstance(ratio, (int, float)) and isinstance(total, int) and total:
        parts.append(f"{total} 只里 {round(ratio * total)} 只开过板")

    share = tape.get("head_amount_share")
    names = tape.get("head_names") or []
    if isinstance(share, (int, float)) and share > 0 and names:
        parts.append(f"头部 {len(names)} 只占涨停成交额 {share * 100:.0f}%")

    seal = _clock(tape.get("first_seal_median"))
    if seal:
        parts.append(f"半数 {seal} 前封板")

    return "；".join(parts)
