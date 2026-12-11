# -*- coding: utf-8 -*-
"""题材名定向检索：补早报候选池覆盖不到的题材。

为什么需要：共振判定的新闻侧只从早报候选池（``news_pool``，约 500 条/日）里按
题材名捞标题。池子来自科技／财经抓取源，消费、周期类题材经常一条都没有——
2026-12-10 旅游板块 7 家涨停、是当日最强线之一，池子里「旅游」命中 0 条，
模型只能判「无新闻」。这不是模型错，是召回源的结构性盲区。

怎么补：按题材名去东财资讯搜索取最近 N 天、**标题命中**的报道，作为补充候选。
只补不替：早报池子里已有的优先，检索结果按标题去重后追加，并标 ``from_search``。

边界（写死，后续改动不得违背）：
- **只做召回，不做判定。** 判不判仍由模型按 ``JUDGE_PROMPT`` 说，这里不打分、
  不过滤方向。
- **检索到的绝大多数是盘面播报**（「概念午后走强」「异动拉升」）。2026-12-11 实测
  「量子科技」20 条里 19 条属这类，会被模型按 prompt 第 1 条否掉。它的价值有两个：
  一是捞到真事件（政策、订单、技术进展、海外同业动作），二是让页面能区分
  「没人讨论」和「只有播报」——后者本身就是纯资金驱动的证据。
- 单题材最多 ``SEARCH_LIMIT`` 条；失败返回空列表并打日志，**不重试、不挡出报**。
- 检索源是东财公开搜索接口，与 ``event_flash`` 一样属外部源，可用性不保证。
  取不到时下游应回落「未找到相关报道」，不得写成「没有新闻」。
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date as _date
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

from .resonance import _token_kinds, classify_news

SEARCH_URL = "https://search-api-web.eastmoney.com/search/jsonp"
SEARCH_LIMIT = 10
DEFAULT_DAYS = 7
TIMEOUT = 8.0

_EM_TAG = re.compile(r"</?em>")
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"


def _strip_em(text: Any) -> str:
    """东财用 ``<em>`` 标命中词，去掉标签但保留文字。"""
    return _EM_TAG.sub("", str(text or "")).strip()


def build_url(keyword: str, *, page_size: int = 20) -> str:
    """拼检索地址。``sort=default`` 是相关度排序——按时间排会退化成正文全文匹配。"""
    param = {
        "uid": "",
        "keyword": keyword,
        "type": ["cmsArticleWebOld"],
        "client": "web",
        "clientType": "web",
        "clientVersion": "curr",
        "param": {
            "cmsArticleWebOld": {
                "searchScope": "default",
                "sort": "default",
                "pageIndex": 1,
                "pageSize": page_size,
                "preTag": "",
                "postTag": "",
            }
        },
    }
    query = urllib.parse.urlencode(
        {
            "cb": "cb",
            "param": json.dumps(param, ensure_ascii=False, separators=(",", ":")),
        }
    )
    return SEARCH_URL + "?" + query


def parse_jsonp(raw: str) -> List[Dict[str, Any]]:
    """把 JSONP 拆成条目列表；结构认不出返回空列表（不猜）。"""
    text = str(raw or "")
    left, right = text.find("("), text.rfind(")")
    if left < 0 or right <= left:
        return []
    try:
        doc = json.loads(text[left + 1 : right])
    except ValueError:
        return []
    items = ((doc or {}).get("result") or {}).get("cmsArticleWebOld")
    if not isinstance(items, list):
        return []
    return [it for it in items if isinstance(it, dict)]


def _fetch(url: str, timeout: float) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": _UA, "Referer": "https://so.eastmoney.com/"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def search_theme(
    theme_name: str,
    *,
    extra_tokens: Optional[Sequence[str]] = None,
    days: int = DEFAULT_DAYS,
    limit: int = SEARCH_LIMIT,
    timeout: float = TIMEOUT,
    today: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """按题材名检索，返回窗口内**标题命中**的条目（最新在前）。

    标题必须含题材名或其别名／剥后缀核心词——检索是全文匹配，正文提一句的
    新闻太多（搜「量子科技」会返回合肥科漂、可控核聚变），不卡标题就没法用。
    """
    name = str(theme_name or "").strip()
    if not name:
        return []
    tokens = [tok for tok, _kind in _token_kinds(name, extra_tokens)]
    if not tokens:
        return []
    base = str(today or _date.today().isoformat())[:10]
    try:
        cutoff = (datetime.strptime(base, "%Y-%m-%d") - timedelta(days=days)).date()
    except ValueError:
        cutoff = _date.today() - timedelta(days=days)

    try:
        raw = _fetch(build_url(name), timeout)
    except Exception as exc:  # noqa: BLE001 - 外部源，失败只降级
        print(f"news_search: 「{name}」检索失败 {type(exc).__name__}: {exc}", file=sys.stderr)
        return []

    out: List[Dict[str, Any]] = []
    seen = set()
    for it in parse_jsonp(raw):
        title = _strip_em(it.get("title"))
        if not title or title in seen:
            continue
        if not any(tok in title for tok in tokens):
            continue
        stamp = str(it.get("date") or "").strip()
        day = stamp[:10]
        try:
            if datetime.strptime(day, "%Y-%m-%d").date() < cutoff:
                continue
        except ValueError:
            continue
        seen.add(title)
        out.append(
            {
                "title": title,
                "date": day,
                "url": str(it.get("url") or "").strip(),
                # 源标签写明是检索补的，页面与留痕都能看出它不是早报池子里的
                "source": "东财搜索" + (f"/{_strip_em(it.get('mediaName'))}" if it.get("mediaName") else ""),
                "from_search": True,
                "news_kind": classify_news(title),
                "excerpt": _strip_em(it.get("content"))[:120],
            }
        )
        if len(out) >= limit:
            break
    return out


def merge(
    pooled: Sequence[Dict[str, Any]],
    found: Sequence[Dict[str, Any]],
    *,
    limit: int,
) -> List[Dict[str, Any]]:
    """早报池子的条目优先，检索结果按标题去重后补在后面。"""
    out: List[Dict[str, Any]] = []
    seen = set()
    for item in list(pooled) + list(found):
        title = str((item or {}).get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        out.append(item)
        if len(out) >= limit:
            break
    return out
