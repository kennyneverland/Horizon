"""隔夜快讯：只负责召回原文，不判断哪条重要、不做题材映射。

为什么单独一个模块：S3 原先只有油价一项，地缘事件一直是「有设想、无实现」。
2026-12-11 实测确认外部源可用，于是补上这一行。但这一版只做**提示**——用户
同日裁定「先做提示，不带映射」，所以这里不产出「影响油运／军工」这类结论，
也不推个股。

取数口径（2026-12-11 本机实测，三路均 200）：

- 新浪财经 7×24 ``zhibo.sina.com.cn/api/zhibo/feed``：取 ``tag`` 含「国际」
  「宏观」「央行」的条目，秒级时间，单页 50 条、约覆盖 40 分钟，按页回溯到窗口边界；
- 金十 ``flash-api.jin10.com/get_flash_list``：取 ``important == 1`` 的条目；
- 华尔街见闻 ``api-one-wscn.awtmt.com``：取 ``score >= 2`` 的条目。

筛选全部来自**源站自己的标记**，不自造词表：同一天实测「新加坡海峡时报指数」
会被「海峡」误命中，而「国际」标签里也混着日本国债、韩国 KOSPI 这类行情播报。

**为什么把挑选交给模型**：2026-12-11 试过两版排序，都不成立——

- 纯按跨源命中排：指数与收益率被三源同时引用是常态，把「俄罗斯无人机袭击
  第聂伯罗」这类只有一两家报的事件挤出前三；
- 再加一层「数据播报降权」：非播报的条目浮上来，头一条变成「刘海星会见法国
  外长」这种对开盘没有信息量的外交礼节。

两种启发式都在猜「什么算重要」，而这件事本来就该由判断承担。所以本模块只
输出候选（按跨源命中、时间排序），由 ``orchestrator`` 调一次模型挑出真正值得
一提的一两句。这里多做的只有去重与截断，不参与取舍。

已知限制：金十与见闻的接口只给首页（20／50 条，覆盖约 1–2 小时），隔夜窗口
主要靠新浪分页撑起来。若三路全失败，返回空 dict，早报少印这一行，不报错。
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/[filtered: mount info] Safari/537.36"
)

_SINA_FEED = "https://zhibo.sina.com.cn/api/zhibo/feed"
_JIN10_FEED = "https://flash-api.jin10.com/get_flash_list"
_WSCN_FEED = "https://api-one-wscn.awtmt.com/apiv1/content/lives"

#: 新浪侧的分类标记。这三个都算「外部/宏观」，不含「市场」「公司」。
_SINA_TAGS = ("国际", "宏观", "央行")
_SINA_PAGE_SIZE = 50
#: 单页约 40 分钟，12 页 ≈ 8 小时；再多会让早报多等十几秒。
_SINA_MAX_PAGES = 12

_JIN10_MIN_IMPORTANT = 1
_WSCN_MIN_SCORE = 2

#: 同事件判定：字符二元组 Jaccard。0.35 是 2026-12-11 用「台指收跌 5.31%」
#: 的三源报道调的——同一件事的三家措辞差异很大，阈值再高就合不到一起。
_SIMILAR = 0.35
#: 交给模型看的候选上限。再多会稀释注意力，也拉长提示词。
MAX_CANDIDATES = 20
#: 候选单条的字数上限。
_MAX_CHARS = 110
#: 默认窗口：覆盖 A 股收盘后到早报生成。
DEFAULT_HOURS = 14


def _get_json(url: str, headers: Optional[Dict[str, str]] = None,
              timeout: float = 12.0) -> Any:
    """GET 一次并解析 JSON。任何异常都向上抛，由调用方决定是否留空。"""
    merged = {"User-Agent": UA, "Accept": "*/*"}
    merged.update(headers or {})
    request = urllib.request.Request(url, headers=merged)
    raw = urllib.request.urlopen(request, timeout=timeout).read()
    return json.loads(raw.decode("utf-8", "replace"))


def _clean(text: Any) -> str:
    """去 HTML 标签与多余空白。快讯正文常带 ``<p>``。"""
    plain = re.sub(r"<[^>]+>", "", str(text or ""))
    plain = plain.replace("\u3000", " ")
    return re.sub(r"\s+", " ", plain).strip()


def _short(text: str) -> str:
    """压到一行。超过上限就截断并补省略号，不硬凑字数。"""
    if len(text) <= _MAX_CHARS:
        return text
    return text[:_MAX_CHARS].rstrip("，,、；; ") + "…"


def _bigrams(text: str) -> set:
    """字符二元组集合。只留汉字、字母、数字，标点与空白不参与比较。"""
    kept = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
    if len(kept) < 2:
        return set()
    return {kept[i:i + 2] for i in range(len(kept) - 1)}


def _similar(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


#: 只取**带小数**的数字当指纹。整数会误合：日本「10 年期」与「2 年期」国债
#: 收益率共享「10」这种整数，但那是两条不同的行情。带小数的报价（5.31%、
#: 36814.39 点）同一天重复出现的概率极低，反而能认出措辞完全不同的同一件事。
_DECIMAL_RE = re.compile(r"\d+\.\d+")


def _decimals(text: str) -> set:
    return {match.group(0) for match in _DECIMAL_RE.finditer(text)}


def _same_event(text_a: str, text_b: str, grams_a: set, grams_b: set) -> bool:
    """两条快讯是不是同一件事。

    两条判据取并集：措辞够像（二元组 Jaccard），或者共享同一个带小数的报价。
    后者是为「台湾加权指数」与「台交所加权股价指数」这类改写准备的——同一个
    5.31%，两家媒体能写出完全不同的主语。

    判定只影响去重：判松了最多多给模型一条候选，判紧了才是漏。所以取宽。
    """
    if _similar(grams_a, grams_b) >= _SIMILAR:
        return True
    return bool(_decimals(text_a) & _decimals(text_b))


def overlap(a: str, b: str) -> float:
    """两段文字的字面重合度，用于校验模型写出的话能不能对上候选原文。

    这是**校验**不是判断：只回答「这句话是不是从这些候选里来的」，不评价
    写得好不好。阈值取得很低，只为挡住完全凭空生成的句子。
    """
    return _similar(_bigrams(a), _bigrams(b))


#: note 的字数上限。渲染层还要加「隔夜要闻：」前缀，一句太长会挤掉后面的行。
MAX_NOTE_CHARS = 80
#: 与候选的字面重合下限。取 0.10 是为了只挡凭空生成——模型会改写措辞，
#: 阈值抬高会把正常改写也判掉。2026-12-11 用当天的真实候选标定。
MIN_NOTE_OVERLAP = 0.10


def validate_note(note: Any, picks: Any,
                  candidates: List[Dict[str, Any]]) -> str:
    """校验模型给的那一句，通过则返回它，否则返回空串。

    只做三件事：编号是否落在候选范围内、长度是否合规、这句话是不是从被选中
    的候选里长出来的。**不评价写得好不好**——那是模型自己的事，代码越界去
    改就会退回到用规则替代判断。
    """
    text = str(note or "").strip()
    if not text or not isinstance(picks, list):
        return ""
    valid = [
        p for p in picks
        if isinstance(p, int) and not isinstance(p, bool) and 0 <= p < len(candidates)
    ]
    if not valid:
        return ""
    if len(text) > MAX_NOTE_CHARS:
        return ""
    chosen = " ".join(str(candidates[i].get("text") or "") for i in valid)
    if overlap(text, chosen) < MIN_NOTE_OVERLAP:
        return ""
    return text


def _sina_items(cutoff: datetime) -> List[Dict[str, Any]]:
    """新浪 7×24：按 tag 召回，按页回溯到 ``cutoff``。"""
    rows: List[Dict[str, Any]] = []
    for page in range(1, _SINA_MAX_PAGES + 1):
        url = (f"{_SINA_FEED}?page={page}&page_size={_SINA_PAGE_SIZE}"
               "&zhibo_id=152&tag_id=0&dire=f&dpc=1")
        payload = _get_json(url, {"Referer": "https://finance.sina.com.cn/7x24/"})
        feed = (((payload or {}).get("result") or {}).get("data") or {}).get("feed") or {}
        batch = feed.get("list") or []
        if not batch:
            break
        oldest: Optional[datetime] = None
        for item in batch:
            stamp = _parse_sina_time(item.get("create_time"))
            if stamp is None:
                continue
            oldest = stamp if oldest is None or stamp < oldest else oldest
            if stamp < cutoff:
                continue
            names = {str((tag or {}).get("name") or "") for tag in (item.get("tag") or [])}
            if not names & set(_SINA_TAGS):
                continue
            text = _clean(item.get("rich_text"))
            if not text:
                continue
            rows.append({"time": stamp, "text": text, "source": "新浪财经"})
        # 这一页最老一条已经越过窗口，后面只会更老。
        if oldest is None or oldest < cutoff:
            break
    return rows


def _jin10_items(cutoff: datetime) -> List[Dict[str, Any]]:
    """金十：只取 ``important == 1``。接口只给首页，覆盖约一小时。"""
    payload = _get_json(
        f"{_JIN10_FEED}?channel=-8200&vip=1",
        {"x-app-id": "bVBF4FyRTn5NJF5n", "x-version": "1.0.0",
         "Referer": "https://www.jin10.com/"},
    )
    rows: List[Dict[str, Any]] = []
    for item in (payload or {}).get("data") or []:
        try:
            important = int(item.get("important") or 0)
        except (TypeError, ValueError):
            important = 0
        if important < _JIN10_MIN_IMPORTANT:
            continue
        stamp = _parse_sina_time(item.get("time"))
        if stamp is None or stamp < cutoff:
            continue
        text = _clean((item.get("data") or {}).get("content"))
        if not text:
            continue
        rows.append({"time": stamp, "text": text, "source": "金十"})
    return rows


def _wscn_items(cutoff: datetime) -> List[Dict[str, Any]]:
    """华尔街见闻：只取 ``score >= 2``。``display_time`` 是秒级时间戳。"""
    payload = _get_json(f"{_WSCN_FEED}?channel=global-channel&client=pc&limit=50")
    rows: List[Dict[str, Any]] = []
    for item in ((payload or {}).get("data") or {}).get("items") or []:
        try:
            score = int(item.get("score") or 0)
        except (TypeError, ValueError):
            score = 0
        if score < _WSCN_MIN_SCORE:
            continue
        stamp = _parse_epoch(item.get("display_time"))
        if stamp is None or stamp < cutoff:
            continue
        text = _clean(item.get("content_text") or item.get("title"))
        if not text:
            continue
        rows.append({"time": stamp, "text": text, "source": "华尔街见闻"})
    return rows


def _parse_sina_time(value: Any) -> Optional[datetime]:
    """``"2026-12-11 13:13:25"`` → naive 北京时间。"""
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def _parse_epoch(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(int(value))
    except (TypeError, ValueError, OSError):
        return None


def merge_clusters(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把同一件事的多源报道并成一条，记下命中源数。

    贪心聚类：按时间旧→新过一遍，与已有簇比对相似度，够像就并入。
    保留**最早**的那条原文——同一件事的首次报道信息量最大，后续快讯多是补数字。

    排序只用两个客观量：跨源命中多在前，同源数则时间新在前。**不做重要性
    判断**，那是模型的活。
    """
    clusters: List[Dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: r["time"]):
        grams = _bigrams(row["text"])
        for cluster in clusters:
            if _same_event(row["text"], cluster["text"], grams, cluster["grams"]):
                cluster["sources"].add(row["source"])
                break
        else:
            clusters.append({
                "time": row["time"],
                "text": row["text"],
                "sources": {row["source"]},
                "grams": grams,
            })
    for cluster in clusters:
        cluster.pop("grams", None)
    clusters.sort(key=lambda c: (-len(c["sources"]), -c["time"].timestamp()))
    return clusters


def fetch_event_flash(hours: float = DEFAULT_HOURS) -> Dict[str, Any]:
    """取隔夜快讯候选。三路都失败时返回空 dict，早报少印这一行。

    Args:
        hours: 回溯窗口。早报在北京 07:00–09:00 生成，默认 14 小时可覆盖
            A 股收盘后的全部时段。

    Returns:
        ``{"candidates": [{"i", "time", "text", "n"}], "as_of", "sources_ok"}``
        或 ``{}``。``candidates`` 已去重并按跨源命中排好，供模型挑选。
    """
    now = datetime.now()
    cutoff = now - timedelta(hours=hours)
    rows: List[Dict[str, Any]] = []
    ok = 0
    for name, loader in (("新浪财经", _sina_items),
                         ("金十", _jin10_items),
                         ("华尔街见闻", _wscn_items)):
        try:
            got = loader(cutoff)
            ok += 1
            rows.extend(got)
            logger.info("Event flash %s: %d 条", name, len(got))
        except Exception as exc:  # noqa: BLE001 - 单源失败不影响其余两路
            logger.warning("Event flash %s 取数失败: %s", name, exc)

    if not rows:
        logger.warning("Event flash 三路均无可用条目，早报跳过这一行")
        return {}

    clusters = merge_clusters(rows)[:MAX_CANDIDATES]
    candidates = [
        {
            "i": index,
            "time": cluster["time"].strftime("%H:%M"),
            "text": _short(cluster["text"]),
            "n": len(cluster["sources"]),
            "sources": sorted(cluster["sources"]),
        }
        for index, cluster in enumerate(clusters)
    ]
    brief = {
        "candidates": candidates,
        "as_of": now.strftime("%m-%d %H:%M"),
        "sources_ok": ok,
        "total": len(rows),
    }
    logger.warning(
        "Event flash: %d 条候选（去重后 %d 条），源可用 %d/3，窗口 %.0fh",
        len(rows), len(candidates), ok, hours,
    )
    return brief
