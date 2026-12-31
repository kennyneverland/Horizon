"""The evening brief's three buckets, read back by the next morning's digest.

The evening brief answers "where is the money going tomorrow" with three named
buckets — 主线 (running, with continuity), 活跃 (moved today, unproven) and
潜伏 (not moved yet, structure ready; not a next-day candidate). The digest answers "what
happened", and it answers it from headline wording alone. The two never met:
on 2026-11-19 the brief named six themes and the 11-20 digest touched one of
them, because a theme the brief called a 主线 only reaches the digest when that
morning happens to carry a matching story.

So the brief is read back here. The page the brief already publishes carries a
``next-day-brief`` JSON block; this module fetches the most recent one before
today and hands the three buckets to the digest, which crosses them with the
day's stories. Nothing here decides anything: it is the same lookup discipline
as the theme index, and a missing page simply means the digest runs as before.

Two things the block is *not* used for. It does not replace the digest's theme
match — a name list from yesterday is not a match for today's headline. And it
does not turn 潜伏 into recommendations: those are stocks that have not moved,
and presenting them as tomorrow's buys is the one reading the brief itself
refuses to make.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from datetime import date as _date
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .theme_key import unescape_markdown_label

try:  # 包内导入
    from . import session as _session
except ImportError:  # 以单文件方式导入（脚本、独立用例）
    import session as _session  # type: ignore[no-redef]

logger = logging.getLogger(__name__)

BRIEF_URL = "https://kennyneverland.github.io/Horizon/post-market/{date}.html"
BLOCK_RE = re.compile(
    r'<script[^>]*id="next-day-brief"[^>]*>(.*?)</script>', re.S
)
# 回看几天。周末只需 3 天，这个上限是给长假的。
#
# 2027 年春节 2/5（周五）至 2/13（周六）放假，2/14 周日调休上班但 A 股不开市，
# 2/15 周一开市，节前最后一个交易日是 2/4——相隔 11 天。所以 5 天不够，10 天
# 也不够：10 天只回到 2/5，那天是休市日，站点上没有可读的晚报。取 12，在
# 11 天之外留一天余量；国庆 7 天假只需 8 天，同样覆盖。
#
# 回看越远，拿到的那份晚报越旧。这件事不靠上限控制，靠页面上的来源日期：
# render_matrix 已经把「据 X 月 X 日晚报」印在块头，读者自己看得见是哪一天的
# 判断，不需要这里替它猜「多久以前还算数」。
LOOKBACK_DAYS = 12
# 2026-11-29 晚报把「蓄势」改名「潜伏」：那一池本来就不是次日热点候选。
# 早报要回看前几个交易日的页面，那些页面还是旧词，所以读取端两个词都认，
# 统一归到「潜伏」，否则改名当天早报的潜伏类会整块消失。
BUCKET_ALIAS = {"蓄势": "潜伏"}
BUCKET_ORDER = ("主线", "活跃", "潜伏")
# 晚报「潜伏」用的是板块名，早报用的是连板网题材库的名字，两套口径字面不通。
# 这张表只收两类对应：晚报自己写明了的（「轻工制造（对应当日题材 家电）」），
# 和一边确实包含另一边的（光刻机 ⊂ 半导体设备）。联想性的对应一律不收——
# 把「通用设备」认成「机器人」会把「无新消息」误报成「有覆盖」，那是假证据。
_BUCKET_BRIDGE = {
    "轻工制造": ("家电", "家用电器"),
    "光刻机（胶）": ("半导体设备", "光刻机"),
    # 下面四条是产业链的上下位，不是联想：晚报点的是产业线（芯片、算力），
    # 早报的题材标签是这条线上的具体环节（设备、封测、液冷、光模块）。不收
    # 它们，「新苗头」会把晚报已经点过的线全部重报一遍——2026-11-20 那行 19
    # 个里有 15 个是这么来的。宽泛且跨行业的标签（阿里概念、蚂蚁金服概念）
    # 仍然不收：它们不对应某一条线，硬归就是造假证据。
    "芯片": ("半导体", "半导体设备", "集成电路", "集成电路制造", "先进封装", "封测"),
    "算力": (
        "数据中心", "AIDC", "云计算", "液冷服务器", "CPO", "光模块",
        "英伟达", "算力租赁",
    ),
    "多元金融": ("证券", "银行", "保险"),
    "AI应用(AI视频)": ("AI智能体", "智能体", "垂直应用软件", "AI视频"),
}
_NOISE_RE = re.compile(r"[（(][^）)]*[）)]|\s+")


def _fold(text: Any) -> str:
    """Drop brackets, spaces and the 概念/板块 suffix so two names can be compared."""
    out = _NOISE_RE.sub("", unescape_markdown_label(text))
    for suffix in ("概念", "板块", "指数", "行业"):
        if out.endswith(suffix) and len(out) > len(suffix) + 1:
            out = out[: -len(suffix)]
    return out.strip()


def _shift(day: str, back: int) -> str:
    try:
        base = _date.fromisoformat(day)
    except ValueError:
        return ""
    return (base - timedelta(days=back)).isoformat()


def _get(url: str, timeout: float = 20.0) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; HorizonDigest/1.0; "
                "+https://github.com/kennyneverland/Horizon)"
            ),
            "Accept-Encoding": "gzip",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            import gzip

            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def load(
    day: str,
    base: str = BRIEF_URL,
    lookback: int = LOOKBACK_DAYS,
    trading_day: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """The most recent brief published before ``day``, or None.

    ``day`` is the digest's own date. The brief for the previous session is what
    the reader saw last night, so the walk starts one day back and stops at the
    first page that carries the block — a Monday digest reaches back to Friday.

    ``trading_day`` says whether ``day`` itself is a session. On a day the market
    is closed there is no 「今天要关注什么」 to answer: the block would just read
    last night's brief back under a date that never opened (2026-11-28, a
    Saturday, did exactly that). Not passed, the calendar decides: weekends from
    the weekday, weekday holidays from ``session.opened`` — only the limit-up
    pool knows those, and the morning's opening block has already asked it.
    """
    if trading_day is None:
        try:
            trading_day = _date.fromisoformat(day).weekday() < 5
        except (TypeError, ValueError):
            trading_day = True
        # 星期几认不出工作日休市（元旦、国庆）。开盘块当天落了快照就是开市，
        # 没落才问一次东财——问不到（None）时维持星期几的判断，不替它下结论。
        if trading_day and _session.opened(day) is False:
            trading_day = False
    if not trading_day:
        logger.info("next-day brief skipped: %s is not a trading day", day)
        return None
    for back in range(1, lookback + 1):
        target = _shift(day, back)
        if not target:
            return None
        # 晚报周末不出（workflow 只跑周一到周五），周末那两天不用发请求。
        # 长假回看时省掉的不是一两次：2027 年春节那 11 天里有 4 天是周末，
        # 12 次请求降到 8 次。休市版页面即使存在也没有三类桶，跳过不影响结果。
        if _date.fromisoformat(target).weekday() >= 5:
            continue
        try:
            page = _get(base.format(date=target))
        except Exception as exc:  # noqa: BLE001 - a missing brief is not an error
            logger.info("next-day brief %s unavailable (%s)", target, exc)
            continue
        doc: Optional[Dict[str, Any]] = None
        match = BLOCK_RE.search(page)
        if match:
            try:
                parsed = json.loads(match.group(1))
            except ValueError as exc:
                logger.warning("next-day brief %s is not valid JSON: %s", target, exc)
                parsed = None
            if isinstance(parsed, dict):
                doc = parsed
        if doc is None:
            # 老页面没有 JSON 块。同一份内容就在页面上，按标题结构读一遍，
            # 这样新块上线之前发布的晚报也能用——回验不用等一天。
            doc = _parse_page(page)
        if doc is None:
            continue
        doc["_source_date"] = target
        doc["_gap_days"] = back
        return doc
    logger.info("no next-day brief found within %d days of %s", lookback, day)
    return None


def _related(late_theme: str, morning_theme: str) -> bool:
    """Whether a brief theme and a digest theme are the same line.

    Only two things count: the folded names match, or one contains the other.
    A bridge entry widens that for the buckets the brief labels with a sector
    name, and nothing else does — a wrong join here would credit the digest with
    covering a line it never touched.
    """
    a, b = _fold(late_theme), _fold(morning_theme)
    if not a or not b:
        return False
    if a == b:
        return True
    if a in b or b in a:
        return True
    for alias in _BUCKET_BRIDGE.get(late_theme, ()):  # exact key, not folded
        folded = _fold(alias)
        if folded and (folded == b or folded in b or b in folded):
            return True
    return False


_SECTION_RE = re.compile(
    r"<h2>\s*明日关注\s*·\s*(蓄势|潜伏|主线|活跃)\s*</h2>(.*?)(?=<h2>|<footer|</main>)",
    re.S,
)
_ITEM_RE = re.compile(r"<div class='wl'>(.*?)</div>\s*(?=<div class='wl'>|</div>|$)", re.S)
_H3_RE = re.compile(r"<h3>(.*?)</h3>", re.S)
_TAG_RE = re.compile(r"<span class='tag'>([^<]*)</span>")
_NAME_RE = re.compile(r"<span class='nm'>([^<]*)</span>")
_BADGE_RE = re.compile(r"^\s*(\d+)\s*家涨停\s*$")


def _parse_page(page: str) -> Optional[Dict[str, Any]]:
    """Read the three buckets out of a page that predates the JSON block.

    Same content, different carrier. The block is preferred because it carries
    the signal line and the stock tags verbatim; this reader exists so a brief
    published before the block shipped is still usable, and so a template change
    that breaks the block degrades to parsing rather than to nothing.
    """
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for bucket, body in _SECTION_RE.findall(page):
        rows = []
        for chunk in _ITEM_RE.findall(body):
            head = _H3_RE.search(chunk)
            if not head:
                continue
            raw = head.group(1)
            theme = re.sub(r"<[^>]+>", "", raw).strip()
            badge = ""
            tag = _TAG_RE.search(raw)
            if tag:
                badge = tag.group(1).strip()
                theme = theme[: -len(badge)].strip() if theme.endswith(badge) else theme
            if not theme:
                continue
            rows.append(
                {
                    "theme": theme,
                    "badge": badge if _BADGE_RE.match(badge) else badge,
                    "signal": "",
                    "stocks": [
                        {"name": name.replace(" ", "").strip(), "tag": ""}
                        for name in _NAME_RE.findall(chunk)
                        if name.strip()
                    ],
                }
            )
        if rows:
            buckets[BUCKET_ALIAS.get(bucket, bucket)] = rows
    if not buckets:
        return None
    return {"version": 0, "buckets": buckets, "blocked": []}


def carriers(doc: Optional[Dict[str, Any]], theme_name: str) -> Optional[Dict[str, Any]]:
    """晚报里这条题材的「市场载体」：涨停家数、龙头、逐只成员。

    早报的题材名来自新闻，晚报的题材名来自盘面，两套口径用 ``_related`` 对齐
    （同一套桥接，不另立标准）。对不上就返回 None——不跨题材搬运，是这一层
    唯一的硬约束。

    返回 ``{theme, count, leader, board, movers}``；``theme`` 是晚报那边的名字，
    渲染时要说清楚「市场载体（光刻机（胶）11 家涨停）」，否则读者不知道这个
    括号里的名字和本行标题不是一回事。
    """
    if not doc:
        return None
    leaders = doc.get("leaders") or []
    movers = doc.get("movers") or []
    hit = ""
    for row in leaders:
        if _related(str(row.get("theme") or ""), theme_name):
            hit = str(row.get("theme") or "")
            break
    if not hit:
        for row in movers:
            if _related(str(row.get("theme") or ""), theme_name):
                hit = str(row.get("theme") or "")
                break
    if not hit:
        return None
    lead = next((r for r in leaders if str(r.get("theme") or "") == hit), {})
    rows = [m for m in movers if str(m.get("theme") or "") == hit]
    return {
        "theme": hit,
        "count": lead.get("count"),
        "leader": str(lead.get("leader") or ""),
        "board": str(lead.get("board") or ""),
        "movers": rows,
    }


# 分档的对外叫法。内部 key 仍是「潜伏」：改 key 会让已落盘的
# data/focus_themes/*.json 全部读不到，只改渲染文案。
BUCKET_LABELS = {"主线": "主线", "活跃": "活跃", "潜伏": "蓄势"}


def buckets(doc: Optional[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """The three buckets as ``{bucket: [{theme, badge, stocks, signal}]}``."""
    if not doc:
        return {}
    raw = doc.get("buckets") or {}
    canon: Dict[str, List[Any]] = {}
    for key, rows in raw.items():
        canon.setdefault(BUCKET_ALIAS.get(str(key), str(key)), []).extend(rows or [])
    out: Dict[str, List[Dict[str, Any]]] = {}
    for bucket in BUCKET_ORDER:
        rows = []
        for row in canon.get(bucket) or []:
            if not isinstance(row, dict):
                continue
            theme = str(row.get("theme") or "").strip()
            if not theme:
                continue
            names: List[str] = []
            roles: List[str] = []
            tags: List[str] = []
            positions: List[Any] = []
            for s in row.get("stocks") or []:
                name = str(s.get("name") if isinstance(s, dict) else s).strip()
                if not name:
                    continue
                names.append(name)
                roles.append(str(s.get("role") or "").strip() if isinstance(s, dict) else "")
                # 晚报给每只票写了状态（「8天6板 · 量子科技」「首板 · 液冷服务器」），
                # 这是判断「条件成不成立」唯一的现成读数，过去整条丢掉了。
                tags.append(str(s.get("tag") or "").strip() if isinstance(s, dict) else "")
                positions.append(dict(s.get("pos") or {}) if isinstance(s, dict) else {})
            rows.append(
                {
                    "theme": theme,
                    "badge": str(row.get("badge") or "").strip(),
                    "signal": str(row.get("signal") or "").strip(),
                    "stocks": names,
                    # 主线内部的主攻／补涨，与 stocks 一一对齐。旧页面没有这一列，
                    # 缺省补空串，渲染时按主攻处理。
                    "roles": roles,
                    "tags": tags,
                    "positions": positions,
                    # 晚报给这条线写的成立条件（「首板晋级率提升至20%以上且板块
                    # 净流入」）。它一直在块里，是 cross 没往下传，读者才只看得到票。
                    "signal": str(row.get("signal") or "").strip(),
                }
            )
        if rows:
            out[bucket] = rows
    return out


# 前一日涨停票在关注题材里必须留下、排组末、标出来。这条规则早就写了，但只落在
# 早报自己的选股闸门（``enricher._order_by_gain``）上；这一块读的是晚报页面，
# 一条都没标。2026-12-10 的评估里，11 只关注票有 6 只前一日已涨停，全排在组首
# 或组中，读者会当成今天的新推荐去追高。
ZT_POOL_DIR = "zt_pool"
# 早报当天 09:45 前的封板快照。src/processing/opening.py 每跑一次写一份，
# 早报 09:45 后才成文，所以读它就是在读「今天开盘这半小时」。
OPENING_DIR = "opening"


def opening_snapshot(day: str, data_dir: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    """早报当天开盘窗口的封板快照，取不到就是 None。

    ``day`` 是早报自己的日期，不是晚报那天。文件缺失（早报没跑到那一步、
    非交易日）时返回 None，判定层退回「待盘中验证」，而不是把全部票当成没封。
    """
    if not day:
        return None
    base = Path(data_dir) if data_dir else Path("data")
    key = str(day).replace("-", "")
    path = base / OPENING_DIR / f"{key}.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def _early_sealed(snapshot: Optional[Dict[str, Any]]) -> Optional[Dict[str, int]]:
    """早盘已封板的票 → 连板数。快照缺失返回 None，不是空表。

    快照的 ``top_boards`` 只收 2 板以上的票（首板不进这个列表），所以
    「不在表里」对昨日未涨停的票说明不了任何事——那类票一律不判。
    """
    if snapshot is None:
        return None
    today = snapshot.get("today")
    if not isinstance(today, dict):
        return None
    # 2026-12-21：快照新增 09:45 全部封板票（含首板）；旧快照回退 top_boards。
    sealed_rows = today.get("sealed_open_rows")
    if isinstance(sealed_rows, list) and sealed_rows:
        out: Dict[str, int] = {}
        for row in sealed_rows:
            if not isinstance(row, dict):
                continue
            name = str(row.get("n") or "").strip()
            try:
                boards = int(row.get("lbc") or 1)
            except (TypeError, ValueError):
                boards = 1
            if name:
                out[name] = max(boards, 1)
        return out
    if "max_board" not in today:
        return None
    out = {}
    for row in today.get("top_boards") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        try:
            boards = int(row.get("lbc") or 0)
        except (TypeError, ValueError):
            boards = 0
        if name and boards >= 2:
            out[name] = boards
    return out


def _strip_board_label(tag: str) -> str:
    """剔掉标签里表示「昨日几板」的那一段，概念段保留。

    早报讲的是今天。晚报的涨停标签（「首板」「2板」「3连板」）落到早报里，
    会和早盘回执的「断板」正面冲突：同一只票前面说断板、后面说首板，读者
    没法判断今天到底封没封（2026-12-11 用户指出，属严重误解）。所以这类
    段一律不进早报，无论它出现在回执括号还是票后面。
    """
    parts = [p.strip() for p in str(tag or "").split("·") if p.strip()]

    def _is_board_label(part: str) -> bool:
        if not part.endswith("板"):
            return False
        head = part[:-1].replace("连", "")
        return head.isdigit() or head == "首"

    return "·".join(p for p in parts if not _is_board_label(p))



def _early_note(
    names: List[str],
    marks: Dict[str, int],
    sealed: Optional[Dict[str, int]],
    signal: str,
    tags: Optional[List[str]] = None,
):
    """早盘回执：这条线里昨日涨停的票，今早封没封。返回 (文本, 被点名的票)。

    只判「票在不在板上」这一类，因为它有直接读数。条件里的首板晋级率、
    板块净流入、是否大幅低开、有没有第二只涨停股，快照里都没有对应字段，
    一律写「待盘中验证」——不拿别的东西顶替，也不假装判过了。

    票的角色/资金标签并进同一个括号（2026-12-11 用户拍定）：原来回执写
    「华东重机 断板（昨首板）」、票单里又写「华东重机（首板·GPU）」，同一只票
    两处各说一次，读者只会问「到底封没封」。标签里与连板数重复的那一段
    （「首板」「2板」）要剔掉，否则会拼成「（昨首板·首板·GPU）」。
    """
    if not signal:
        return "", []
    if sealed is None:
        # 快照没取到：这条线里若真有昨日涨停的票，读者会关心今早封没封，
        # 但我们手上没有读数。宁可不印，也不写一句「待盘中验证」——读者
        # 不知道在等什么，还会把它当成结论（2026-12-12 用户指出）。
        waiting = [n for n in names if marks.get(n)]
        if waiting:
            logger.warning(
                "早盘回执缺快照：%s 的封板情况不印（%d 只昨日涨停票）",
                "、".join(waiting[:3]), len(waiting),
            )
        return "", []
    watched = [n for n in names if marks.get(n)]
    if not watched:
        # 这条线里昨日没有涨停的票，就没有可回执的对象。空着，不印。
        return "", []

    tag_of = {n: (tags[i] if tags and i < len(tags) else "") for i, n in enumerate(names)}

    def _prev(n: str) -> str:
        return "昨首板" if marks[n] <= 1 else f"昨 {marks[n]} 板"

    def _extra(n: str) -> str:
        return _strip_board_label(tag_of.get(n) or "")

    bits = []
    for n in watched:
        if n in sealed:
            state = f"已封 {sealed[n]} 板"
        else:
            state = f"断板（{_prev(n)}）"
        extra = _extra(n)
        if extra:
            if state.endswith("）"):
                state = state[:-1] + "·" + extra + "）"
            else:
                state = f"{state}（{extra}）"
        bits.append(f"{n} {state}")
    return "、".join(bits), watched



def limit_up_marks(day: str, data_dir: Optional[Any] = None) -> Dict[str, int]:
    """前一交易日涨停票 → 连板数。取不到就是空表，不猜。

    ``data/zt_pool/<date>.json`` 是收盘后落盘的涨停池，早报在次日凌晨读它，
    正好是「前一日涨停」的口径。文件缺失（新环境、非交易日）时返回空表，
    渲染层退回不标注，而不是把全部票当成涨停。
    """
    if not day:
        return {}
    base = Path(data_dir) if data_dir else Path("data")
    path = base / ZT_POOL_DIR / f"{day}.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    marks: Dict[str, int] = {}
    for row in document.get("rows") or []:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        try:
            boards = int(row.get("boards") or 1)
        except (TypeError, ValueError):
            boards = 1
        marks[name] = max(boards, 1)
    return marks


def _defer_limit_up(
    names: List[str], roles: List[str], tags: List[str], marks: Dict[str, int]
) -> "tuple[List[str], List[str], List[str]]":
    """涨停票挪到组末，其余保持晚报给的次序。

    roles、tags 与 names 一一对齐，重排必须带着走，否则「补涨」标注和票的状态
    会挂到别人头上。稳定排序：两组内部都保持原顺序。
    """
    padded = list(tags) + [""] * (len(names) - len(tags))
    pairs = list(zip(names, roles, padded))
    if not marks or not pairs:
        return names, roles, padded
    cool = [p for p in pairs if p[0] not in marks]
    hot = [p for p in pairs if p[0] in marks]
    ordered = cool + hot
    return [p[0] for p in ordered], [p[1] for p in ordered], [p[2] for p in ordered]


def cross(
    doc: Optional[Dict[str, Any]],
    morning_themes: Iterable[str],
    articles: Optional[Iterable[Any]] = None,
    data_dir: Optional[Any] = None,
    today: str = "",
    blocked: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Cross the brief's buckets with the themes the digest actually matched.

    Returns ``{"rows": [...], "fresh": [...], "source_date": str}``. Each row is
    one brief theme with the digest themes that answer to it and how many stories
    carried them; ``fresh`` is the digest's own themes that no bucket named —
    the lines that showed up without warning. ``fresh`` is what keeps this from
    being a one-way filter: a new line has to be able to appear.
    """
    themes = [str(t).strip() for t in morning_themes if str(t).strip()]
    blocked_set = {re.sub(r"\s+", "", str(x)) for x in (blocked or ()) if str(x).strip()}
    marks = limit_up_marks(str((doc or {}).get("_source_date") or ""), data_dir)
    # 早报 09:45 后才成文，开盘窗口的封板快照这时已经在手上。
    sealed = _early_sealed(opening_snapshot(today, data_dir))
    rows: List[Dict[str, Any]] = []
    omitted: List[Dict[str, Any]] = []
    claimed: set[str] = set()
    for bucket in BUCKET_ORDER:
        for row in buckets(doc).get(bucket) or []:
            stocks = list(row.get("stocks") or [])
            roles = list(row.get("roles") or [])
            tags = list(row.get("tags") or [])
            positions = list(row.get("positions") or [])
            signal = row.get("signal") or ""
            blocked_removed: List[str] = []
            if blocked_set:
                roles = roles + [""] * (len(stocks) - len(roles))
                tags = tags + [""] * (len(stocks) - len(tags))
                positions = positions + [{}] * (len(stocks) - len(positions))
                keep = [
                    i
                    for i, n in enumerate(stocks)
                    if re.sub(r"\s+", "", str(n)) not in blocked_set
                ]
                if len(keep) != len(stocks):
                    blocked_removed = [stocks[i] for i in range(len(stocks)) if i not in keep]
                    stocks = [stocks[i] for i in keep]
                    roles = [roles[i] for i in keep]
                    tags = [tags[i] for i in keep]
                    positions = [positions[i] for i in keep]
                if any(b in signal for b in blocked_set):
                    signal = ""
                if not stocks:
                    omitted.append(
                        {
                            "bucket": bucket,
                            "theme": row["theme"],
                            "count": len(blocked_removed),
                        }
                    )
                    continue
            hit = [t for t in themes if _related(row["theme"], t)]
            claimed.update(hit)
            pos_by_name = dict(zip(stocks, positions))
            names, roles, tags = _defer_limit_up(stocks, roles, tags, marks)
            positions = [pos_by_name.get(n) or {} for n in names]
            signal = _sanitize_signal(signal, names, marks)
            early_text, early_names = _early_note(names, marks, sealed, signal, tags)
            rows.append(
                {
                    "bucket": bucket,
                    "theme": row["theme"],
                    "badge": row["badge"],
                    "signal": signal,
                    "stocks": names,
                    "roles": roles,
                    "tags": tags,
                    "positions": positions,
                    "limit_up": [marks.get(name, 0) for name in names],
                    "early": early_text,
                    # 已被回执点名的票不再进「另可关注」，避免同一只票说两遍。
                    "early_names": early_names,
                    "blocked_count": len(blocked_removed),
                    "matched": hit,
                    "stories": len(hit),
                }
            )
    fresh = [t for t in themes if t not in claimed]
    result = {
        "rows": rows,
        "omitted": omitted,
        "fresh": fresh,
        "source_date": str((doc or {}).get("_source_date") or ""),
        "gap_days": int((doc or {}).get("_gap_days") or 0),
    }
    # 三态回验只读已经拿到的候选新闻，不另发请求；不给 corpus 就保持旧行为，
    # 行里没有 verify 字段，渲染层也不会多印标记。
    if articles is not None:
        # 晚报自己当晚引过的新闻先剔掉，否则早报会拿晚报的话证明晚报对（C1/C6）。
        from . import theme_verify as _theme_verify
        from . import theme_verify_brief as _theme_verify_brief
        from . import theme_verify_store as _theme_verify_store
        corpus = list(articles)
        cited = _theme_verify_store.cited_news(result.get("source_date"))
        if cited:
            corpus, _dropped = _theme_verify_brief.dedup_against_brief(corpus, cited)
        _theme_verify.annotate(result, corpus)
        # 个股级回验：只按票名匹配，不被整条线的新闻带偏。
        for _row in result.get("rows") or []:
            _row["stock_verify"] = {
                str(_name): _theme_verify.verify_theme("", [_name], corpus)
                for _name in (_row.get("stocks") or ())
            }
    return result


def _cell(text: str) -> str:
    """A markdown table cell: pipes and newlines would break the row."""
    return str(text or "").replace("|", "／").replace("\n", " ").strip()


def _theme_norm(text: Any) -> str:
    """题材名归一：去括号、去概念/板块/指数后缀、去空白，用于行内去重。"""
    raw = re.sub(r"[（(][^）)]*[）)]", "", unescape_markdown_label(text))
    return re.sub(r"(概念|板块|指数)$", "", re.sub(r"\s+", "", raw))


def _dedupe_parens(text: str) -> str:
    """「百利电气（首板）（首板）」→「百利电气（首板）」。"""
    return re.sub(r"((?:（[^（）]{1,8}）))\s*\1+", r"\1", str(text or ""))


def _sanitize_signal(signal: str, names: List[str], marks: Dict[str, int]) -> str:
    """用前一交易日涨停池校正 signal 里的板数标签。

    2026-12-18 审计：诺禾致源 12-17 涨 15.06% 未涨停，signal 却写「首板」。
    以涨停池为准：不在池里的票去掉「（首板）/（N连板）」，在池里的改成实际板数。
    """
    text = _dedupe_parens(str(signal or ""))
    for name in names:
        if not name:
            continue
        board = int(marks.get(name) or 0)
        if board > 0:
            correct = "首板" if board == 1 else f"{board}连板"
            text = re.sub(
                re.escape(name) + r"\s*[（(]\s*(?:首板|\d+\s*连板|\d+\s*板)\s*[）)]",
                f"{name}（{correct}）",
                text,
            )
        else:
            text = re.sub(
                re.escape(name) + r"\s*[（(]\s*(?:首板|\d+\s*连板|\d+\s*板)\s*[）)]",
                name,
                text,
            )
    return text


#: 观察点里每条新闻要点保留的字数。一行要塞两个题材，再长会在手机上折成三四行。
_POINT_CHARS = 40


def _clip(text: str, limit: int) -> str:
    """压到一行。超出就截断补省略号，不硬凑。

    分号、竖线要换掉：观察点用「；」分隔题材、用括号包住，新闻标题自带这些
    符号会把结构撑坏，读者分不清哪句属于哪个题材。
    """
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    text = text.replace("；", "，").replace(";", "，").replace("|", "／")
    if len(text) <= limit:
        return text
    return text[:limit].rstrip("，,、；;· ") + "…"


def _watch_note(result: Dict[str, Any]) -> str:
    """今日消息面：利好、利空各一行，只写题材与新闻要点。

    2026-12-12 用户拍定：读者要的是「哪条线今天有事」，不是「哪只票有事」。
    原写法按个股名分组、题材塞在括号里，一条线只挂一只票时读者会以为只有
    那只票受影响；票名在正文各块里已经写过，这里再列一遍反而把新闻本身挤掉。
    现在题材在前、新闻标题作要点、个股一律不出现。

    两行分列而不是挤成一句：利好与利空是读者要先分开的两件事，中间用
    「；」连起来会被读成一串。末尾那句指路，是因为要点只截了标题的开头，
    正文在下面。
    """
    pos: List[str] = []
    neg: List[str] = []
    for row in result.get("rows") or []:
        theme = str(row.get("theme") or "").strip()
        if not theme:
            continue
        verify = row.get("verify") or {}
        state = str(verify.get("state") or "")
        if state not in ("new", "adverse"):
            continue
        hits = [str(h).strip() for h in (verify.get("hits") or []) if str(h).strip()]
        point = _clip(hits[0], _POINT_CHARS) if hits else ""
        item = f"{theme}：{point}" if point else theme
        (pos if state == "new" else neg).append(item)
    if not pos and not neg:
        return ""

    def _line(label: str, items: List[str]) -> str:
        if not items:
            return f"**{label}**：无"
        return f"**{label}**：{len(items)} 个题材（" + "；".join(items) + "）"

    return "\n".join(
        [
            _line("今日有利好新闻", pos),
            _line("今日有利空新闻", neg),
            "详细信息请下滑阅读新闻正文。",
        ]
    )


def _stock_cell(
    name: str, role: str, boards: int, tier: str, tag: str = ""
) -> str:
    """票名加一个括号，括号只说「为什么值得看」，不说昨天几板。

    「首板」「2板」这类昨日涨停标签不进早报：早报是开盘前给的，读者关心的是
    今天，昨天的板数由早盘回执那一行负责（已封/断板），这里再说一次只会打架。
    """
    if role == "补涨":
        return f"{name}（{tier}补涨）"
    tag = _strip_board_label(tag)
    # 「（池未收录）」是内部数据状态，不上版面（12-21 审计第 12 条）。
    tag = tag.replace("（池未收录）", "").replace("(池未收录)", "").strip()
    if tag:
        return f"{name}（{tag}）"
    if boards > 1:
        return f"{name}（昨涨停 {boards} 板）"
    if boards:
        return f"{name}（昨涨停）"
    return name



def render_matrix(result: Dict[str, Any], labels: Optional[Dict[str, str]] = None) -> str:
    """The 题材坐标 block: the brief's three buckets crossed with today's stories.

    Two fields carry the whole idea. 晚报判断 is what last night's brief said
    the market was doing; 今日新闻 is whether this morning's digest has a story
    for it. A line with a count is a call that arrived with a catalyst; a line
    reading 无新消息 is a call the reader would otherwise never hear about,
    because the digest only prints themes it has a headline for.

    Three groups only: 主线 / 活跃 / 潜伏. ``cross`` still returns ``fresh``
    (the digest's themes that no bucket named) because that is what tells a
    caller the buckets missed something, but it is not rendered here — the
    block had grown a fourth heading whose one line was a comma-joined list of
    a dozen concepts, which reads as a second table of contents rather than as
    a call, and it sat at the bottom where it looked like an afterthought.

    Rendered as a list rather than a Markdown table: Server酱's desp does not
    render tables, so a table reaches WeChat as a wall of pipes plus the
    ``| --- | --- | --- | --- |`` separator row. One line per theme keeps the
    three fields and survives the renderer.
    """
    labels = labels or {}
    rows = result.get("rows") or []
    if not rows and not (result.get("omitted") or []):
        return ""

    title = labels.get("title") or "今日建议关注题材"

    lines = [f"### {title}", ""]
    # 这一块讲的是「上一场收盘之后该怎么看」，不是今天盘面的读数。固定写明来源是
    # 前一交易日的晚报；不写具体日期，读者要知道的是「这不是今天的盘面」。
    # 「成立与否以当日盘面为准」并进同一句：判据来自晚报、结论看今天，一句话说完，
    # 不再单独占一行。早报在开盘前生成，这里只交代判据，不代替当日盘面下结论。
    lines.extend(
        ["*基于前一交易日 Kenny's Horizon 晚报盘面分析，成立与否以当日盘面为准*", ""]
    )
    order = ["主线", "活跃", "潜伏"]
    grouped: Dict[str, List[Dict[str, Any]]] = {name: [] for name in order}
    for row in rows:
        grouped.setdefault(str(row.get("bucket") or ""), []).append(row)

    for bucket in order:
        items = grouped.get(bucket) or []
        if not items:
            continue
        # 潜伏不是次日热点候选，这一行必须写明，否则读者会把它当成明天的题材。
        suffix = "（蓄势池，非今日热点候选）" if bucket == "潜伏" else ""
        lines.append(f"**{BUCKET_LABELS.get(bucket, bucket)}：**{suffix}")
        for row in items:
            theme = row["theme"]
            if row.get("badge"):
                theme = f"{theme}（{row['badge']}）"
            parts = [f"**{_cell(theme)}**"]
            # matched 里与题材同名的剔除：行内再写一遍「（脑机接口）」是重复，
            # 读者从标题已经知道这是哪条线。
            # 与行标题同名的题材不再括注一遍。比较用未经 badge 改写的原值，
            # 否则「机器人概念（14 家涨停）」与「机器人概念」对不上，会重复印。
            news = "/".join(
                t for t in (row.get("matched") or [])
                if _theme_norm(t) != _theme_norm(row["theme"])
            )
            if news:
                parts.append("（" + _cell(news) + "）")
            names = row.get("stocks") or []
            roles = row.get("roles") or []
            roles = list(roles) + [""] * (len(names) - len(roles))
            marks = list(row.get("limit_up") or [])
            marks = marks + [0] * (len(names) - len(marks))
            tags = list(row.get("tags") or [])
            tags = tags + [""] * (len(names) - len(tags))
            positions = list(row.get("positions") or [])
            positions = positions + [{}] * (len(names) - len(positions))
            tier = BUCKET_LABELS.get(bucket, bucket)
            stocks = "、".join(
                _stock_cell(n, r, b, tier, t)
                for n, r, b, t in zip(names, roles, marks, tags)
            )
            # 2026-12-11 用户拍定：题材一行、重点观察一行、早盘动向一行，不再用
            # 「 · 」把判据、盘面回执和票串成一条长句——那样在手机上折行后
            # 分不清哪句是判据、哪句是已经发生的事。
            # 「条件」改叫「重点观察」：它说的是今天该盯什么，不是筛选条件。
            # 承接的是前一交易日晚报写的「明日」条件句，早报当日读要改成「今日」
            # （12-21 审计第 1 条）；非涨停股不写「晋级」「溢价」（第 2 条）。
            raw_signal = str(row.get("signal") or "").replace("明日", "今日")
            # 条件句里点到未涨停的票，不写涨停专属词（晋级 / 溢价）；
            # 不点名的泛指句（如「首板晋级率」）不改。
            marks_raw = list(row.get("limit_up") or [])
            marks_raw += [0] * (len(row.get("stocks") or []) - len(marks_raw))
            for s_name, s_mark in zip(row.get("stocks") or [], marks_raw):
                plain = str(s_name or "").strip()
                if plain and not int(s_mark or 0) and plain in raw_signal:
                    raw_signal = raw_signal.replace("晋级", "走强").replace("溢价", "涨幅")
            signal = _cell(raw_signal)
            early = _cell(row.get("early") or "")
            named = set(row.get("early_names") or [])
            # 重点观察的 signal 主语也已经在这一行点过名，同样不再进「另可关注」。
            sig_key = re.sub(r"\s+", "", signal)
            named.update(
                n for n in names if n and re.sub(r"\s+", "", str(n)) in sig_key
            )
            # 回执已经点过名的票不再重复；剩下的才进「另可关注」。
            others = "、".join(
                cell
                for cell in (
                    _stock_cell(n, r, b, tier, t)
                    for n, r, b, t in zip(names, roles, marks, tags)
                )
                if cell and cell.split("（")[0] not in named
            )
            if not signal and not early:
                # 既没判据也没回执：票就跟在题材后面，不拆成只有票名的一行。
                if stocks:
                    parts.append(_cell(stocks))
                lines.append("- " + " · ".join(parts))
            else:
                # 2026-12-15 用户指出：三行在页面与长图里挤成了一段。
                # Markdown 只把行尾两个空格认成硬换行（Server酱 不认 <br>），
                # 所以每一行后面若还有下一行，都在行尾留两个空格。
                lines.append("- " + " · ".join(parts) + "  ")
                if signal:
                    tail = "  " if (early or others) else ""
                    lines.append("  重点观察：" + signal + tail)
                if early:
                    tail = "  " if others else ""
                    lines.append("  早盘动向：" + early + tail)
                if others:
                    # 没被回执点名的票（多为晚报推荐名单）单独一行，
                    # 混在回执行后面读者分不清哪只是今早断板的。
                    lines.append("  另可关注：" + others)
            removed = int(row.get("blocked_count") or 0)
            if removed:
                lines.append(f"  未列入：{removed} 只（监管异动名单，按规则不列）")
            pos_bits = []
            for n, pos in zip(names, positions):
                if not isinstance(pos, dict):
                    continue
                gain60 = str(pos.get("gain60") or "").strip()
                from_high = str(pos.get("from_high") or "").strip()
                if not gain60 and not from_high:
                    continue
                bit = n
                if gain60:
                    bit += f" 60日{gain60}"
                if from_high:
                    bit += f"、距60日高点{from_high}"
                    if from_high.lstrip("+-").strip("0.%") == "":
                        bit += "（60日最高收盘）"
                pos_bits.append(bit)
            if pos_bits:
                lines.append("  位置（晚报收盘）：" + "；".join(pos_bits))
        lines.append("")
    omitted = result.get("omitted") or []
    if omitted:
        lines.append("**未承接说明：**")
        for row in omitted:
            lines.append(
                f"- {row.get('bucket')}·{row.get('theme')}：晚报标的在监管异动名单，"
                f"按规则整条未列入（{int(row.get('count') or 1)} 只）"
            )
        lines.append("")
    note = _watch_note(result)
    if note:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(note)
    return "\n".join(lines).rstrip() + "\n"

def render_verify_block(result: Dict[str, Any]) -> str:
    """已下线：「昨日主线今日核验」整块不再对读者输出。

    保留空实现只为旧调用方不抛 AttributeError；新代码不要再调它。
    """
    return ""


# ---------------------------------------------------------------------------
# 2026-12-21 早报「早盘观察（承接昨日晚报）」
#
# 旧「今日建议关注题材」只有晚报复述 + 一行早盘动向，读者会误读成早报新推荐。
# 新块：① 09:45 早盘强度前 5（评分分档）；② 重点注意题材（模型综合判断）；
# ③ 昨日晚报条件检验（只摘开盘即可判定的条件）；④ 口径行。
# 只做观察，不新增推荐个股、不进台账。
# ---------------------------------------------------------------------------
MORNING_WATCH_TITLE = "早盘观察（承接昨日晚报）"
# 连板网题材名 → 同花顺概念板块名。只收能一一对上的，宁缺不错。
_WATCH_BOARD_ALIASES = {
    "芯片": ("芯片概念", "芯片", "半导体", "国产芯片", "半导体概念"),
    "农业": ("农业种植", "农牧饲渔", "种业", "转基因"),
    "机器人概念": ("机器人概念", "人形机器人", "机器人"),
    "机器人": ("机器人概念", "人形机器人", "机器人"),
    "海南": ("海南自贸区",),
    "光通信": ("共封装光学(CPO)", "CPO", "光通信", "光模块"),
    "商业航天": ("商业航天", "航天概念"),
    "智能电网": ("智能电网", "特高压"),
    "家电": ("家用电器", "家电"),
    "华为": ("华为概念", "华为"),
}

_NEG_CONDITION_WORDS = (
    "无法晋级", "无法继续涨停", "断板", "无法封板", "不能晋级",
    "未能晋级", "无法走强", "无法连板", "无法继续走强",
)
_POS_CONDITION_WORDS = ("晋级", "继续涨停", "涨停", "封板", "连板", "走强")


def _watch_theme_map() -> Dict[str, str]:
    """data/ths_theme_map.json 的题材→同花顺概念映射；缺失返回空表。"""
    try:
        raw = json.loads(Path("data/ths_theme_map.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: Dict[str, str] = {}
    for key in ("map", "alias"):
        block = raw.get(key) or {}
        if isinstance(block, dict):
            for name, concept in block.items():
                if isinstance(concept, str) and concept.strip():
                    out.setdefault(str(name).strip(), concept.strip())
    return out


def _match_watch_board(theme: str, by_name: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    theme = unescape_markdown_label(theme)
    key = re.split(r"[（(]", str(theme or ""))[0].strip()
    if not key:
        return None
    mapped = _watch_theme_map().get(str(theme or "").strip())
    names = [key, key + "概念", key + "板块", key + "指数"]
    if mapped:
        names.append(mapped)
    names.extend(_WATCH_BOARD_ALIASES.get(key, ()))
    for name in names:
        hit = by_name.get(name)
        if hit is not None:
            return hit
    return None


_WATCH_MEMBERS_CACHE: Dict[str, Any] = {"mtime": None, "concepts": {}}


def _watch_concept_members() -> Dict[str, Dict[str, Any]]:
    """data/ths_concept_members.json 的同花顺概念→成员表；按文件 mtime 缓存。"""
    path = Path("data/ths_concept_members.json")
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    if _WATCH_MEMBERS_CACHE["mtime"] != mtime:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        concepts = raw.get("concepts") if isinstance(raw, dict) else {}
        _WATCH_MEMBERS_CACHE["concepts"] = concepts if isinstance(concepts, dict) else {}
        _WATCH_MEMBERS_CACHE["mtime"] = mtime
    return _WATCH_MEMBERS_CACHE["concepts"]


def _watch_pool_counts(
    concepts: Optional[Dict[str, Any]], snapshot: Optional[Dict[str, Any]]
) -> Dict[str, Dict[str, int]]:
    """09:45 涨停池按同花顺概念成员表归位，给 block_top 前 20 之外的概念补涨停数/连板数。

    2026-12-22：涨停数原来只有 block_top 前 20 有值，榜外概念（如 MLOps）缺数只给「中」。
    用当日 09:45 封板名单（sealed_open_rows）∩ 同花顺概念成员表计数。12-22 回验：
    前 20 概念中 19 个与 block_top 完全一致（减速器 4 vs 5，block_top 读取时点晚于
    09:45），另覆盖 123 个榜外概念。池子没取到时不补（不能拿空池补 0）。
    """
    today = (snapshot or {}).get("today") if isinstance(snapshot, dict) else None
    rows = today.get("sealed_open_rows") if isinstance(today, dict) else None
    if not isinstance(rows, list) or not rows:
        return {}
    sealed: Dict[str, int] = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        code = str(r.get("c") or "").split(".")[0].strip()
        if not code:
            continue
        try:
            sealed[code] = int(r.get("lbc") or 1)
        except (TypeError, ValueError):
            sealed[code] = 1
    if not sealed:
        return {}
    boards = (concepts or {}).get("boards") if isinstance(concepts, dict) else None
    wanted = {
        str(b.get("n"))
        for b in (boards or [])
        if isinstance(b, dict) and b.get("n")
    }
    out: Dict[str, Dict[str, int]] = {}
    for name, entry in _watch_concept_members().items():
        if name not in wanted or not isinstance(entry, dict):
            continue
        hit: List[int] = []
        for m in entry.get("members") or []:
            if not isinstance(m, dict):
                continue
            code = str(m.get("code") or "").split(".")[0].strip()
            if code in sealed:
                hit.append(sealed[code])
        out[name] = {"lu": len(hit), "lb": sum(1 for n in hit if n >= 2)}
    return out


def _watch_board_metrics(
    theme: str,
    concepts: Optional[Dict[str, Any]],
    pool_counts: Optional[Dict[str, Dict[str, int]]] = None,
) -> Dict[str, Any]:
    """09:45 概念板块指标：涨停数/连板数（block_top 前 20 优先，榜外由 09:45 涨停池补）、
    涨幅（gnzjl）与主力净额（前日落盘 data/board_flow 自算：前日/前5日）。
    2026-12-28 只采用主力净额，资金净额不取。"""
    out: Dict[str, Any] = {
        "board": "", "pct": None, "main_force_net": None, "main_force_net_5d": None,
        "limit_up": None, "lb": None, "leader": "", "leader_change": "",
    }
    if not isinstance(concepts, dict):
        return out
    boards = [b for b in (concepts.get("boards") or []) if isinstance(b, dict) and b.get("n")]
    top = [b for b in (concepts.get("top") or []) if isinstance(b, dict) and b.get("n")]
    by_name: Dict[str, Dict[str, Any]] = {}
    for b in boards:
        by_name[str(b["n"])] = b
    for b in top:
        by_name.setdefault(str(b["n"]), b)
    hit = _match_watch_board(theme, by_name)
    if hit is None:
        return out
    name = str(hit.get("n") or "")
    out["board"] = name
    if isinstance(hit.get("p"), (int, float)):
        out["pct"] = float(hit["p"])
    if isinstance(hit.get("main_force_net"), (int, float)):
        out["main_force_net"] = float(hit["main_force_net"])
    if isinstance(hit.get("main_force_net_5d"), (int, float)):
        out["main_force_net_5d"] = float(hit["main_force_net_5d"])
    out["leader"] = str(hit.get("l") or "")
    out["leader_change"] = str(hit.get("lc") or "")
    for t in top:
        if str(t.get("n") or "") == name:
            try:
                out["limit_up"] = int(t.get("lu") or 0)
                out["lb"] = int(t.get("lb") or 0)
            except (TypeError, ValueError):
                pass
            if out["pct"] is None and isinstance(t.get("p"), (int, float)):
                out["pct"] = float(t["p"])
            break
    if out["limit_up"] is None and pool_counts:
        fb = pool_counts.get(name)
        if isinstance(fb, dict):
            out["limit_up"] = int(fb.get("lu") or 0)
            out["lb"] = int(fb.get("lb") or 0)
    return out


def _watch_strength(item: Dict[str, Any]) -> Dict[str, Any]:
    """早盘强度评分（多因子、可核对）：

    * 涨停数：≥5 得 3，3~4 得 2，1~2 得 1，缺失不得分且最高只给「中」；
    * 连板数：≥2 得 1；
    * 板块涨幅：≥3% 得 2，≥1.5% 得 1，翻绿 -1；
    * 主力净额（前日落盘的同花顺板块主力净额）：净流入 +1，净流出 -1；取不到记 None 不得分，不采用资金净额；
    * 总分 ≥5「强」、3~4「中」、其余「弱」。
    """
    lu = item.get("limit_up")
    lb = item.get("lb")
    pct = item.get("pct")
    net = item.get("main_force_net")
    score = 0
    reasons: List[str] = []
    # 2026-12-22 审计 P0-3：逐因子记分落盘；缺数据记 None（不是 0 分）。
    factors: Dict[str, Optional[int]] = {"limit_up": None, "lb": None, "pct": None, "net": None}
    if isinstance(lu, int):
        if lu >= 5:
            factors["limit_up"] = 3
            score += 3
            reasons.append(f"涨停 {lu} 家")
        elif lu >= 3:
            factors["limit_up"] = 2
            score += 2
            reasons.append(f"涨停 {lu} 家")
        elif lu >= 1:
            factors["limit_up"] = 1
            score += 1
            reasons.append(f"涨停 {lu} 家")
        else:
            factors["limit_up"] = 0
    if isinstance(lb, int):
        factors["lb"] = 1 if lb >= 2 else 0
        if lb >= 2:
            score += 1
            reasons.append(f"连板 {lb} 家")
    if isinstance(pct, (int, float)):
        if pct >= 3:
            factors["pct"] = 2
            score += 2
            reasons.append(f"涨幅 {pct:+.2f}%")
        elif pct >= 1.5:
            factors["pct"] = 1
            score += 1
            reasons.append(f"涨幅 {pct:+.2f}%")
        elif pct < 0:
            factors["pct"] = -1
            score -= 1
            reasons.append(f"涨幅 {pct:+.2f}%")
        else:
            factors["pct"] = 0
    if isinstance(net, (int, float)):
        if net > 0:
            factors["net"] = 1
            score += 1
            reasons.append(f"主力净流入 {net:+.2f} 亿")
        elif net < 0:
            factors["net"] = -1
            score -= 1
            reasons.append(f"主力净流出 {net:+.2f} 亿")
        else:
            factors["net"] = 0
    if not isinstance(lu, int):
        grade = "中" if score >= 3 else "弱"
    elif score >= 5:
        grade = "强"
    elif score >= 3:
        grade = "中"
    else:
        grade = "弱"
    return {"score": score, "grade": grade, "reasons": reasons, "factors": factors}


def _watch_sort_key(item: Dict[str, Any]):
    return (
        -item["score"],
        0 if item["limit_up"] is not None else 1,
        -(item["limit_up"] or 0),
        -(item["pct"] if item["pct"] is not None else -999.0),
    )


def _watch_ranked(
    result: Dict[str, Any],
    snapshot: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """全部候选概念（承接 7 题材 + 新晋）按同一评分排序，不截断。"""
    rows = result.get("rows") or []
    concepts = (snapshot or {}).get("concepts") if isinstance(snapshot, dict) else None
    pool_counts = _watch_pool_counts(concepts, snapshot)
    strength: List[Dict[str, Any]] = []
    used_boards: set = set()
    for row in rows:
        m = _watch_board_metrics(str(row.get("theme") or ""), concepts, pool_counts)
        if m["board"]:
            used_boards.add(m["board"])
        item = {
            "theme": str(row.get("theme") or ""),
            "tag": "承接",
            "bucket": BUCKET_LABELS.get(str(row.get("bucket") or ""), str(row.get("bucket") or "")),
            **m,
        }
        item.update(_watch_strength(item))
        strength.append(item)
    top = (concepts or {}).get("top") if isinstance(concepts, dict) else None
    by_name = {}
    if isinstance(concepts, dict):
        by_name = {
            str(b.get("n")): b
            for b in (concepts.get("boards") or [])
            if isinstance(b, dict)
        }
    # 新晋：block_top 里涨停≥2 且不在承接里的概念全部评分，与承接合并后统一排序取前 N。
    # 2026-12-21 回验：按 block_top 原序先截前 3 再评分，评分更高的候选会中途落选；
    # 改为全部评分后截取，入选与展示都按同一套评分排序。
    # 2026-12-22：取消新晋 3 席上限（12-21 信创 7 分排新晋第 4 落选），
    # 新晋与承接同一评分标准取前 5，同分时承接在前（strength 里承接先于新晋）。
    fresh: List[Dict[str, Any]] = []
    for b in top or []:
        if not isinstance(b, dict) or not b.get("n"):
            continue
        name = str(b["n"])
        if name in used_boards:
            continue
        try:
            lu = int(b.get("lu") or 0)
        except (TypeError, ValueError):
            lu = 0
        if lu < 2:
            continue
        used_boards.add(name)
        raw = by_name.get(name)
        main_force_net = (
            float(raw["main_force_net"])
            if raw and isinstance(raw.get("main_force_net"), (int, float))
            else None
        )
        main_force_net_5d = (
            float(raw["main_force_net_5d"])
            if raw and isinstance(raw.get("main_force_net_5d"), (int, float))
            else None
        )
        # 2026-12-24 Q3：新晋与承接统一用 gnzjl 的板块涨幅（09:50 读数）；
        # 仅 gnzjl 未收录该概念时，才退回 block_top 自带的涨幅。
        pct = (
            float(raw["p"])
            if raw and isinstance(raw.get("p"), (int, float))
            else (float(b["p"]) if isinstance(b.get("p"), (int, float)) else None)
        )
        item = {
            "theme": name,
            "tag": "新晋",
            "bucket": "",
            "board": name,
            "pct": pct,
            "main_force_net": main_force_net,
            "main_force_net_5d": main_force_net_5d,
            "limit_up": lu,
            "lb": int(b.get("lb") or 0) if isinstance(b.get("lb"), (int, float)) else None,
            "leader": "",
            "leader_change": "",
        }
        item.update(_watch_strength(item))
        fresh.append(item)
    fresh.sort(key=_watch_sort_key)
    strength.extend(fresh)
    strength.sort(key=_watch_sort_key)
    return strength


def watch_strength_items(
    result: Dict[str, Any],
    snapshot: Optional[Dict[str, Any]] = None,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """承接 7 题材 + 新晋（block_top 中涨停≥2 且不在承接里的概念），
    同一评分排序后取前 N；新晋不设席位上限，同分时承接在前。"""
    return _watch_ranked(result, snapshot)[: max(0, limit)]


def _watch_homogeneity(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """P2 同质度指标（2026-12-22 早盘强度审计）：入选概念两两成员重叠率。

    只落盘、不改排名。重叠率 = 两概念共同成员数 / 较小概念成员数（0~1），
    ≥0.5 记为高重叠对。成员表取 data/ths_concept_members.json；
    查不到成员的概念列 missing，不补 0。
    """
    out: Dict[str, Any] = {
        "method": "成员重叠率 = 交集成员数 / 较小概念成员数；≥0.5 计高重叠对",
        "members_source": "data/ths_concept_members.json",
        "members_available": False,
        "pairs": [],
        "max_overlap": None,
        "high_overlap_pairs": 0,
        "missing": [],
    }
    members = _watch_concept_members() or {}
    if not members:
        out["missing"] = [str(it.get("board") or it.get("theme") or "") for it in items]
        return out
    sets: List[Any] = []
    for it in items:
        name = str(it.get("board") or it.get("theme") or "")
        entry = members.get(name)
        codes = set()
        if isinstance(entry, dict):
            for m in entry.get("members") or []:
                if isinstance(m, dict):
                    c = str(m.get("code") or "").split(".")[0].strip()
                    if c:
                        codes.add(c)
        if codes:
            sets.append((name, codes))
        else:
            out["missing"].append(name)
    if not sets:
        return out
    out["members_available"] = True
    pairs: List[Dict[str, Any]] = []
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            a, sa = sets[i]
            b, sb = sets[j]
            shared = len(sa & sb)
            overlap = round(shared / min(len(sa), len(sb)), 3) if min(len(sa), len(sb)) else 0.0
            pairs.append({"a": a, "b": b, "shared": shared, "overlap": overlap})
    out["pairs"] = pairs
    if pairs:
        out["max_overlap"] = max(p["overlap"] for p in pairs)
        out["high_overlap_pairs"] = sum(1 for p in pairs if p["overlap"] >= 0.5)
    return out


def watch_strength_detail(
    result: Dict[str, Any],
    snapshot: Optional[Dict[str, Any]] = None,
    limit: int = 5,
) -> Dict[str, Any]:
    """P0-3 评分明细（2026-12-22 早盘强度审计）：全部候选的因子分/总分/档位/排名/tag，
    以及入选前 N 的同质度（P2）。只落盘，不改页面与排名。"""
    ranked = _watch_ranked(result, snapshot)
    n = max(0, limit)
    selected = ranked[:n]
    candidates: List[Dict[str, Any]] = []
    for idx, it in enumerate(ranked, 1):
        candidates.append({
            "rank": idx,
            "selected": idx <= n,
            "theme": it.get("theme") or "",
            "board": it.get("board") or "",
            "tag": it.get("tag") or "",
            "bucket": it.get("bucket") or "",
            "limit_up": it.get("limit_up"),
            "lb": it.get("lb"),
            "pct": it.get("pct"),
            "main_force_net": it.get("main_force_net"),
            "main_force_net_5d": it.get("main_force_net_5d"),
            "factors": it.get("factors") or {},
            "score": it.get("score"),
            "grade": it.get("grade"),
            "reasons": it.get("reasons") or [],
        })
    return {
        "limit": n,
        "candidate_count": len(ranked),
        "selected_count": len(selected),
        "candidates": candidates,
        "homogeneity": _watch_homogeneity(selected),
    }


def dump_watch_strength(day: str, detail: Dict[str, Any], root: Optional[Any] = None) -> Optional[Path]:
    """Write the day's strength detail to ``data/opening/YYYYMMDD_strength.json``."""
    try:
        key = str(day or "").replace("-", "")
        if not key:
            return None
        base = Path(root) if root else Path("data") / OPENING_DIR
        base.mkdir(parents=True, exist_ok=True)
        payload = {
            "date": str(day),
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": "next_day.watch_strength_detail",
            **detail,
        }
        path = base / f"{key}_strength.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
    except Exception as exc:  # noqa: BLE001 - 落盘失败不该弄挂早报
        logger.warning("watch_strength dump failed: %s", exc)
        return None


def _condition_clause(signal: str) -> str:
    text = str(signal or "").strip().rstrip("。；;.")
    if "则" in text:
        text = text.rsplit("则", 1)[-1].strip()
    return text.rstrip("。；;.")


def _condition_check(
    row: Dict[str, Any],
    sealed: Optional[Dict[str, int]],
    marks: Dict[str, int],
) -> Dict[str, Any]:
    """昨日晚报条件在 09:45 的检验结果。

    只判「票在不在板上」这一类：条件点到且昨日涨停（或 09:45 已封板）的票，
    用涨停状态字段判 触发/未触发；条件点到溢价/量能/均线的，快照里没有对应
    字段，返回 trigger=None，调用方不把这类条件印出来。未触发不写「不成立」。
    """
    signal = str(row.get("signal") or "").replace("明日", "今日").strip()
    names = [str(n or "").strip() for n in (row.get("stocks") or [])]
    # 与旧渲染同一口径（12-21 审计第 1/2 条）：非涨停股不写「晋级」「溢价」。
    row_marks = list(row.get("limit_up") or [])
    row_marks += [0] * (len(names) - len(row_marks))
    for s_name, s_mark in zip(names, row_marks):
        if s_name and not int(s_mark or 0) and s_name in signal:
            signal = signal.replace("晋级", "走强").replace("溢价", "涨幅")
    tags = list(row.get("tags") or [])
    tags += [""] * (len(names) - len(tags))
    tag_of = {n: str(t) for n, t in zip(names, tags) if n}
    out: Dict[str, Any] = {
        "condition": signal,
        "states": [],
        "trigger": None,
        "conclusion": _condition_clause(signal),
        "why": "",
    }
    if not signal:
        out["why"] = "no_signal"
        return out
    referenced = [n for n in names if n and n in signal]
    if not referenced:
        out["why"] = "no_stock"
        return out
    if any(w in signal for w in _NEG_CONDITION_WORDS):
        kind = "neg"
    elif any(w in signal for w in _POS_CONDITION_WORDS):
        kind = "pos"
    else:
        out["why"] = "not_limit_up_condition"
        return out
    judgeable = [n for n in referenced if marks.get(n) or (sealed and n in sealed)]
    if sealed is None or not judgeable:
        out["why"] = "no_state"
        return out
    for n in referenced:
        if n in sealed:
            out["states"].append(f"{n} 09:45 涨停（{sealed[n]} 板）")
        else:
            prev = int(marks.get(n) or 0)
            prev_txt = "昨首板" if prev <= 1 and prev else (f"昨 {prev} 板" if prev else "非昨日涨停")
            extra = _strip_board_label(tag_of.get(n) or "")
            inside = prev_txt + (f"·{extra}" if extra else "")
            out["states"].append(f"{n} 09:45 未封板（{inside}）")
    if kind == "neg":
        out["trigger"] = any(n not in sealed for n in judgeable)
    else:
        out["trigger"] = any(n in sealed for n in judgeable)
    return out


def _fmt_pct(value: Optional[float]) -> str:
    return "—" if value is None else f"{value:+.2f}%"


def _fmt_net(value: Optional[float]) -> str:
    return "—" if value is None else f"{value:+.2f} 亿"


def render_morning_watch(
    result: Dict[str, Any],
    snapshot: Optional[Dict[str, Any]] = None,
    labels: Optional[Dict[str, str]] = None,
    focus: Optional[List[Dict[str, str]]] = None,
) -> str:
    """早报「早盘观察（承接昨日晚报）」：早盘强度前 5 + 重点注意题材 + 条件检验。"""
    labels = labels or {}
    rows = result.get("rows") or []
    if not rows and not (result.get("omitted") or []):
        return ""
    source_date = str(result.get("source_date") or "")
    src_label = f"{source_date} 晚报" if source_date else "前一交易日 晚报"
    marks = limit_up_marks(source_date)
    sealed = _early_sealed(snapshot)
    concepts = (snapshot or {}).get("concepts") if isinstance(snapshot, dict) else None
    title = labels.get("title") or MORNING_WATCH_TITLE

    lines: List[str] = [
        f"### {title}",
        "",
        "*本板块 = 昨日 18:30 晚报题材条件 + 今日 09:45 开盘数据检验；"
        "不是早报新增推荐，推荐以晚报「明日关注」为准*",
        "",
    ]

    # ① 早盘强度：评分排序取前 5。
    strength = watch_strength_items(result, snapshot, limit=5)
    lines.append("**一、早盘强度（09:50 读数（涨停按 09:45 封板截断）· 前 5）**")
    lines.append("")
    for item in strength:
        lu = "—" if item["limit_up"] is None else f"{item['limit_up']} 家"
        tag = item["tag"] + (f"·{item['bucket']}" if item["bucket"] else "")
        tag += f"｜来源：{src_label}" if item["tag"] == "承接" else "｜09:50 读数"
        extra = ""
        if item["board"] and _fold(item["board"]) != _fold(item["theme"]):
            extra = f"（同花顺板块：{item['board']}）"
        if item.get("main_force_net") is not None:
            fund_txt = f"前日主力净额 {_fmt_net(item['main_force_net'])}"
        else:
            fund_txt = "前日主力净额 —"
        if item.get("main_force_net_5d") is not None:
            fund_txt += f" · 前5日主力净额 {_fmt_net(item['main_force_net_5d'])}"
        else:
            fund_txt += " · 前5日主力净额 —"
        lines.append(
            f"- **{item['theme']}**（{tag}）：涨停 {lu}（09:45 封板截断） · 板块 {_fmt_pct(item['pct'])} · "
            f"{fund_txt} · **强度：{item['grade']}（{item['score']} 分）**{extra}"
        )
    lines.append("")
    if concepts:
        lines.append(
            "*强度评分：涨停数（≥5 得 3、3~4 得 2、1~2 得 1，缺失不得分且最高「中」）"
            "+ 连板数≥2 得 1 + 板块涨幅（≥3% 得 2、≥1.5% 得 1、翻绿 -1）"
            "+ 主力净额（流入 +1、流出 -1）；≥5 分「强」、3~4 分「中」、其余「弱」。"
            "承接题材与涨停≥2 的新晋概念（不含承接）一起按评分→涨停数→涨幅取前 5，"
            "新晋不设席位上限，同分时承接在前。"
            "涨停数优先取同花顺概念板块涨停家数（09:45 封板截断，前 20 概念），"
            "其余按 09:45 涨停池与同花顺概念成员表归位计数，两源都无值才标「—」；"
            "板块涨幅为同花顺概念资金流 09:50 读数；主力净额取前日落盘的同花顺板块主力净额"
            "（前日/前5日，亿元；5 日交易日窗口不齐时前5日留空），取不到时留空标「—」，不采用资金净额*"
        )
    else:
        lines.append("*09:45 同花顺概念板块快照未取到，指标标「—」；承接题材不省略*")
    lines.append("")

    # ② 重点注意题材（模型综合早盘强度、开盘异动、隔夜映射与当日候选新闻）。
    lines.append("**二、重点注意题材（模型综合判断）**")
    lines.append("")
    focus_rows = [
        f for f in (focus or [])
        if isinstance(f, dict) and str(f.get("theme") or "").strip()
    ]
    if focus_rows:
        for f in focus_rows[:3]:
            why = str(f.get("why") or "").strip() or "—"
            risk = str(f.get("risk") or "").strip() or "—"
            lines.append(f"- **{_cell(f['theme'])}**：{_cell(why)}（风险：{_cell(risk)}）")
        lines.append("")
        lines.append("*由模型综合 09:45 早盘强度、开盘异动、隔夜外围映射与当日候选新闻强度判断，只作观察，不构成推荐*")
    else:
        lines.append("—（模型未返回有效判断，本节留空）")
    lines.append("")

    # ③ 昨日晚报条件逐条检验：只摘开盘即可判定的条件，不可判定的不出现。
    lines.append(f"**三、昨日晚报条件逐条检验（来源：{src_label} · 检验时点：09:45）**")
    lines.append("")
    shown = 0
    for row in rows:
        check = _condition_check(row, sealed, marks)
        if check["trigger"] is None:
            continue
        shown += 1
        theme = str(row.get("theme") or "")
        bucket = BUCKET_LABELS.get(str(row.get("bucket") or ""), str(row.get("bucket") or ""))
        names = list(row.get("stocks") or [])
        roles = list(row.get("roles") or [])
        roles += [""] * (len(names) - len(roles))
        marks_row = list(row.get("limit_up") or [])
        marks_row += [0] * (len(names) - len(marks_row))
        tags = list(row.get("tags") or [])
        tags += [""] * (len(names) - len(tags))
        roster = "、".join(
            _stock_cell(n, r, b, bucket, t)
            for n, r, b, t in zip(names, roles, marks_row, tags)
        )
        lines.append(f"- **{theme}**（{bucket}）｜来源：{src_label} ｜ 检验时点：09:45")
        if roster:
            lines.append(f"  晚报名单：{_cell(roster)}")
        lines.append(f"  原文条件：「{_cell(check['condition'])}」")
        states = "、".join(check["states"]) if check["states"] else "—"
        if check["trigger"] is True:
            lines.append(
                f"  09:45 状态：{states} → 条件触发 → 结论「{_cell(check['conclusion'])}」成立（以收盘为准）"
            )
        else:
            lines.append(f"  09:45 状态：{states} → 条件未触发 → 结论不适用（以收盘为准）")
    if not shown:
        lines.append("—（今日晚报无开盘即可判定的条件）")
    lines.append("")
    omitted = result.get("omitted") or []
    if omitted:
        lines.append("**未承接说明：**")
        for row in omitted:
            lines.append(
                f"- {row.get('bucket')}·{row.get('theme')}：晚报标的在监管异动名单，"
                f"按规则整条未列入（{int(row.get('count') or 1)} 只）"
            )
        lines.append("")

    lines.append(
        "*口径：本板块为早盘观察，非投资建议；推荐以晚报「明日关注」为准。"
        "09:45 状态为时点快照，以收盘为准，终判见今日晚报。*"
    )
    return "\n".join(lines).rstrip() + "\n"
