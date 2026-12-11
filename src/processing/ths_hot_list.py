# -*- coding: utf-8 -*-
"""同花顺概念/行业热榜（只取数，不判断）。

用途：为成员表扩容提供「市场关注度」输入。热榜回答的问题只有一个——
这段时间资金与新闻最可能在哪里撞上。它不是强度排序，也不是排行榜本身。

为什么单独一个模块：
- 热榜走外部接口（dq.10jqka.com.cn），带 UA/Referer 校验，属于易失效源。
  必须与成员表读写物理隔离：接口挂了只影响「要不要扩容」，不能影响共振块。
- 成员表只增不删是资产边界，所以本模块**只读成员表做比对、绝不写成员表**。
  真正写入仍走 scripts/build_ths_members.py 显式触发，一次一个概念、可回读。

hot_tag 是这份数据里最值钱的字段，它直接给出在榜历史：
    "连续41天上榜"  -> streak_days=41
    "10天9次上榜"   -> window_days=10, hits=9
    "5天4次上榜"    -> window_days=5,  hits=4
    缺失            -> 首次上榜，相关字段全留 None（不补 0）
两种句式口径不同（连续天数 vs 窗口内天数），既不能相加也不能直接比较，
所以这里不合成单一分数——那会造出假精度。只用 presence 三档表达
「是否持续在榜」，把排序交给调用方：
    persistent 持续在榜 / recurring 间断上榜 / emerging 首次上榜
建议排序键：先按 presence 分档，再按 order。这样「连续在榜」自然压过
「单日冲榜」，而 order 仍保留同花顺自己的热度判断。
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

HOT_API = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/plate?type={}"
# 实测：不带 UA/Referer 直接 403；带上即可，无需登录态。
HOT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://eq.10jqka.com.cn/",
    "Accept": "application/json, text/plain, */*",
}
HOT_TYPES = ("concept", "industry")
HOT_LIST_DIR = Path("data/ths_hot_list")

# 在榜历史的两种句式
_RE_CONTINUOUS = re.compile(r"连续(\d+)天上榜")
_RE_FREQUENT = re.compile(r"(\d+)天(\d+)次上榜")
# 板块标签里的当日涨停家数，如 "4家涨停"；读不到就留 None
_RE_LIMIT_UP = re.compile(r"(\d+)家涨停")

PRESENCE_FRESH = "fresh"
PRESENCE_WARMING = "warming"
PRESENCE_STALE = "stale"
# 排序档位：数字小的优先。
#
# 判据是「新鲜度」，不是「在榜时长」。方向容易搞反，写在这里：
# 共振往往从**常态之外**的题材里冒出来——一个新题材被资金和新闻同时点燃，
# 才有新鲜感和热度。连续在榜几十上百天的板块（半导体、银行、证券这类）
# 说明它已经被充分定价，热榜对它只是「一直在那儿」，不构成捕捉信号。
# 所以连续天数多不是加分项，是减分项。
PRESENCE_ORDER = {
    PRESENCE_FRESH: 0,
    PRESENCE_WARMING: 1,
    PRESENCE_STALE: 2,
}

# age_days = 上榜历史长度：连续 N 天记 N，「M 天 N 次」记 M，无标签记 None（首次）。
# 两种句式在这里被统一成同一个量，越小越新鲜：
#   首次上榜        -> None（最新鲜）
#   「5天4次上榜」   -> 5
#   「10天9次上榜」  -> 10
#   「连续41天上榜」 -> 41（老面孔）
#   「连续985天上榜」-> 985（约等于榜单存在起就在）
FRESH_MAX_AGE_DAYS = 5      # <= 5 天：新鲜
WARMING_MAX_AGE_DAYS = 20   # 6~20 天：近期升温；> 20 天：常态在榜
# 两个阈值都是初值、待多周样本回验，不要当成定论。


def _presence_of(age_days: Optional[int]) -> str:
    if age_days is None or age_days <= FRESH_MAX_AGE_DAYS:
        return PRESENCE_FRESH
    if age_days <= WARMING_MAX_AGE_DAYS:
        return PRESENCE_WARMING
    return PRESENCE_STALE


def parse_hot_tag(tag: Optional[str]) -> Dict[str, Any]:
    """把 hot_tag 解析成结构化在榜历史；读不到的一律留 None，不补 0。

    返回 streak_days / window_days / hits / age_days / presence。
    """
    out: Dict[str, Any] = {
        "streak_days": None,
        "window_days": None,
        "hits": None,
        "age_days": None,
        "presence": PRESENCE_FRESH,
    }
    text = str(tag or "").strip()
    if not text:
        # 标签缺失 = 首次上榜。注意这是同花顺没给标签，不是我们没读到，
        # 但两者在数据上无法区分，所以只表达「无在榜历史」。
        return out

    m = _RE_CONTINUOUS.search(text)
    if m:
        days = int(m.group(1))
        out["streak_days"] = days
        out["window_days"] = days
        out["hits"] = days
        out["age_days"] = days
        out["presence"] = _presence_of(days)
        return out

    m = _RE_FREQUENT.search(text)
    if m:
        window, hits = int(m.group(1)), int(m.group(2))
        out["window_days"] = window
        out["hits"] = hits
        out["age_days"] = window
        out["presence"] = _presence_of(window)
        return out

    # 出现没见过的句式：不猜新鲜度，留 None 并把原文交出去人工看。
    out["unparsed"] = text
    return out


def parse_limit_up(tag: Optional[str]) -> Optional[int]:
    """从板块标签解析当日涨停家数，如 "4家涨停" -> 4；读不到留 None。"""
    m = _RE_LIMIT_UP.search(str(tag or ""))
    return int(m.group(1)) if m else None


def _to_float(v: Any) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def normalize_row(item: Dict[str, Any]) -> Dict[str, Any]:
    """把接口原始条目整理成稳定结构，字段缺失一律 None。"""
    name = str(item.get("name") or "").strip()
    row: Dict[str, Any] = {
        "name": name,
        "code": str(item.get("code") or "").strip() or None,
        "order": item.get("order") if isinstance(item.get("order"), int) else None,
        "rank_chg": item.get("hot_rank_chg"),
        "hot_tag": item.get("hot_tag"),
        "tag": item.get("tag"),
        "change_pct": _to_float(item.get("rise_and_fall")),
        "heat": _to_float(item.get("rate")),
        "limit_up_count": parse_limit_up(item.get("tag")),
    }
    row.update(parse_hot_tag(item.get("hot_tag")))
    return row


def fetch_hot_list(kind: str, timeout: int = 15) -> List[Dict[str, Any]]:
    """抓一类热榜（concept / industry），返回整理后的行。

    失败直接抛异常：热榜是可选输入，取不到就不扩容，绝不静默降级。
    """
    if kind not in HOT_TYPES:
        raise ValueError(f"未知热榜类型：{kind}（可选 {'/'.join(HOT_TYPES)}）")
    req = urllib.request.Request(HOT_API.format(kind), headers=HOT_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"热榜接口 HTTP {exc.code}（{kind}）") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"热榜接口不可达（{kind}）：{exc.reason}") from exc

    try:
        doc = json.loads(body)
    except ValueError as exc:
        raise RuntimeError(f"热榜返回非 JSON（{kind}）") from exc
    if doc.get("status_code") not in (0, None):
        raise RuntimeError(f"热榜返回错误：{doc.get('status_msg')!r}（{kind}）")

    rows = (doc.get("data") or {}).get("plate_list") or []
    return [normalize_row(x) for x in rows if isinstance(x, dict)]


def _order_key(row: Dict[str, Any]) -> int:
    order = row.get("order")
    return order if isinstance(order, int) else 999


def sort_key(row: Dict[str, Any]) -> Tuple[int, int, int]:
    """扩容优先级排序键：先按在榜档位，再按同花顺热度排名。

    只用于「同样要补的若干概念，先补哪个」这一层，**不用于定义 Top N**。
    同花顺的 Top N 就是接口 order 前 N，任何重排后再截断都会换掉候选集合
    （12-11 实测：按 presence 重排会把 order=4、当日 13 家涨停的
    DeepSeek概念 挤出前十，只因为它首次上榜、无在榜历史）。
    """
    presence = row.get("presence") or PRESENCE_FRESH
    age = row.get("age_days")
    # 首次上榜没有 age，排在同一档最前（-1）。
    age_key = age if isinstance(age, int) else -1
    return (PRESENCE_ORDER.get(presence, 9), age_key, _order_key(row))


def build_snapshot(
    concept_rows: Sequence[Dict[str, Any]],
    industry_rows: Sequence[Dict[str, Any]],
    fetched_at: Optional[str] = None,
) -> Dict[str, Any]:
    """组装一份落盘快照。两榜分开存，不合并——概念与行业口径不同。

    行序保持接口 order 升序（即同花顺原榜序），不做重排：
    Top N 的语义是「同花顺热度前 N」，重排会悄悄换掉候选集合。
    """
    ts = fetched_at or datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    return {
        "schema": 1,
        "source": "ths_hot_list",
        "note": (
            "同花顺概念/行业热榜。order 为同花顺热度排名，hot_tag 为在榜历史，"
            "presence 为本模块按 hot_tag 归的三档（persistent/recurring/emerging）。"
            "只反映关注度，不代表强度，也不构成任何题材归属。"
        ),
        "fetched_at": ts,
        "concept": sorted(concept_rows, key=_order_key),
        "industry": sorted(industry_rows, key=_order_key),
    }


def compare_with_members(
    snapshot: Dict[str, Any],
    members_doc: Dict[str, Any],
    kind: str = "concept",
    top_n: int = 10,
) -> Dict[str, Any]:
    """把热榜前 N 名与现有成员表比对，只出「有没有覆盖」，不写任何文件。

    返回 covered（已有成员表）/ missing（缺），各自带热度与在榜信息，
    供人工决定要不要补。missing 里过宽的概念同样列出——宽窄由
    ths_members.N_MAX_FOR_C 在统计层处理，不在取数层预先筛掉。
    """
    concepts = (members_doc or {}).get("concepts") or {}
    rows = [r for r in (snapshot.get(kind) or []) if r.get("name")]
    # 先按 order 取前 N（同花顺原榜序）；presence 只作标注，不参与截断。
    rows = sorted(rows, key=_order_key)
    rows = rows[:top_n] if top_n and top_n > 0 else rows

    covered: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    for r in rows:
        name = r["name"]
        base = {
            "name": name,
            "order": r.get("order"),
            "hot_tag": r.get("hot_tag"),
            "presence": r.get("presence"),
            "age_days": r.get("age_days"),
            "limit_up_count": r.get("limit_up_count"),
        }
        block = concepts.get(name)
        if block:
            base["member_count"] = block.get("member_count")
            covered.append(base)
        else:
            missing.append(base)

    return {
        "kind": kind,
        "covered": covered,
        "missing": missing,
        "covered_n": len(covered),
        "missing_n": len(missing),
    }


def save_snapshot(snapshot: Dict[str, Any], path: Optional[Path] = None) -> Path:
    """按日期落盘，一天一份，不覆盖历史。"""
    if path is None:
        day = (snapshot.get("fetched_at") or "")[:10] or datetime.now().strftime("%Y-%m-%d")
        path = HOT_LIST_DIR / f"{day}.json"
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(
        (json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    )
    return p


def load_snapshot(path: Path) -> Dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as fh:
        return json.load(fh)
