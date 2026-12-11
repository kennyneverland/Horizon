# -*- coding: utf-8 -*-
"""「新闻与题材是否共振」交给模型判断，代码不再做词表判定。

为什么要换：到 2026-12-10 为止，共振块靠四张词表维持——盘面播报词、机构评级词、
强事件词、涨跌方向词。每发现一个反例就加一个词：收评、异动、涨停、连板、翻倍、
评级、目标价、预计、机构称……这条路是在用代码追语义判断，词表只会越来越长，
而且永远追不完。「这条新闻讲的事，是不是这个题材今天涨的原因」本身是语义题，
不是正则题。

**边界（写死，不再叠加）**
  - 这里只判共振，只服务晚报「题材与新闻共振」这一块；
  - 不复用、也不回写早报新闻评级（0-10 分）的任何结果，两者是两套判断；
  - 模型只给判断和证据下标，家数、占比、板块涨幅、标题原文全部由代码回填，
    模型改不了数字，也改不了标题。

**代码保留的只有两件不属于判断的事**
  1. 召回：按题材名从候选池里捞出相关标题（含剥后缀的核心词），把「可能相关」
     的都交给模型，宁可多给。召回不是判定，判不判由模型说。
  2. 校验：模型返回的题材名必须在输入名单里，证据下标必须落在该题材名下的新闻里，
     越界的整条丢掉并记进 rejected，不猜、不补。
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

DEFAULT_NEWS_DAYS = 7
MAX_NEWS_PER_THEME = 40  # 单题材召回上限：再长模型会开始跳读，宁可截尾
MAX_THEMES = 8
# 早报池子召回不足这个数时，按题材名去外部检索补（news_search）。
# 消费、周期类题材池子里常常一条都没有（12-10 旅游 7 家涨停、池内 0 条），
# 不补就永远判「无新闻」。阈值取 10 是为了只在覆盖不足时花这次请求。
SEARCH_MIN_TRIGGER = 10

JUDGE_PROMPT = """你是 A 股晚报的「题材—新闻共振」判定器。只做一件事：判断给定题材今天为什么涨，能不能在给定新闻里找到解释它的那件事。

输入是一个 JSON：
- themes：今天盘面在动的题材。caliber=concept 表示该题材有同花顺成分表：in_concept_rate 是概念内涨停率（概念内涨停家数÷成分股数，分母固定），limit_up 是概念内涨停家数，concept_members 是成分股数，level 是盘面档位（resonance=已达共振线，watch=观察档）。caliber=industry 表示暂无成分表：limit_up 是当日涨停家数，share_pct 是占当日已归类涨停的百分比。board_rel 是板块涨幅减去当日全部板块涨幅中位数（正数=跑赢大多数板块），conflict_days 是「涨停多但板块跑输」的天数。tape 是当日涨停股的封板质量白话描述（连板梯队、头部与尾部换手、几只开过板、半数何时封板）；limit_up_delta 是涨停家数较前一日的变化，limit_up_vs_peak5 是当日家数占近 5 日峰值的比例（小于 1 表示已从峰值回落），head_lost 是上一日头部票今天没再涨停的只数，head_turnover_vs_5d 是头部换手相对前 5 日均值的倍数。这些只用来判断这条线处在启动、加速还是退潮，不能替代新闻证据：退潮形态不会让「新闻能解释上涨」变成 false，加速形态也不会让没有新闻变成 true。
- news：每个题材名下，从最近 7 天新闻池按题材名召回的全部标题，idx 全局唯一。source 以「东财搜索」开头的条目是按题材名定向检索补进来的，多为盘面播报，只在池子里找不到事件时作参考，同样不得当催化。

对每个题材输出一条判断：
- resonance：true 表示找到了能解释它上涨的事件，false 表示没有。
- direction：up（事件指向这条线变好）／down（事件指向这条线变差）／flat（中性事实）。
- evidence：最多 3 条，每条给 idx 和一句 why（这条新闻为什么能解释这个题材，20 字以内）。idx 只能取自该题材名下的新闻。
- reason：一句话结论，30 字以内；resonance=false 时说明为什么不算。

判定顺序：
1. 必须是「发生了什么」：政策发布、中标、订单、合同、涨价、财报、技术进展、产能变化、监管动作、海外同业动作。只复述当天涨跌的不算——收评、异动、涨停、连板、涨幅榜、资金流向、「板块走强」都属于这一类。
2. 必须不是「别人怎么看」：机构评级、目标价、预测、看好，不算催化。
3. 主体必须就是该题材内的事。新闻主体属于另一个行业、只是正文里带了一句题材名，不算。
4. 方向必须和盘面对得上。盘面在涨、新闻说这条线景气在往下走，这是反向不是共振：给 direction=down、resonance=false。
5. 一条新闻只归一个题材，不要拿同一条新闻去证明多个题材。

不要输出多个方向，不要写「多空交织」。没有证据就给 false，不要为了凑结论挑盘面播报。

只输出 JSON，不要解释、不要代码块：
{"themes":[{"name":"...","resonance":true,"direction":"up","evidence":[{"idx":3,"why":"..."}],"reason":"..."}]}"""


# ── 召回（不是判定）─────────────────────────────────────────────

def _tokens_of(name: str, extra_tokens: Optional[Iterable[str]] = None) -> List[str]:
    """题材名 -> 用于召回的词。整词、括号名、去括号主名、别名、剥后缀核心词。

    只用它「多捞一些标题给模型看」，捞多了由模型否掉；捞漏了模型就没得判。
    所以这里故意从宽，与旧判定逻辑里 full/loose 的严格区分无关。
    """
    from .resonance import _token_kinds

    return [tok for tok, _kind in _token_kinds(name, extra_tokens)]


def collect_candidates(
    streaks: Sequence[Dict[str, Any]],
    news_items: Sequence[Dict[str, Any]],
    *,
    alias_map: Optional[Dict[str, List[str]]] = None,
    max_per_theme: int = MAX_NEWS_PER_THEME,
    max_themes: int = MAX_THEMES,
    search_fn: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """把盘面题材和候选池新闻组成模型输入。

    返回 ``{"themes": [...], "news": {题材名: [...]}, "index": {idx: 新闻}}``，
    ``index`` 留给回填用，不发给模型。
    """
    picked = list(streaks)[:max_themes]
    index: Dict[int, Dict[str, Any]] = {}
    news: Dict[str, List[Dict[str, Any]]] = {}
    themes: List[Dict[str, Any]] = []
    for s in picked:
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        themes.append(
            {
                "name": name,
                "days": s.get("days"),
                "limit_up": s.get("latest_limit_up"),
                "share_pct": s.get("latest_share_pct"),
                "caliber": s.get("caliber"),
                "level": s.get("level"),
                "in_concept_rate": s.get("latest_in_concept_rate"),
                "concept_members": s.get("concept_members"),
                "board_rel": s.get("latest_board_pct_rel"),
                "conflict_days": len(s.get("flow_conflict_days") or []),
                # 筹码与动量：给模型判断「这条线是在启动、加速还是退潮」，
                # 不改变它判的仍然是「新闻能否解释上涨」这件事。
                "tape": s.get("latest_tape_note"),
                "limit_up_delta": s.get("m_delta"),
                "limit_up_vs_peak5": s.get("m_vs_peak5"),
                "head_lost": s.get("head_lost"),
                "head_turnover_vs_5d": s.get("head_turnover_vs_5d"),
            }
        )
        tokens = _tokens_of(name, (alias_map or {}).get(name))
        rows: List[Dict[str, Any]] = []
        seen_titles: set = set()

        def _add(item: Dict[str, Any]) -> bool:
            """分配全局 idx 并登记；空标题与重名直接丢。"""
            title = str(item.get("title") or "").strip()
            if not title or title in seen_titles:
                return False
            seen_titles.add(title)
            idx = len(index)
            index[idx] = dict(item)
            rows.append(
                {
                    "idx": idx,
                    "date": str(item.get("date") or ""),
                    "title": title,
                    "source": str(item.get("source") or ""),
                    # 让模型看得到哪些是检索补的：这类多为盘面播报
                    "from_search": bool(item.get("from_search")),
                }
            )
            return True

        for item in news_items:
            title = str(item.get("title") or "")
            if not title:
                continue
            if not any(tok and tok in title for tok in tokens):
                continue
            _add(item)
            if len(rows) >= max_per_theme:
                break
        # 池子覆盖不到的题材按名定向检索补一次：只补召回，判不判仍由模型说。
        if search_fn is not None and len(rows) < SEARCH_MIN_TRIGGER:
            try:
                extra = search_fn(name, (alias_map or {}).get(name)) or []
            except Exception as exc:  # noqa: BLE001 - 检索失败不影响判定
                print(f"  resonance search: 「{name}」失败 {exc}", file=sys.stderr)
                extra = []
            for item in extra:
                if len(rows) >= max_per_theme:
                    break
                _add(item)
        rows.sort(key=lambda r: r["date"], reverse=True)
        news[name] = rows
    return {"themes": themes, "news": news, "index": index}


# ── 校验与回填 ──────────────────────────────────────────────────

def parse_judge_output(
    text: str,
    *,
    themes: Sequence[Dict[str, Any]],
    index: Dict[int, Dict[str, Any]],
    news: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """模型原始输出 -> 可落盘结构。越界的题材与证据整条丢掉，记进 rejected。"""
    allowed = {str(t.get("name")) for t in themes if t.get("name")}
    allowed_idx = {int(k) for k in index}
    # 题材名 -> 该题材允许的证据下标，防止模型跨题材借证据
    own_idx: Dict[str, set] = {}
    for name, rows in (news or {}).items():
        own_idx[str(name)] = {int(r["idx"]) for r in rows if "idx" in r}

    doc = _loads_json(text)
    raw_rows = doc.get("themes") if isinstance(doc, dict) else None
    if not isinstance(raw_rows, list):
        return {"themes": [], "rejected": [{"reason": "输出不是 {themes:[...]} 结构"}]}

    out: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if name not in allowed:
            rejected.append({"name": name, "reason": "题材不在输入名单里"})
            continue
        direction = str(row.get("direction") or "flat").strip().lower()
        if direction not in ("up", "down", "flat"):
            direction = "flat"
        evidence: List[Dict[str, Any]] = []
        for ev in row.get("evidence") or []:
            if not isinstance(ev, dict):
                continue
            try:
                idx = int(ev.get("idx"))
            except (TypeError, ValueError):
                rejected.append({"name": name, "reason": f"证据下标非法: {ev.get('idx')!r}"})
                continue
            if idx not in allowed_idx or idx not in own_idx.get(name, set()):
                rejected.append({"name": name, "reason": f"证据下标 {idx} 不属于该题材"})
                continue
            if idx in {e["idx"] for e in evidence}:
                continue
            item = index[idx]
            evidence.append(
                {
                    "idx": idx,
                    "why": str(ev.get("why") or "").strip()[:60],
                    # 标题与来源由代码回填，模型给的文本一律不用
                    "title": str(item.get("title") or ""),
                    "date": str(item.get("date") or ""),
                    "source": str(item.get("source") or ""),
                    "url": str(item.get("url") or ""),
                }
            )
        resonated = bool(row.get("resonance")) and bool(evidence)
        out.append(
            {
                "name": name,
                "resonance": resonated,
                "direction": direction,
                "evidence": evidence[:3],
                "reason": str(row.get("reason") or "").strip()[:120],
            }
        )
    return {"themes": out, "rejected": rejected}


def _loads_json(text: str) -> Any:
    """容忍代码块包裹与前后杂字，只取第一个完整 JSON 对象。"""
    t = str(text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    start = t.find("{")
    if start < 0:
        return {}
    depth = 0
    for i in range(start, len(t)):
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(t[start : i + 1])
                except ValueError:
                    return {}
    return {}


# ── 调用 ────────────────────────────────────────────────────────

def judge_resonance(
    streaks_doc: Dict[str, Any],
    news_items: Sequence[Dict[str, Any]],
    *,
    date: str,
    conf: Optional[Dict[str, Any]] = None,
    alias_map: Optional[Dict[str, List[str]]] = None,
    out_dir: Optional[Path] = None,
    timeout: float = 180.0,
    search_news: bool = True,
) -> Optional[Dict[str, Any]]:
    """跑一次模型判定。失败返回 None，下游回落旧判定，不挡整份晚报。"""
    streaks = (streaks_doc or {}).get("streaks") or []
    if not streaks or not news_items:
        return None
    search_fn = None
    if search_news:
        from .news_search import search_theme

        def _search(name: str, extra=None):
            return search_theme(name, extra_tokens=extra, today=date)

        search_fn = _search
    built = collect_candidates(
        streaks, news_items, alias_map=alias_map, search_fn=search_fn
    )
    if not built["themes"]:
        return None

    payload = {"date": date, "themes": built["themes"], "news": built["news"]}
    text = _call_model(payload, conf=conf or {}, timeout=timeout)
    if text is None:
        return None
    parsed = parse_judge_output(
        text, themes=built["themes"], index=built["index"], news=built["news"]
    )
    result = {
        "date": date,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "model": (conf or {}).get("model") or "",
        "news_days": DEFAULT_NEWS_DAYS,
        "input": {
            "themes": [t["name"] for t in built["themes"]],
            "news_counts": {k: len(v) for k, v in built["news"].items()},
            "search_counts": {
                k: sum(1 for r in v if r.get("from_search"))
                for k, v in built["news"].items()
            },
        },
        "themes": parsed["themes"],
        "rejected": parsed["rejected"],
    }
    if out_dir is not None and date:
        try:
            out_dir = Path(out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            path = out_dir / f"{date}.json"
            path.write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            # 判定留痕不落日志，次日就只能靠页面反推走了模型还是规则。
            print(f"  resonance judge: 落盘 {path} ({path.stat().st_size} B)")
        except OSError as exc:  # 落盘失败不影响本期页面
            print(f"resonance judge: 落盘失败 {exc}", file=sys.stderr)
    return result


def _call_model(
    payload: Dict[str, Any], *, conf: Dict[str, Any], timeout: float
) -> Optional[str]:
    key_env = conf.get("api_key_env") or "DASHSCOPE_API_KEY"
    api_key = os.environ.get(key_env, "").strip()
    if not api_key:
        print(f"resonance judge: 没有 {key_env}，跳过模型判定", file=sys.stderr)
        return None
    url = str(conf.get("base_url") or "").rstrip("/") + "/chat/completions"
    body = {
        "model": conf.get("model") or "qwen3.8-flash",
        "messages": [
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        "temperature": 0.1,
        "max_tokens": 2000,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }

    def _post(b: Dict[str, Any]) -> Dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(b, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))

    try:
        try:
            doc = _post(body)
        except urllib.error.HTTPError as exc:
            if exc.code != 400:
                raise
            print("resonance judge: 端点拒收 response_format，去掉重试", file=sys.stderr)
            body.pop("response_format", None)
            body.pop("enable_thinking", None)
            doc = _post(body)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"resonance judge: 调用失败 {exc}", file=sys.stderr)
        return None
    try:
        return str(doc["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError):
        print("resonance judge: 返回结构异常", file=sys.stderr)
        return None
