"""Daily summary generation — pure programmatic rendering."""

import asyncio
import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import quote, urlsplit

from .localization import normalize_language
from ..models import ContentItem
from ..processing.ashare_themes import IMPACT, NEGATIVE, NEUTRAL, POSITIVE, source_footer
from ..processing.conduction import direction_note
from ..processing import fedwatch, market_calendar, next_day, session, theme_verify
from ..processing.asia_open import OPEN_BELL as ASIA_OPEN_BELL, fetch_asia_open
from ..processing.overnight import fetch_overnight
from ..processing.us_movers import fetch_us_movers
from ..processing.premarket import PAGE_READY as PREMARKET_READY, fetch_premarket
from ..processing import opening
from ..processing.theme_key import unescape_markdown_label

logger = logging.getLogger(__name__)


_WEEKDAYS_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_WEEKDAYS_CN_LONG = (
    "星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日",
)
# 早间要闻补充挂在这个板块的新闻之后，作为它的子板块。
CHINA_MARKET_PROFILE = "china-market"

# 解禁规模印成「0.0亿元」等于没说：那天的金额小到四舍五入成零，读者拿不到任何
# 信息，却要多读一对括号。只在金额确实为零时丢掉，别的数字照常保留。
_ZERO_NOTE = re.compile(r"^0+(?:\.0+)?\s*亿元?$")


_NAME_BY_CODE: Optional[Dict[str, str]] = None
_CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


def _company_by_code() -> Dict[str, str]:
    """代码 → 公司名，取自 ``data/stock_codes.json``；文件缺失时返回空表。"""
    global _NAME_BY_CODE
    if _NAME_BY_CODE is None:
        mapping: Dict[str, str] = {}
        try:
            rows = (
                json.loads(
                    Path("data/stock_codes.json").read_text(encoding="utf-8")
                )
                or {}
            ).get("rows") or {}
        except Exception:  # noqa: BLE001 - 缺表不挡渲染
            rows = {}
        for name, meta in rows.items():
            code = str((meta or {}).get("code") or "").strip()
            if code and name:
                mapping.setdefault(code, str(name).strip())
        _NAME_BY_CODE = mapping
    return _NAME_BY_CODE


def _attach_company_name(text: str) -> str:
    """标题/正文里只写 6 位代码时补公司名：``300308`` → ``中际旭创(300308)``。"""
    if not text:
        return text
    names = _company_by_code()

    def repl(match: "re.Match[str]") -> str:
        code = match.group(1)
        name = names.get(code)
        if not name or name in text:
            return code
        return f"{name}({code})"

    return _CODE_RE.sub(repl, text)


def _looks_english_text(text: str) -> bool:
    cjk = len(re.findall(_CJK, text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return latin > cjk * 2


def _us_close_stamp(stamp: str) -> str:
    """数据日期是北京日期时，标成它对应的美东上一交易日收盘（12-21 审计第 8 条）。"""
    raw = str(stamp or "").strip()
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})$", raw)
    if not m:
        return raw
    try:
        d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return raw
    d = d - timedelta(days=1)
    while d.weekday() >= 5:
        d = d - timedelta(days=1)
    return f"美东 {d.month}-{d.day} 收盘"


def _weekday_cn(date: str, *, long: bool = False) -> str:
    """``2026-11-23`` → ``周一``（``long=True`` 时 ``星期一``）；解析不了返回空串。"""
    try:
        day = datetime.strptime(str(date)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return ""
    return (_WEEKDAYS_CN_LONG if long else _WEEKDAYS_CN)[day.weekday()]


def _is_weekend(date: str) -> bool:
    """周六、周日；解析不了按工作日处理（宁可多印一块，不要因为日期格式少印）。"""
    try:
        return datetime.strptime(str(date)[:10], "%Y-%m-%d").weekday() >= 5
    except (TypeError, ValueError):
        return False


_CJK = r"[\u4e00-\u9fff\u3400-\u4dbf]"
_ASCII = r"[A-Za-z0-9]"
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#!|])")
_MARKDOWN_BLOCK_START = re.compile(r"(?m)^( {0,3})(>|[-+] |\d+[.)] )")
_URL_SAFE_CHARS = ":/?#[]@!$&'*,;=~%+"


def _escape_markdown(value: object) -> str:
    """Render untrusted text literally while retaining its readable content."""
    escaped = html.escape(str(value), quote=True)
    escaped = _MARKDOWN_SPECIAL.sub(r"\\\1", escaped)
    return _MARKDOWN_BLOCK_START.sub(r"\1\\\2", escaped)


def _signed(value: float, digits: int, suffix: str = "") -> str:
    """带符号的数字，零不挂符号。

    2026-12-11 端到端跑出来的第一版是「美元指数 +0.00%」——读者会以为取数坏了，
    或者以为美元在涨。四舍五入后落在零上的值直接写「0.00」，不带正负号。
    """
    if abs(value) < 0.5 * (10 ** -digits):
        return f"{0:.{digits}f}{suffix}"
    return f"{value:+.{digits}f}{suffix}"


def _pct_value(raw: object) -> float:
    """``"-16.1%"`` 与 ``-16.1`` 都读成 ``-16.1``：两个源一个给字符串一个给浮点。"""
    try:
        return float(str(raw).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0


_HEAT_TABLE: dict | None = None


def _theme_heat() -> dict:
    """题材名 → 当日热度排名，取自题材池。

    早盘页映射里的题材原本自带「当日热度第N」，页面改版后不再给了，于是
    读者只看到「闪迪 -11.3%（存储芯片）」，不知道这条线当天在 A 股热不热。
    题材池那份（data/theme_pool/pool.json）每个题材都带 heat，正好补上。
    读不到就返回空表：宁可少一个数字，也不要编一个。
    """
    global _HEAT_TABLE
    if _HEAT_TABLE is not None:
        return _HEAT_TABLE
    table: dict = {}
    try:
        path = Path(__file__).resolve().parents[2] / "data" / "theme_pool" / "pool.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        for name, row in (doc.get("themes") or {}).items():
            heat = (row or {}).get("heat")
            if isinstance(heat, int) and heat > 0:
                table[str(name)] = heat
    except Exception as exc:  # noqa: BLE001 - 热度只是锦上添花
        logger.warning("Theme heat table unavailable: %s", exc)
    _HEAT_TABLE = table
    return table


# 早盘页给不了、但对 A 股有直接意义的几根线，从新浪补。
# 费城半导体是 A 股半导体链最贴的那根（2026-12-08 它 -3.96%，同期纳指 -1.49%）；
# A50 期指是外资对 A 股开盘的直接投票（2026-12-08 用户拍定加入）。
EXTRA_INDICES = ("费城半导体", "A50期指")


def _merge_indices(brief_rows: list, sina_rows: list) -> list:
    """早盘页的指数行，补上它没有、但对 A 股有意义的几根。

    只补 ``EXTRA_INDICES`` 里的，不把新浪整行摊过来：那会让两份数据混在一起，
    读者分不清哪个是早盘页的、哪个是补的。早盘页没有时整行用新浪的；
    新浪挂了就不补。
    """
    rows = list(brief_rows or [])
    spare = list(sina_rows or [])
    if not rows:
        return spare
    have = {str(row.get("name") or "") for row in rows}
    extra = [
        row
        for row in spare
        if str(row.get("name") or "") in EXTRA_INDICES and str(row.get("name") or "") not in have
    ]
    return extra + rows


def _title_grams(title: object) -> set[str]:
    """标题去标点后取相邻两字，用来比「说的是不是同一件事」。"""
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "", str(title or "")).lower()
    return {text[i : i + 2] for i in range(len(text) - 1)}


def _same_topic(left: object, right: object) -> bool:
    """短标题的措辞基本被长标题包住时，判为同题。

    「沪深北交易所调整融资保证金比例」有 14 个二元组，其中 11 个出现在
    「沪深北交易所降低融资保证金比例下限至80%…」里，重合 0.79；而
    「沪深北交易所优化退市制度」与它只重合 0.45。阈值取 0.6。
    """
    first, second = _title_grams(left), _title_grams(right)
    if len(first) < 4 or len(second) < 4:
        return False
    shared = len(first & second)
    return shared >= 4 and shared / min(len(first), len(second)) >= 0.6


def _quote_block(text: str) -> str:
    """Wrap one annotation block in a Markdown quote.

    Server酱 strips HTML, so font size and colour cannot be set directly. A
    quote is the strongest structural cue Markdown still offers: renderers give
    it its own indent and colour, which keeps these annotation blocks distinct
    from the news body.
    """
    return "\n".join("> " + line if line.strip() else ">" for line in text.splitlines())


# Tags that must lead the tag line and stand out from the plain ``#tag`` chips.
_PINNED_TAGS = ("未证实",)


def _format_tags(tags: list[str]) -> list[str]:
    """Render digest tags, pinning emphasis tags to the front and bolding them.

    Server酱 renders Markdown only, so font size cannot be changed; a bold
    full-width bracket is the strongest emphasis available.
    """
    pinned = [tag for tag in tags if tag in _PINNED_TAGS]
    rest = [tag for tag in tags if tag not in _PINNED_TAGS]
    formatted = [f"**【{_escape_markdown(tag)}】**" for tag in pinned]
    formatted.extend(f"`#{_escape_markdown(tag)}`" for tag in rest)
    return formatted


_TICKER_RE = re.compile(r"^(.*?)\s*[（(](\d{6})[)）]\s*$")


def _member_label(member: object) -> str:
    """``旋极信息（300324）`` → ``旋极信息 300324``.

    The bracket was half the readability problem: a ticker code, a direction
    reason and the disclaimer all wore the same full-width pair, so the eye
    could not tell one from another.
    """
    raw = str(member or "").strip()
    match = _TICKER_RE.match(raw)
    if match and match.group(1).strip():
        return f"{_escape_markdown(match.group(1).strip())} {match.group(2)}"
    return _escape_markdown(raw)


def _board_rank(label: str) -> int:
    """``3连板`` → 3，``首板`` → 1。只用来排序。"""
    if label == "首板":
        return 1
    digits = re.sub(r"\D", "", label or "")
    return int(digits) if digits else 0


def _focus_line(theme: dict) -> str:
    """这一行题材在晚报窗口里的盘面迹象与强度。

    读者要的是「这条线最近被点了几次、连续几天、强度多少」，不是内部状态词。
    强度分是 10 个交易日的指数衰减累加（0.8^距今天数 × 档位权重），
    分数本身对读者是黑盒，所以只印它在窗口内的百分位；百分位是相对位置，不需要阈值也能读。
    """
    try:
        score = float(theme.get("focus_score") or 0)
    except (TypeError, ValueError):
        return ""
    if score <= 0:
        return ""
    try:
        streak = int(theme.get("focus_streak") or 0)
        days = int(theme.get("focus_days") or 0)
        window = int(theme.get("focus_window") or 0)
        full = float(theme.get("focus_full") or 0)
        rank = int(theme.get("focus_rank") or 0)
        total = int(theme.get("focus_total") or 0)
    except (TypeError, ValueError):
        streak = days = window = 0
        full = 0.0
        rank = total = 0
    bits: list[str] = []
    # 次数直接写成天数，并把两个极端翻译成人话：9 次和 1 次
    # 对读者是同一个格式的两个数字，不翻译就看不出差别。
    if window and days:
        if days >= window * 0.8:
            bits.append(f"近{window}个交易日中{days}天入选晚报关注（几乎每天）")
        elif days == 1:
            bits.append(f"近{window}个交易日中仅1天入选晚报关注")
        else:
            bits.append(f"近{window}个交易日中{days}天入选晚报关注")
    elif days:
        bits.append(f"晚报关注{days}次")
    if streak >= 2:
        bits.append(f"连续{streak}个交易日入选")
    if rank and total:
        # 印百分位而不是“第 4/48”：48 是窗口内被重点关注过的题材总数，
        # 不是主线题材数，写出来会被误读成“在主线里比”。
        pct = rank / total * 100
        if pct <= 50:
            bits.append(f"强度在{total}个被关注题材中排前{pct:.0f}%")
        else:
            bits.append(f"强度在{total}个被关注题材中排后{100 - pct:.0f}%")
    elif full > 0:
        bits.append(f"强度 {score:.2f}/{full:.2f}")
    # 盘面越强越该提醒：这条线已经被充分交易，强度排前不等于还能跟。
    if theme.get("focus_hot"):
        bits.append("已过热")
    if not bits:
        return ""
    key = str(theme.get("focus_key") or "").strip()
    if str(theme.get("focus_via") or "") == "line" and key:
        return f"  - 盘面（晚报关注题材「{key}」）：" + " · ".join(bits)
    return "  - 盘面（晚报关注）：" + " · ".join(bits)


def _chunked_line(head: str, bits: list, per: int = 3) -> str:
    """标题独占一行，明细每 per 项一行。

    Server酱的 markdown 不认 <br>，长图那边也按段落排版，两边能共同兑现的只有
    「空行分段」。一行塞六个指数在手机上会折成三行且对不齐，拆开后每行都不满。
    """
    if not bits:
        return ""
    lines = [f"**{head}**"]
    for i in range(0, len(bits), per):
        lines.append(" ｜ ".join(bits[i:i + per]))
    return "\n\n".join(lines)


# 收盘时间用固定 +08:00：早报只在京时间跑，不引时区库。
_CN_TZ = timezone(timedelta(hours=8))


def _priced_after_close(item: object) -> bool:
    """新闻是否在收盘后发布：那时的涨跌还没反映这条消息。"""
    stamp = getattr(item, "published_at", None)
    if not isinstance(stamp, datetime):
        return False
    try:
        local = stamp.astimezone(_CN_TZ)
    except (ValueError, OSError):
        return False
    return (local.hour, local.minute) >= (15, 0)


def _board_line(theme: dict, item: object = None) -> str:
    """题材行下面那行「盘面回执」：这组票昨天到底怎么走的。

    2026-12-10 的评估指出四组题材当天全跌，正文却只有「积极影响 + 名单」，
    读者看不出这组昨天根本没走出来。回执只陈述昨日盘面，不改方向判定——
    拿昨日涨跌当「这条新闻算不算数」的前提会瞒掉「昨日涨、今日利空」的线。
    只有全组下跌、且新闻是收盘后才发的，才补一句「次日定价」，因为那种
    情况下「昨天没涨」本来就不能当市场否定的证据。
    """
    board = theme.get("board") or {}
    n = int(board.get("n") or 0)
    priced = int(board.get("priced") or 0)
    if not n or not priced:
        return ""
    # 分母用「有行情」只数：无行情的票既非上涨也非下跌，不能算进分母
    # （12-21 审计第 5 条：3 只有行情全涨写成 3/5 上涨，读者会以为 2 只下跌）。
    denom = priced
    bits = [f"{int(board.get('up') or 0)}/{denom} 上涨"]
    median = board.get("median")
    if isinstance(median, (int, float)):
        bits.append(f"中位 {median:+.2f}%")
    if priced < n:
        bits.append(f"{n - priced} 只无行情")
    date = str(board.get("date") or "")
    m = re.match(r"^(\d{4})(\d{2})(\d{2})$", date)
    if m:
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    scope = f"有行情 {priced} 只" if priced < n else f"本组 {n} 只"
    label = f"盘面回执（{date} 收盘，{scope}）：" if date else "盘面回执："
    text = label + "，".join(bits)
    if board.get("all_down") and _priced_after_close(item):
        # 周末发布的报告没有「收盘后才发布」一说（12-21 审计第 14 条）。
        weekend = False
        stamp = getattr(item, "published_at", None)
        if isinstance(stamp, datetime):
            try:
                weekend = stamp.astimezone(_CN_TZ).weekday() >= 5
            except (ValueError, OSError):
                weekend = False
        if weekend:
            text += "；周末发布，下一交易日定价，昨日跌不代表市场否定这条消息"
        else:
            text += "；收盘后发布，次日定价，昨日跌不代表市场否定这条消息"
    return "  - " + text


def _carrier_line(theme: dict, members: list, brief_doc: object) -> str:
    """题材行下面那行「市场载体」：晚报说这条线今天真被买了哪些票。

    只在「这些票还没出现在本行成员里」时出现——重复的不印，成员表长度与来源
    一个字都不动。载体是证据，不是推荐：所以带上晚报的题材名与涨停家数，让
    读者看得见这是盘面口径，不是本行标题的复述。
    """
    if not brief_doc:
        return ""
    name = str(theme.get("name") or "").strip()
    if not name:
        return ""
    try:
        carrier = next_day.carriers(brief_doc, name)
    except Exception:  # noqa: BLE001 - 载体缺一行不影响正文
        return ""
    if not carrier:
        return ""
    # 成员是「旋极信息（300324）」这种带代码的字符串，movers 里只有名字。
    # 直接比字符串永远对不上，去重会失效——先把括号和代码剥掉再比。
    have = set()
    for m in members or []:
        raw = str(m.get("name") if isinstance(m, dict) else m).strip()
        hit = _TICKER_RE.match(raw)
        have.add((hit.group(1) if hit else raw).replace(" ", "").strip())
    extra = [
        m
        for m in carrier.get("movers") or []
        if str(m.get("name") or "").replace(" ", "") not in have
    ]
    if not extra:
        return ""
    leader = carrier.get("leader") or ""
    extra.sort(
        key=lambda m: (
            0 if str(m.get("name") or "") == leader else 1,
            -_board_rank(str(m.get("board") or "")),
        )
    )
    label = f"市场载体（{carrier.get('theme') or ''}"
    if carrier.get("count"):
        label += f" {carrier['count']} 家涨停"
    label += "）"
    names = []
    for m in extra[:4]:
        bit = _escape_markdown(str(m.get("name") or ""))
        board = str(m.get("board") or "")
        if board:
            bit += f" {board}"
        if board and _board_rank(board) >= 3:
            bit += " · 位置偏高"
        names.append(bit)
    return "  - " + label + "：" + "、".join(names)


def _theme_key(theme: dict) -> str:
    """题材去重键：去括号、去「概念/板块/指数」后缀，与台账口径一致。"""
    name = re.sub(r"[（(][^）)]*[）)]", "", unescape_markdown_label(theme.get("name")))
    return re.sub(r"(概念|板块|指数)$", "", re.sub(r"\s+", "", name))


def _plain_member(member: object) -> str:
    """「中无人机（600760）」→「中无人机」。正主比较要用纯名。"""
    raw = _member_name(member)
    hit = _TICKER_RE.match(raw)
    return hit.group(1).strip() if hit else raw.split("（")[0].strip()


def _member_name(member: object) -> str:
    if isinstance(member, dict):
        return str(member.get("name") or "").strip()
    return str(member or "").strip()


def _dedupe_line(theme: dict, seen: dict, index: int, section: str = "") -> str:
    """同一题材第二次出现时只留一行索引，不重印成员表。

    早报里同一题材常被几条新闻各打一块，名单一字不差，既占版面又像重复
    推荐。主块给关联度最高的那条（首次出现），其余只留索引；成员有新增
    就把差异票列出来，没有就只留索引。
    """
    key = _theme_key(theme)
    if not key:
        return ""
    slot = seen.get(key)
    names = {_member_name(m) for m in (theme.get("members") or [])}
    names.discard("")
    if not slot or (slot.get("index") == index and slot.get("section") == section):
        return ""
    fresh = sorted(names - (slot.get("members") or set()))
    slot["members"] = (slot.get("members") or set()) | names
    slot_section = str(slot.get("section") or "")
    ref = (
        f"见「{_escape_markdown(slot_section)}」第 {slot['index']} 条"
        if slot_section else f"见第 {slot['index']} 条"
    )
    line = (
        f"- **{_escape_markdown(theme.get('name') or '')}**"
        f" · 同题材：{ref}"
    )
    if fresh:
        line += " · 新增：" + "、".join(fresh)
    return line


def _remember_theme(theme: dict, seen: dict, index: int, section: str = "") -> None:
    key = _theme_key(theme)
    if not key:
        return
    names = {_member_name(m) for m in (theme.get("members") or [])}
    names.discard("")
    seen.setdefault(key, {"index": index, "section": section, "members": set()})["members"] |= names


def _render_theme_annotation(
    themes: list,
    brief_doc: object = None,
    seen: dict = None,
    index: int = 0,
    item: object = None,
    section: str = "",
    rendered: list = None,
) -> str:
    """One heading per direction, one line per theme, one disclaimer at the end.

    Before, three brackets shared a single paragraph — ticker, reason,
    disclaimer — and three themes with fifteen names ran together, so a reader
    could not tell where one theme ended and why it was read that way. The
    reason now sits beside the theme name it belongs to, codes lose their
    brackets, and the disclaimer stands on its own line.
    """
    seen = {} if seen is None else seen
    blocks: list[str] = []
    for direction, heading in ((POSITIVE, "积极影响"), (NEGATIVE, "负面影响"), (IMPACT, "影响")):
        # 没有成员股的题材不挂：一行只剩题材名和理由，读者会以为那是可以
        # 直接买的标的池，而实际上池子里一个名字都没取到。
        rows = [
            theme
            for theme in themes
            if theme.get("direction") == direction and (theme.get("members") or [])
        ]
        if not rows:
            continue
        lines = [f"**{heading}**", ""]
        for theme in rows:
            skip = _dedupe_line(theme, seen, index, section)
            if skip:
                lines.append(skip)
                continue
            parts = [f"**{_escape_markdown(theme.get('name') or '')}**"]
            reason = _escape_markdown(direction_note(theme))
            if reason:
                parts.append(reason)
            members = theme.get("members") or []
            board = theme.get("board") or {}
            lines.append("- " + " · ".join(parts))
            _remember_theme(theme, seen, index, section)
            # 2026-12-23 用户方案：删「盘面回执」，改为题材行下的板块数据行。
            sector_line = _sector_line(theme, item)
            if sector_line:
                lines.append(sector_line)
            # 2026-12-23 用户方案第 3 条：关联个股每行一只 + 指标行。
            lines.extend(_stock_lines(theme, members, board, item, rendered=rendered))
            if board.get("lead_missing"):
                reason = str(board.get("lead_reason") or "不在本组")
                lines.append(
                    "  - 主体 "
                    + _escape_markdown(str(board["lead_missing"]))
                    + " "
                    + _escape_markdown(reason)
                )
            carrier_line = _carrier_line(theme, members, brief_doc)
            if carrier_line:
                lines.append(carrier_line)
        blocks.append("\n".join(lines))
    pending = [
        theme
        for theme in themes
        if theme.get("direction") not in (POSITIVE, NEGATIVE, NEUTRAL, IMPACT)
        and (theme.get("members") or [])
    ]
    if pending:
        lines = ["**方向待定**", ""]
        for theme in pending:
            skip = _dedupe_line(theme, seen, index, section)
            if skip:
                lines.append(skip)
                continue
            row = f"- **{_escape_markdown(theme.get('name') or '')}**"
            members = theme.get("members") or []
            lines.append(row)
            _remember_theme(theme, seen, index, section)
            lines.extend(_stock_lines(theme, members, theme.get("board") or {}, item, rendered=rendered))
        blocks.append("\n".join(lines))
    if not blocks:
        return ""
    return "\n\n".join(blocks)


def _safe_url(value: object) -> Optional[str]:
    """Return an HTML/Markdown-safe HTTP(S) URL, or None for unsafe URLs."""
    raw = str(value).strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return None
    try:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            return None
        parsed.port
    except (TypeError, ValueError):
        return None
    encoded = quote(raw, safe=_URL_SAFE_CHARS)
    return html.escape(encoded, quote=True)


def _pangu(text: str) -> str:
    """Insert a space between CJK and ASCII letters/digits (Pangu spacing)."""
    text = re.sub(rf"({_CJK})({_ASCII})", r"\1 \2", text)
    text = re.sub(rf"({_ASCII})({_CJK})", r"\1 \2", text)
    return text


def _calendar_text(value: object) -> str:
    """日历行的统一出口：先转义再盘古空格，「·」两侧各铺一个空格。

    事件与备注是抓来的整句：中英文之间没有空格、分隔点两侧宽窄不一。
    题材与个股行走的是 ``_pangu(_escape_markdown(...))``，日历行原来只
    转义不排版，这里补进同一条流水线。
    """
    return re.sub(r"\s*·\s*", " · ", _pangu(_escape_markdown(value)))


LABELS = {
    "en": {
        "header": "Kenny's Horizon Daily",
        "source": "Source",
        "background": "Background",
        "discussion": "Discussion",
        "references": "References",
        "tags": "Tags",
        "themes": "Themes",
        "premarket": "Overnight tape",
        "overnight_map": "US movers → A-share themes",
        "morning_news": "Morning headlines we did not cover",
        "overnight_asof": "US after-hours {date}",
        "calendar": "Today's calendar",
        "asia_open": "Asia open",
        "asia_closed": "Asia closed today",
        "cn_closed": "China A-shares closed today ({reason}); opening moves and today's themes are not printed",
        "cn_closed_noreason": "China A-shares closed today; opening moves and today's themes are not printed",
        "premarket_note": "Backdrop only; the map is not a recommendation. The US overnight session reprices from 10:00 Beijing",
        "overnight_closed": "US market closed yesterday for {reason}",
        "selected_items": "From {total} items, {selected} important content pieces were selected",
        "empty_analyzed": "Analyzed {total} items, but none met the importance threshold.",
        "empty_body": (
            "No significant developments today. This might indicate:\n"
            "- A quiet day in your tracked sources\n"
            "- The AI score threshold is too high\n"
            "- Your information sources need expansion\n\n"
            "Consider:\n"
            "1. Lowering the configured profile threshold\n"
            "2. Adding more diverse information sources\n"
            "3. Checking if the AI model is working correctly\n"
        ),
    },
    "zh": {
        "header": "Kenny's Horizon 新闻精选早报",
        "source": "来源",
        "background": "背景",
        "discussion": "社区讨论",
        "references": "参考链接",
        "tags": "标签",
        "themes": "A股题材",
        "premarket": "隔夜外围",
        "overnight_map": "关键个股 → A股映射",
        "morning_news": "要闻补充",
        "overnight_asof": "美东 {date} 盘后",
        "calendar": "今日日历",
        "asia_open": "亚太今日开盘",
        "asia_closed": "亚太今日休市",
        "cn_closed": "**今日 A 股休市（{reason}）**：开盘异动与今日关注题材不印",
        "cn_closed_noreason": "**今日 A 股休市**：开盘异动与今日关注题材不印",
        "opening_title": "开盘异动",
        "premarket_note": "隔夜情绪参考，非题材推荐；美股夜盘北京时间 10:00 起会再定价",
        "overnight_closed": "昨夜美股因{reason}休市",
    "overnight_unmapped": "暂无对应题材",
        "selected_items": "从 {total} 条内容中筛选出 {selected} 条重要资讯。",
        "empty_analyzed": "已分析 {total} 条内容，但没有达到重要性阈值的条目。",
        "empty_body": (
            "今日暂无重要动态，可能原因：\n"
            "- 今天关注的信息源较平静\n"
            "- AI 评分阈值设置过高\n"
            "- 信息源种类有待扩充\n\n"
            "建议：\n"
            "1. 降低当前 Profile 的过滤阈值\n"
            "2. 添加更多多样化的信息源\n"
            "3. 检查 AI 模型是否正常工作\n"
        ),
    },
}


@dataclass(frozen=True)
class SummaryItemView:
    item: ContentItem
    index: int
    global_index: int
    group_count: int
    title: str
    score: float | str
    anchor_id: str


@dataclass(frozen=True)
class SummaryGroupView:
    profile_id: str
    name: str
    items: List[SummaryItemView]


@dataclass(frozen=True)
class DailySummaryView:
    groups: List[SummaryGroupView]
    item_count: int


class DailySummarizer:
    """Generates daily Markdown summaries from pre-analyzed content items."""

    def __init__(
        self,
        profile_names: Optional[Dict[str, Dict[str, str]]] = None,
        profile_order: Optional[List[str]] = None,
        ai_client: object = None,
    ):
        self.profile_names = profile_names or {}
        self.profile_order = profile_order or []
        # 2026-12-21：早报「重点注意题材」需模型综合判断；不传则降级不印。
        self.ai_client = ai_client

    @staticmethod
    def _profile_id(item: ContentItem) -> str:
        if item.processing:
            return item.processing.classification.profile
        return item.profile if isinstance(item.profile, str) else "unclassified"

    def profile_name(self, profile_id: str, language: str) -> str:
        names = self.profile_names.get(profile_id, {})
        return names.get(
            language,
            names.get(
                "default",
                profile_id.replace("-", " ").replace("_", " ").title(),
            ),
        )

    def build_view(
        self,
        items: List[ContentItem],
        language: str,
    ) -> DailySummaryView:
        grouped_items: Dict[str, List[ContentItem]] = {}
        for item in items:
            grouped_items.setdefault(self._profile_id(item), []).append(item)

        ordered_groups = list(grouped_items.items())
        if self.profile_order:
            order = {
                profile_id: index
                for index, profile_id in enumerate(self.profile_order)
            }
            ordered_groups = sorted(
                ordered_groups,
                key=lambda group: order.get(group[0], len(order)),
            )

        groups = []
        global_index = 1
        for profile_id, profile_items in ordered_groups:
            # 同一板块内两条改写后的标题完全相同，就是同一事件被两个源各收了一次：
            # 只留先到的一条（已按评分排好），避免同一发布占两条。
            _kept: List[ContentItem] = []
            _seen_titles: set = set()
            for _it in profile_items:
                _art = _it.processing.artifacts.get(language) if _it.processing else None
                _tt = _attach_company_name(
                    normalize_language(_art.title if _art else _it.title, language)
                )
                _key = re.sub(r"[\s\W_]+", "", str(_tt or "")).lower()
                if _key and _key in _seen_titles:
                    logger.info("digest: drop duplicate title in %s: %s", profile_id, _tt)
                    continue
                _seen_titles.add(_key)
                _kept.append(_it)
            profile_items = _kept
            view_items = []
            for index, item in enumerate(profile_items, start=1):
                artifact = (
                    item.processing.artifacts.get(language)
                    if item.processing
                    else None
                )
                analysis = item.processing.analysis if item.processing else None
                view_items.append(
                    SummaryItemView(
                        item=item,
                        index=index,
                        global_index=global_index,
                        group_count=len(profile_items),
                        title=_attach_company_name(
                            normalize_language(
                                artifact.title if artifact else item.title, language
                            )
                        ),
                        score=(
                            analysis.score
                            if analysis and analysis.score is not None
                            else "?"
                        ),
                        anchor_id=self._item_anchor(profile_id, index),
                    )
                )
                global_index += 1
            groups.append(
                SummaryGroupView(
                    profile_id=profile_id,
                    name=normalize_language(
                        self.profile_name(profile_id, language), language
                    ),
                    items=view_items,
                )
            )
        return DailySummaryView(groups=groups, item_count=len(items))

    @staticmethod
    def _item_anchor(profile_id: str, index: int) -> str:
        safe_profile_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", profile_id).strip("-")
        return f"item-{safe_profile_id or 'unclassified'}-{index}"

    async def generate_summary(
        self,
        items: List[ContentItem],
        date: str,
        total_fetched: int,
        language: str = "en",
        opening_snapshot: Optional[Dict] = None,
        event_note: str = "",
    ) -> str:
        """Generate daily summary in Markdown format.

        Items are rendered in score-descending order (already sorted by orchestrator).

        Args:
            items: High-scoring content items (already enriched)
            date: Date string (YYYY-MM-DD)
            total_fetched: Total number of items fetched before filtering
            language: Output language, either "en" or "zh"

        Returns:
            str: Markdown formatted summary
        """
        labels = LABELS.get(language, LABELS["en"])

        if not items:
            return self._generate_empty_summary(date, total_fetched, labels, language)

        # 这一段的格式（H1 与统计行引用块）被 tests/test_summarizer.py 断言住：
        # 改标题或统计行的写法，要在同一个 PR 里同步改那里的断言。
        if language == "zh":
            # 标题只写日期与星期：早报 09:02 起跑、数据到 09:45 才齐，
            # 写任何固定时刻都会与正文对不上。
            header = (
                f"# 新闻早报 {date} {_weekday_cn(date, long=True)}\n\n"
                f"> {labels['selected_items'].format(total=total_fetched, selected=len(items))}\n\n"
                "---\n\n"
            )
        else:
            header = (
                f"# {labels['header']} - {date}\n\n"
                f"> {labels['selected_items'].format(total=total_fetched, selected=len(items))}\n\n"
                "---\n\n"
            )

        toc_sections = []
        body_sections = []
        view = self.build_view(items, language)
        if language == "zh":
            _cache_news_titles(view, date)
        # 早盘页一次请求就够：隔夜映射、今早要闻与今日日历共用同一份，重复请求
        # 只会多撞一次 429。要闻要落进中国股市板块，所以取数得排在正文之前。
        # 09:02 起跑，早盘页 09:25 才定稿：等到定稿再读，别拿半份快照。
        brief = await fetch_premarket(at=PREMARKET_READY) if language == "zh" else None
        if language == "zh":
            await self._attach_stock_summaries(items, date)
        morning_placed = False
        for group in view.groups:
            profile_name = _escape_markdown(group.name)
            if language == "zh":
                profile_name = _pangu(profile_name)
            # 板块名用 span 挂样式：字号要压过下面的数字列表，同时保持与正文
            # 板块标题同色。profile_name 已经过 _escape_markdown，这里不能再转义，
            # 否则 span 的尖括号会被写成 \<。
            # 板块名之后必须空一行：列表紧贴段落时，渲染器会把「1. …」当成
            # 正文而不是有序列表，几条标题就挤在同一行里。
            toc_entries = [
                f'<span class="toc-group">{profile_name}</span>'
                "（标题汇总如下，详情下滑阅读）",
                "",
            ]
            for view_item in group.items:
                title = _escape_markdown(view_item.title)
                if language == "zh":
                    title = _pangu(title)
                toc_entries.append(
                    f"{view_item.index}. [{title}](#{view_item.anchor_id}) "
                    f"\u2b50\ufe0f {view_item.score}"
                )
            toc_sections.append("\n".join(toc_entries))
            # 要闻补充跟在「中国股市」这份标题汇总之后，属于汇总区，不进正文详情区。
            if language == "zh" and group.profile_id == CHINA_MARKET_PROFILE:
                entries = self._morning_news_entries(items, labels, brief)
                if entries:
                    toc_sections.append(
                        "\n".join([f"**{labels['morning_news']}**", "", *entries])
                    )
                    morning_placed = True
            body_sections.append(f"## {profile_name}\n\n")
            body_sections.extend(
                self._format_item(
                    view_item.item,
                    labels,
                    language,
                    view_item.index,
                    heading_level=3,
                    anchor_id=view_item.anchor_id,
                    title_override=view_item.title,
                    score_override=view_item.score,
                    section=group.name,
                )
                for view_item in group.items
            )
        # 五个板块整块缺席时给读者一句说明（12-21 审计第 16 条）：
        # 其他科技源当日 0 条或 403，不静默消失。
        if language == "zh" and not any(
            getattr(g, "profile_id", "") == "tech-news" for g in view.groups
        ):
            toc_sections.append("<span class=\"toc-group\">其他科技行业动态</span>（今日无入选）")
            body_sections.append("## 其他科技行业动态\n\n今日无入选（科技类信源当日 0 条或 403，详见运行日志）。\n")
        # 中国股市当天没有达标新闻时，没有可挂的汇总段落，退到汇总末尾。
        if language == "zh" and not morning_placed:
            entries = self._morning_news_entries(items, labels, brief)
            if entries:
                toc_sections.append(
                    "\n".join([f"**{labels['morning_news']}**", "", *entries])
                )

        toc = "\n\n".join(toc_sections) + "\n\n---\n\n"
        # 今天开不开市，是这一屏最先要回答的问题：休市时开盘异动与题材判断都
        # 没有内容可给，日历与隔夜外围照旧。判据只认报价日期——开盘块当天落了
        # 快照就是开市，没落才问一次东财；问不到是 None，不是休市。
        trading: Optional[bool] = None
        if language == "zh":
            # 2027-01-01：开盘块快照非空不等于开市——休市日板块表（boards）照
            # 样能取到实时快照，只有当日封板池（today）有数才算开市。否则会跳过
            # 交易日历判定，把休市日当交易日：不印休市提示，还照印「早盘观察」。
            trading = (
                True
                if (opening_snapshot or {}).get("today")
                else self._trading_day(date)
            )
            if trading is None:
                # 判不出来时两块的处理不一样：开盘块自己有 qdate 校验，取不到
                # 就当天空着，可以照试；题材块读的是昨晚晚报，没有第二道校验，
                # 只能不印——把昨日判断印在今天的标题下，比少一块更糟。
                logger.warning(
                    "Session state for %s unknown; today's themes withheld", date
                )
        banner = self._closed_banner(labels, date, trading) if language == "zh" else ""
        premarket = (
            await self._overnight_block(labels, brief, date, event_note) if language == "zh" else ""
        )
        opening_block = (
            await self._opening_block(labels, date, opening_snapshot)
            if language == "zh" and trading is not False
            else ""
        )
        calendar = self._calendar_block(labels, brief) if language == "zh" else ""
        # 晚报只读一次：三类桶和「市场载体」都要用，分两处各拉一遍没必要。
        # trading_day 在这里传进去，省掉 load 内部再问一次东财。
        self._brief_doc = None
        if language == "zh":
            try:
                self._brief_doc = await asyncio.to_thread(
                    next_day.load, date, trading_day=bool(trading)
                )
            except Exception as exc:  # noqa: BLE001 - 拿不到晚报不该拖垮早报
                logger.warning("Next-day brief unavailable: %s", exc)
        # 2027-01-01：休市日（trading is False）与判不出开不开市（None）都不印
        # 「早盘观察（承接昨日晚报）」——该块是「昨日题材 + 今日 09:45 数据检验」，
        # 没有今日开盘就没有检验，印出来全是「—」与 0 分；顺带不写 theme_verify
        # 与早盘强度明细（休市日样本不进三态五日窗）。
        nextday = (
            await self._next_day_block(items, date)
            if language == "zh" and trading is True
            else ""
        )
        # 第三句个股要等题材段才有题材与成员，所以在这里回填到隔夜块末尾。
        # 顺序仍是「因子 → 映射 → 个股」，插在分隔线之前，不单起一段。
        if language == "zh" and premarket:
            stock_line = self._macro_stock_line(
                getattr(self, "_macro_payload", None), getattr(self, "_nextday_rows", None)
            )
            if stock_line:
                trimmed = premarket.rstrip()
                if trimmed.endswith("---"):
                    body = trimmed[: trimmed.rfind("---")].rstrip()
                    premarket = f"{body}\n\n{stock_line}\n\n---\n\n"
                else:
                    premarket = f"{trimmed}\n\n{stock_line}\n\n"
        # 前缀辅助内容（今日日历、开盘异动、今日建议关注题材）连续排在新闻正文
        # 之前，与五个板块之间用一条分隔线断开：它们回答「今天要注意什么」，
        # 板块回答「发生了什么」，读者先扫前者再进正文。
        aux = "\n\n".join(
            block.rstrip() for block in (calendar, opening_block, nextday) if block.strip()
        )
        body = (
            header + banner + premarket
            + (aux + "\n\n---\n\n" if aux else "")
            + toc + "".join(body_sections)
        )
        if language == "zh":
            body += "\n\n---\n\n*本报告由 Kenny’s Horizon 智能体基于市场信息自动生成，不构成任何投资建议。*\n"
        # 读者不需要看数据来源署名：题材成员已经内嵌在「今日建议关注题材」里，
        # 页脚再挂一行只会把正文挤长。
        text = normalize_language(body, language)
        # 三行以上连续空行压成一个：块间只要一个空行，长图不会被无意义的空白
        # 拉高，Server酱 那边本来也只认段落。
        text = re.sub(r"\n{3,}", "\n\n", text)
        # 五个板块平级。科技三组过去被折成「其他科技行业动态」下的三级标题，
        # 于是同一层目录里出现了两种颜色和字号（二级蓝、三级绿）；现在都走
        # 二级标题，板块名一致放大，板块之间靠样式拉开间距。
        return text

    async def _attach_stock_summaries(self, items: List[ContentItem], date: str) -> None:
        """2026-12-23：为题材关联个股挂一句话总结（贴合该新闻的推荐理由 + 盘面指标提示机会/风险）。

        无 ai_client / 模型失败 / 校验不过 → 不挂，页面留空，不挡出报。
        """
        client = getattr(self, "ai_client", None)
        if client is None:
            return
        from .prompting.stock_summary import STOCK_SUMMARY_SYSTEM, STOCK_SUMMARY_USER, build_blocks
        from .utils import parse_json_response

        today = str(date or "").replace("-", "")
        root = "data"
        entries = []
        for item in items:
            themes = (item.metadata or {}).get("ashare_themes") or []
            if not themes:
                continue
            rows = []
            for t in themes:
                if not isinstance(t, dict) or not (t.get("members") or []):
                    continue
                board = t.get("board") or {}
                metric_rows = _stock_metric_rows(t, t.get("members") or [], board, root=root, today=today)
                if not metric_rows:
                    continue
                board_text = _sector_line(t, item, root=root, today=today).replace("  - 板块：", "").strip()
                members = []
                for r in metric_rows:
                    # 2027-01-01 用户放开：个股前日/前5日主力净额（flow_bits）一并进模型输入。
                    avail = [
                        b for b in list(r["bits"]) + list(r.get("flow_bits") or [])
                        if "—" not in b
                    ]
                    members.append({
                        "name": r["name"], "code": r["code"], "note": r["note"],
                        "metrics": " · ".join(avail),
                    })
                rows.append({
                    "name": t.get("name"), "direction": t.get("direction"),
                    "reason": direction_note(t), "board": board_text, "members": members,
                    "_orig": t, "_codes": {r["code"] for r in metric_rows if r["code"]},
                })
            if rows:
                analysis = getattr(getattr(item, "processing", None), "analysis", None)
                entries.append({"title": getattr(item, "title", ""),
                                "summary": getattr(analysis, "summary", "") if analysis else "",
                                "themes": rows})
        if not entries:
            return
        try:
            response = await client.complete(
                system=STOCK_SUMMARY_SYSTEM,
                user=STOCK_SUMMARY_USER.format(date=date, blocks=build_blocks(entries)),
            )
        except Exception as exc:  # noqa: BLE001 - 可选节，失败留空
            logger.warning("Stock summaries model failed: %s", exc)
            return
        parsed = parse_json_response(response)
        if not isinstance(parsed, dict):
            return
        by_theme = {}
        for e in entries:
            for t in e["themes"]:
                by_theme.setdefault(str(t.get("name") or ""), (t, t.get("_codes") or set()))
        for row in parsed.get("summaries") or []:
            if not isinstance(row, dict):
                continue
            theme = str(row.get("theme") or "").strip()
            code = str(row.get("code") or "").strip()
            text = str(row.get("summary") or "").strip()
            if not theme or not code or not text or len(text) > 80:
                continue
            hit = by_theme.get(theme)
            if not hit or code not in hit[1]:
                continue
            t = hit[0].get("_orig") or hit[0]
            t.setdefault("stock_summaries", {})[code] = text

    async def _next_day_block(self, items: List[ContentItem], date: str) -> str:
        """昨晚晚报的三类判断，与今早的新闻覆盖交叉成一张坐标。

        晚报回答的是「钱明天往哪走」，早报回答的是「今天发生了什么」，而早报只从
        标题措辞里找答案。两边过去没有接口：2026-11-19 晚报点了六条线，11-20 早报
        只碰上一条，因为一条被晚报称作主线的题材，只有当天恰好有对应的新闻才会出现
        在早报里。

        这里把晚报读回来做交叉，得到四格：有判断且有新闻、有判断但今天没新闻、
        有新闻但晚报没点名。第三格是早报自己长出来的新苗头，缺了它，早报就退化
        成复述昨晚的结论。
        """
        # 每次进来先清空：同一实例复用（测试、批量跑）时不能拿到上一轮的题材行。
        self._nextday_rows = None
        themes: List[str] = []
        for item in items:
            for theme in (item.metadata or {}).get("ashare_themes") or []:
                name = str(theme.get("name") or "").strip()
                if name and name not in themes:
                    themes.append(name)
        # 2026-12-21 改版：早盘观察以晚报 7 题材 + 09:45 数据为主体，早报无题材也照印。
        if not themes:
            logger.info("Cross matrix: 早报无题材，仅印晚报承接观察")
        doc = getattr(self, "_brief_doc", None)
        if not doc:
            logger.info("Cross matrix: 未读到 %s 晚报，跳过（早报题材 %d 个）", date, len(themes))
            return ""
        # 三态回验的语料就是本轮的候选新闻（标题 + 摘要），不再发请求。
        articles = []
        for item in items:
            analysis = getattr(getattr(item, "processing", None), "analysis", None)
            articles.append(
                {
                    "title": str(getattr(item, "title", "") or ""),
                    "summary": str(getattr(analysis, "summary", "") or ""),
                }
            )
        # today 传早报自己的日期：判定层要读当天开盘窗口的快照，
        # 那是「今天封没封」，与晚报来源日期不是一回事。
        # 监管异动名单：晚报页面 JSON 块里若有名单上的票（2026-12-15 华新精科），
        # 早报不再把它当关注票印出来，也不印点它名的观察点。
        blocked = None
        try:
            from ..processing import focus_history as _focus_history

            blocked = _focus_history.recent_risk_names()
        except Exception as exc:  # noqa: BLE001 - 名单读不到不挡早报
            logger.warning("Focus risk names unavailable: %s", exc)
        result = next_day.cross(doc, themes, articles, today=date, blocked=blocked)
        rows = result.get("rows") or []
        # 隔夜块先于题材段生成，个股那句要等这里才有料，所以把行留在实例上，
        # 由 generate_summary 回填——不在 _overnight_block 里再拉一次晚报。
        self._nextday_rows = rows
        if not rows:
            logger.info("Cross matrix: 晚报三类桶为空，跳过（早报题材 %d 个）", len(themes))
            return ""
        snapshot = next_day.opening_snapshot(date)
        strength_items = next_day.watch_strength_items(result, snapshot, limit=5)
        # 2026-12-22 审计 P0-3/P2：评分明细与同质度落盘（只留痕，不改页面与排名）。
        try:
            next_day.dump_watch_strength(
                date, next_day.watch_strength_detail(result, snapshot, limit=5)
            )
        except Exception as exc:  # noqa: BLE001 - 落盘失败不影响早报
            logger.warning("Watch strength detail dump failed: %s", exc)
        focus = await self._watch_focus(items, result, snapshot, strength_items, date)
        block = next_day.render_morning_watch(result, snapshot, focus=focus)
        # 三态分布落盘，便于回看「晚报点的线第二天到底有没有事」。落盘失败不影响早报。
        dist = theme_verify.summarize(result)
        theme_verify.dump(date, result)
        logger.info(
            "Theme verify: 利好 %d 行，中性 %d 行，利空 %d 行",
            dist["new"],
            dist["none"],
            dist["adverse"],
        )
        if not block:
            logger.info("Cross matrix: 渲染结果为空，跳过（晚报行 %d 条）", len(rows))
            return ""
        # 一行日志回答「这期坐标印了什么」：每档多少行、其中几行今天有新闻，
        # 以及晚报没点名、由早报自己长出来的题材有几个。缺了它，出了空块只能
        # 靠猜是没数据还是被闸挡了。
        per_bucket: dict = {}
        for row in rows:
            stat = per_bucket.setdefault(str(row.get("bucket") or ""), [0, 0])
            stat[0] += 1
            if row.get("stories"):
                stat[1] += 1
        detail = "，".join(f"{b} {c}行/{h}行有新闻" for b, (c, h) in per_bucket.items())
        gap = int(result.get("gap_days") or 0)
        logger.info(
            "Cross matrix: 早报题材 %d 个，晚报行 %d 条（%s），中性 %d 行，晚报未点名 %d 个%s",
            len(themes),
            len(rows),
            detail,
            sum(1 for row in rows if not row.get("stories")),
            len(result.get("fresh") or []),
            f"，晚报日期 {result.get('source_date')}（落后 {gap} 天）" if gap else "",
        )
        return "\n\n---\n\n" + block

    async def _watch_focus(
        self,
        items: List[ContentItem],
        result: dict,
        snapshot: Optional[dict],
        strength_items: List[dict],
        date: str,
    ) -> List[dict]:
        """重点注意题材：模型综合早盘强度、开盘异动、隔夜映射与候选新闻。

        只从候选题材里选；无 client、模型失败或校验不过一律返回空表，
        版面写「模型未返回有效判断」，不拿规则结果冒充模型判断。
        """
        client = getattr(self, "ai_client", None)
        if client is None:
            return []
        from .prompting.watch_focus import WATCH_FOCUS_SYSTEM, WATCH_FOCUS_USER
        from .utils import parse_json_response

        def _fold(text: object) -> str:
            return re.sub(r"[\s（）()·]", "", unescape_markdown_label(text))

        strength_txt = "\n".join(
            f"- {it['theme']}（{it['tag']}{'·' + it['bucket'] if it.get('bucket') else ''}）："
            f"强度 {it['grade']}（{it['score']} 分），涨停 {it['limit_up'] if it['limit_up'] is not None else '—'} 家，"
            f"板块 {next_day._fmt_pct(it['pct'])}，主力净额 {next_day._fmt_net(it.get('main_force_net'))}"
            + f"；依据：{'、'.join(it['reasons']) or '—'}"
            for it in strength_items
        ) or "—"

        today = (snapshot or {}).get("today") if isinstance(snapshot, dict) else None
        opening_bits: List[str] = []
        if isinstance(today, dict):
            opening_bits.append(f"09:45 封板 {today.get('sealed_open')} 只")
            if today.get("broken_open") is not None:
                opening_bits.append(f"炸板 {today.get('broken_open')} 只")
            opening_bits.append(f"最高 {today.get('max_board') or 0} 板")
            tops = [
                f"{x.get('name')} {x.get('lbc')} 板"
                for x in (today.get("top_boards") or [])
                if isinstance(x, dict) and x.get("name") and x.get("lbc")
            ]
            if tops:
                opening_bits.append("连板：" + "、".join(tops))
        for b in (snapshot or {}).get("boards") or [] if isinstance(snapshot, dict) else []:
            if isinstance(b, dict) and b.get("board"):
                opening_bits.append(f"行业 {b['board']} {b.get('change')}%")
        opening_txt = "；".join(opening_bits) or "—"

        over = getattr(self, "_overnight_snapshot", None) or {}
        over_bits: List[str] = []
        idx_txt = "、".join(
            f"{r.get('name')} {r.get('pct'):+.2f}%"
            for r in (over.get("indices") or [])
            if isinstance(r, dict) and r.get("name") and isinstance(r.get("pct"), (int, float))
        )
        if idx_txt:
            over_bits.append(idx_txt)
        for key in ("macro_line", "macro_map", "event_note"):
            val = str(over.get(key) or "").strip()
            if val:
                over_bits.append(val)
        overnight_txt = "；".join(over_bits) or "—"

        news_lines: List[str] = []
        news_themes: List[str] = []
        for i, item in enumerate(items[:10], 1):
            title = str(getattr(item, "title", "") or "").strip()
            score = getattr(getattr(item, "processing", None), "analysis", None)
            score = getattr(score, "score", "") if score else ""
            summary = getattr(getattr(getattr(item, "processing", None), "analysis", None), "summary", "") or ""
            themes = [
                str(t.get("name") or "").strip()
                for t in (getattr(item, "metadata", None) or {}).get("ashare_themes") or []
                if isinstance(t, dict) and t.get("name")
            ]
            for t in themes:
                if t not in news_themes:
                    news_themes.append(t)
            news_lines.append(
                f"《{title}》（题材：{'、'.join(themes) or '—'}）：{str(summary)[:70]}"
            )
        news_txt = "\n".join(news_lines) or "—"

        candidates: List[str] = []
        for it in strength_items:
            if it.get("theme") and it["theme"] not in candidates:
                candidates.append(it["theme"])
        for t in news_themes[:8]:
            if t not in candidates:
                candidates.append(t)
        if not candidates:
            return []
        try:
            response = await client.complete(
                system=WATCH_FOCUS_SYSTEM,
                user=WATCH_FOCUS_USER.format(
                    date=date,
                    strength=strength_txt,
                    opening=opening_txt,
                    overnight=overnight_txt,
                    news=news_txt,
                    candidates="、".join(candidates),
                ),
            )
        except Exception as exc:  # noqa: BLE001 - 可选节，失败不挡出报
            logger.warning("Watch focus model failed: %s", exc)
            return []
        parsed = parse_json_response(response)
        if not isinstance(parsed, dict):
            logger.warning("Watch focus: model output not JSON")
            return []
        allowed = {_fold(c) for c in candidates}
        out: List[dict] = []
        for row in parsed.get("focus") or []:
            if not isinstance(row, dict):
                continue
            theme = str(row.get("theme") or "").strip()
            why = str(row.get("why") or "").strip()
            if not theme or not why or _fold(theme) not in allowed:
                continue
            if any(_fold(theme) == _fold(x["theme"]) for x in out):
                continue
            out.append({"theme": theme, "why": why[:120], "risk": str(row.get("risk") or "").strip()[:80] or "—"})
            if len(out) >= 3:
                break
        return out

    async def _overnight_block(
        self,
        labels: dict,
        brief: Optional[dict] = None,
        date: str = "",
        event_note: str = "",
    ) -> str:
        """Overnight US tape as backdrop, printed above the table of contents.

        Never a pick: across the five sessions to 2026-11-20, none of the
        thirty mapped themes reached the top 100 of lianban's heat board
        (median rank 575), so the block carries the move and the map and says
        in one line that it is not a recommendation.

        映射只取早盘页：那张表是连板网按当天题材热度自己排的，还带「当日热度
        第N」——题材当天有没有进热度榜，是它比固定票单多出来的东西。取不到就不
        印这一行，不用固定票单顶替（2026-11-28 周六印的就是固定票单，看着像隔夜
        在给 A 股指路，其实跟当天主线无关）。

        新浪那份仍要拉：五个指数和「美东 X 收盘」这个日期只有它给，早盘页不带。
        """
        # 亚太开盘与新浪互不依赖：一边断了，另一边照常。
        # 港股 09:30 开盘：早报 09:02 起跑，不等到这一刻就会印成「（未开盘）」。
        # FedWatch 走 urllib 主路 + 无头浏览器兜底（见 processing/fedwatch.py），
        # 两种都是阻塞调用，塞进线程里跟另外两路一起等，不占事件循环。
        asia, sina, fw = await asyncio.gather(
            fetch_asia_open(at=ASIA_OPEN_BELL),
            fetch_overnight(),
            asyncio.to_thread(fedwatch.fetch_fedwatch),
            return_exceptions=True,
        )
        if isinstance(asia, BaseException):
            logger.warning("Asia open tape failed: %s", asia)
            asia = None
        if isinstance(sina, BaseException):
            logger.warning("Overnight tape failed: %s", sina)
            sina = None
        if isinstance(fw, BaseException):
            logger.warning("FedWatch failed: %s", fw)
            fw = None

        # 昨夜休市时，前一交易日的涨跌对今早没有任何增量信息：把它印出来再加
        # 一句「美东 11-25 收盘」，读者要先做一次日期换算才知道这条已经隔了一天。
        # 只报原因，不报数。
        holiday = (sina or {}).get("holiday") or {}
        if holiday:
            indices: list = []
            mapping: list = []
            close = ""
        else:
            indices = list((brief or {}).get("indices") or [])
            mapping = (brief or {}).get("mapping") or []
            close = (sina or {}).get("close_date") or ""
            indices = _merge_indices(indices, (sina or {}).get("indices") or [])
            # 映射优先用自建的：池子、异动门槛、美股→A股题材都在仓库里，连板网
            # 哪天改版也不影响——它丢过映射里的热度，就是现成的例子。自建拿不到
            # 才回退到早盘页那份（那份没有就整行不印，不拿固定票单顶替）。
            own = await fetch_us_movers()
            if own:
                mapping = own
            elif mapping:
                logger.warning(
                    "US movers unavailable; falling back to the pre-market page's %d rows",
                    len(mapping),
                )
            if _is_weekend(date):
                mapping = []

        indices_line = ""
        if indices:
            bits = [
                f"{_escape_markdown(row['name'])} {_pct_value(row['pct']):+.2f}%"
                for row in indices
            ]
            indices_line = _chunked_line(labels["premarket"], bits)
        movers_line = ""
        etf_line = ""
        if mapping:
            heat = _theme_heat()
            rows = []
            etf_bits: dict = {}
            for row in mapping:
                label = f"{_escape_markdown(row['us'])} {_pct_value(row['pct']):+.2f}%"
                # 杠杆 ETF 单列一行：它自带 3 倍放大，半导体跌 4% 它就跌 12%，
                # 排进个股榜是必然的，但那不说明哪家公司出了事（2026-12-08 用户拍定）。
                if row.get("kind") == "etf":
                    # 分组顺序由 us_movers.ETF_GROUPS 决定，这里只按组归拢。
                    etf_bits.setdefault(str(row.get("group") or "其他"), []).append(label)
                    continue
                themes = "、".join(
                    f"{_escape_markdown(theme['name'])}·热度{theme['rank'] or heat.get(theme['name'])}"
                    if (theme.get("rank") or heat.get(theme["name"]))
                    else _escape_markdown(theme["name"])
                    for theme in row["themes"]
                )
                # 没有映射的票不要印成裸标签：那会让读者以为漏了内容。
                rows.append(
                    f"{label}（{themes}）" if themes else f"{label}（{labels['overnight_unmapped']}）"
                )
            if rows:
                movers_line = _chunked_line(labels["overnight_map"], rows)
            if etf_bits:
                # 三组各一行（2026-12-11 用户拍定）：标题只出一次，组名当行首，
                # 空行分段与其余块一致；组顺序沿用上游，不在这里重排。
                parts = [f"{group}：" + " ｜ ".join(bits) for group, bits in etf_bits.items()]
                etf_line = "\n\n".join(["**外盘重要ETF**"] + parts)

        # 顺序按时间走：隔夜美股 → 个股映射 → 美东收盘那句注 → 今早亚太开盘。
        # 亚太压到最后，因为它是这一屏里唯一「正在发生」的数据，紧挨着正文更好找。
        lines: list[str] = []
        if holiday:
            reason = holiday.get("zh") or holiday.get("en") or ""
            if reason:
                lines.append(labels["overnight_closed"].format(reason=reason))
        if indices_line:
            lines.append(indices_line)
        if movers_line:
            lines.append(movers_line)
        if etf_line:
            lines.append(etf_line)
        # 指数只说涨跌，因子才说传导：费半 -4.69% 要落到「半导体承压」上，
        # 读者才知道今天开盘该盯哪条线。缺项写「未取到」，不补 0。
        # 因子挂在 ``fetch_overnight()`` 的返回（sina）上，不在 ``brief``——
        # 后者是早盘页那份（indices/mapping/news/calendar），从来没有 macro 字段。
        # 2026-12-11 接 S1 时才发现这处取错来源：上一轮只手动调过 ``_macro_lines``，
        # 整条链路其实一直印不出因子行。这里连同 S1 一起改到 sina，并把 payload
        # 留在实例上，供 generate_summary 回填个股句时复用。
        # 昨夜美股休市时因子也一并跳过：那一段的规矩是「只报原因、不报数」，
        # 商品与汇率虽然照常报价，混在休市说明下面会让读者以为美股也开了。
        macro_payload = None if holiday else (sina or {}).get("macro")
        self._macro_payload = macro_payload
        macro_line, macro_map = self._macro_lines(macro_payload)
        if macro_line:
            lines.append(macro_line)
        if macro_map:
            lines.append(macro_map)

        # 隔夜事件一句，排在因子与传导之后：前面几行说的是「哪些数动了」，
        # 这一行补的是「为什么动」。内容由模型从快讯候选里挑并写成一句，
        # 代码只做了字面校验；没有值得写的事就不印，不拿行情播报顶替。
        if event_note:
            lines.append(f"隔夜要闻：{event_note}")

        # F5 排在因子行后面：它讲的是同一条「外部利率环境」，换了个时间尺度。
        fed_line = self._fedwatch_line(None if holiday else fw)
        if fed_line:
            lines.append(fed_line)
        # S1 紧跟传导句：它解释的是「费半为什么跌」，三只权重比指数更直观。
        ai_line = self._ai_chain_line(None if holiday else (sina or {}).get("ai_chain"))
        if ai_line:
            lines.append(ai_line)

        asia_line = self._asia_line(asia, labels, date)
        # 2026-12-15 第三方评估：晚报要回看今日早报的隔夜外围兑现。
        # 只把已经取到并渲染过的事实留在实例上，由 orchestrator 落盘；
        # 不在这里写文件，避免测试调用本函数时污染 data/。
        self._overnight_snapshot = {
            "date": date,
            "close_date": close,
            "holiday": holiday or {},
            "indices": [
                {"name": r.get("name"), "pct": r.get("pct")}
                for r in indices
                if isinstance(r, dict) and r.get("name")
            ],
            "macro_line": macro_line,
            "macro_map": macro_map,
            "event_note": event_note,
        }
        if not lines and not asia_line:
            return ""
        note = labels["premarket_note"]
        if close:
            note = f"{labels['overnight_asof'].format(date=close)} · {note}"
        # 这句注解释的是上面那几行美股数据，所以只在有美股行的时候才挂。
        if indices_line or movers_line:
            lines.append(f"*{note}*")
        # 到了 09:30 这一刻，东京与首尔已交易一个半小时、台北半小时、香港刚开盘，
        # 所以这行给的是各市场今日的开盘价，是全天唯一当日的数据。
        if asia_line:
            lines.append(asia_line)
            # S2 必须在亚太行之后：它引用的是那一行刚报的开盘价。
            s2_line = self._s2_line(asia, (sina or {}).get("kr_semis"))
            if s2_line:
                lines.append(s2_line)
        return "\n\n".join(lines) + "\n\n---\n\n"

    # 因子 → A 股方向。写的是这条链条通常怎么传，不是今天的判断；
    # 今天的强弱由题材段按盘面自己说。涨跌两个方向分开写，避免「关注 X」这种
    # 不表态的句子。
    _MACRO_DIRECTION = {
        "sox": (
            "半导体、存储、设备偏强",
            "半导体、存储、设备承压",
        ),
        "gold": ("黄金股偏强", "黄金股承压"),
        "oil": (
            "油气开采、油服偏强，化工成本端有压力",
            "油气承压，化工成本端减压",
        ),
        "copper": ("铜矿与加工偏强", "铜矿与加工承压"),
        "dxy": ("美元走强，外资敏感与出口链承压", "美元走弱，外资敏感与出口链相对占优"),
        "usdcnh": (
            "人民币走贬，出口链相对占优，航空与造纸承压",
            "人民币走强，航空与造纸受益，出口链承压",
        ),
        # F1：长端利率是估值锚。券商按设计文档「只在成交额同步放大时才提」，
        # 早报手上没有当日成交额，所以两句都不带券商，免得读者以为在推荐。
        "us10y": (
            "长端利率上行，高估值成长承压，银行与红利相对占优",
            "长端利率下行，高估值成长与创新药相对占优",
        ),
    }
    # 小于这个量级在 A 股开盘前没有解释力，写出来只是噪声。
    _MACRO_MIN_PCT = 1.0
    # 汇率是另一档：DESIGN 的 F2 写「单日 > 0.3% 才算显著」。商品与指数仍用
    # 1.0%——金铜油一天动 0.3% 是常态噪声，写出来只是刷屏。两个阈值不是重复
    # 口径，是两类资产的日波动率本来就差一个量级。2026-12-11 复核时发现设计
    # 写 0.3%、代码统一用 1.0%，此处按设计分开。
    _MACRO_MIN_PCT_FX = 0.3
    _MACRO_FX_KEYS = ("dxy", "usdcnh")
    # 收益率不能拿百分比比大小：-0.77% 看着不起眼，其实是 3.8bp。
    # 10bp 是设计文档给 F1 的显著线，这里直接用它，不另立一套。
    _MACRO_MIN_BP = 10.0

    # S1 / S2 的映射与上面那张表同一个口径：写链条通常怎么传，不是当天判断。
    # S2 不重复亚太那一行的数字——它补的是「这些开盘价对 A 股哪条线有意义」。
    _S1_MAP = "算力、光模块、服务器按海外资本开支节奏定价"
    _S2_MAP = "存储、面板、半导体材料跟韩台开盘走"
    _S2_MARKETS = ("韩国KOSPI", "台湾加权")

    # 因子 → 可能承接的 A 股题材名（含子串匹配）。只用来在晚报三类桶里找票，
    # 不做题材判定：找不到就不印个股句，不拿别的题材的票顶替。
    _MACRO_THEME_WORDS = {
        "sox": ("半导体", "芯片", "存储", "设备", "封装", "光刻"),
        "us10y": ("算力", "创新药", "次新", "银行", "红利", "券商"),
        "gold": ("黄金", "贵金属"),
        "copper": ("铜", "有色"),
        "oil": ("石油", "油气", "油服", "石化", "化工"),
        "dxy": ("出口", "家电", "纺服"),
        "usdcnh": ("出口", "航空", "造纸"),
    }

    @classmethod
    def _macro_lines(cls, macro: Optional[dict]) -> tuple:
        """外部因子一行 + 显著项的传导一句。

        只报取到的项；缺项在行尾写「未取到 X」，不补 0、不拿别的因子顶替。
        """
        if not macro:
            return "", ""
        items = [x for x in (macro.get("items") or []) if x.get("pct") is not None]
        if not items:
            return "", ""
        parts = []
        for x in items:
            # 收益率带小数三位 + bp 两个量纲一起给：读者要知道「4.891%」这个水平，
            # 也要知道「-3.8bp」这个变动，单给百分比读不出变化量级。
            if x.get("bp") is not None and x.get("value") is not None:
                parts.append(
                    f"{x.get('name')} {float(x['value']):.3f}% "
                    f"{_signed(float(x['bp']), 1, 'bp')}"
                )
            else:
                parts.append(f"{x.get('name')} {_signed(float(x['pct']), 2, '%')}")
        head = f"外部因子：{' · '.join(parts)}"
        stamp = _us_close_stamp(str(macro.get("as_of") or ""))
        if stamp:
            head += f"（{stamp}）"
        missing = [n for n in (macro.get("missing_names") or []) if n]
        if missing:
            head += f"；未取到 {'、'.join(missing)}"

        maps = []
        for x in cls._macro_moved(macro)[:3]:
            pair = cls._MACRO_DIRECTION.get(str(x.get("key") or ""))
            if not pair:
                continue
            # 收益率的方向看 bp，不能看 pct：-0.77% 是下行，符号一致但量纲不同。
            rising = float(x["bp"]) > 0 if x.get("bp") is not None else float(x["pct"]) > 0
            maps.append(pair[0] if rising else pair[1])
        return head, (f"传导：{'；'.join(maps)}" if maps else "")

    #: investing 的月份缩写。日期只用来印中文，不参与交易日判断。
    _MONTHS = {
        "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
        "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
    }

    @classmethod
    def _cn_day(cls, text: str) -> str:
        """``"Jan 27, 2027 01:00PM ET"`` → ``"2027年1月27日"``。解析不了返回空串。"""
        m = re.search(r"([A-Z][a-z]{2})\s+(\d{1,2}),\s*(\d{4})", str(text or ""))
        if not m or m.group(1) not in cls._MONTHS:
            return ""
        return f"{int(m.group(3))}年{cls._MONTHS[m.group(1)]}月{int(m.group(2))}日"

    @classmethod
    def _cn_stamp(cls, text: str) -> str:
        """``"Dec 10, 2026 11:35PM EST"`` → ``"美东 12月10日 23:35"``。

        标「美东」是因为这个更新时间跟早报的北京时间不是一回事，读者要能对上。
        """
        m = re.search(
            r"([A-Z][a-z]{2})\s+(\d{1,2}),\s*(\d{4})\s+(\d{1,2}):(\d{2})\s*([AP])M",
            str(text or ""),
        )
        if not m or m.group(1) not in cls._MONTHS:
            return ""
        hour = int(m.group(4)) % 12 + (12 if m.group(6) == "P" else 0)
        return f"美东 {cls._MONTHS[m.group(1)]}月{int(m.group(2))}日 {hour:02d}:{m.group(5)}"

    @classmethod
    def _fedwatch_line(cls, fw: Optional[dict]) -> str:
        """F5：下一次会议利率区间的市场定价。

        「市场定价」四个字是口径的一部分——这是抄市场的定价，不是我们的预测。
        只报概率最高的两个区间，不解释「是维持还是降息」：那是从区间位置推出来的
        判断，页面没写，我们也不替它说。取不到整句不印，降级只留 10Y 与 DXY。
        """
        items = [x for x in (fw or {}).get("items") or [] if x.get("pct") is not None]
        if not items:
            return ""
        day = cls._cn_day((fw or {}).get("meeting") or "")
        if not day:
            return ""
        top = sorted(items, key=lambda x: -float(x["pct"]))[:2]
        first = top[0]
        parts = [
            "利率落在 {}% 的概率 {:.1f}%".format(
                str(first["range"]).replace(" - ", "%-"), float(first["pct"])
            )
        ]
        for x in top[1:]:
            parts.append(
                "落在 {}% 的 {:.1f}%".format(
                    str(x["range"]).replace(" - ", "%-"), float(x["pct"])
                )
            )
        line = f"市场定价显示：{day}会议，" + "，".join(parts)
        stamp = cls._cn_stamp((fw or {}).get("updated") or "")
        if stamp:
            line += f"（{stamp}）"
        return line

    @classmethod
    def _ai_chain_line(cls, chain: Optional[dict]) -> str:
        """S1：美股 AI 资本开支链的一句。

        只写股价与映射。财报季的 capex 指引要读财报原文，早报不抓财报，
        所以不写「资本开支超预期」——那是没有证据的判断。
        """
        if not chain:
            return ""
        items = [x for x in (chain.get("items") or []) if x.get("pct") is not None]
        if not items:
            return ""
        parts = [f"{x['name']} {_signed(float(x['pct']), 2, '%')}" for x in items]
        head = f"AI 链：{' · '.join(parts)}"
        stamp = _us_close_stamp(str(chain.get("as_of") or ""))
        if stamp:
            head += f"（{stamp}）"
        missing = [n for n in (chain.get("missing_names") or []) if n]
        if missing:
            head += f"；未取到 {'、'.join(missing)}"
        return f"{head}；{cls._S1_MAP}"

    @classmethod
    def _s2_line(cls, asia: Optional[dict], kr: Optional[dict] = None) -> str:
        """S2：韩台半导体链。

        有三星与海力士时给「因子 + 映射」；没有就只给映射——亚太那一行已经有
        韩国KOSPI 与台湾加权的开盘价，不重复报数。

        这两只标「首尔盘中」：早报 09:02 起跑时首尔才 10:02，日线最后一根还在走，
        与亚太那一行的开盘价不是同一口径，混在一起读者会以为收盘跌了这么多。
        """
        if not asia:
            return ""
        names = {str(row.get("name")) for row in (asia.get("rows") or [])}
        if not names.intersection(cls._S2_MARKETS):
            return ""
        bits = [
            f"{x['name']} {_signed(float(x['pct']), 2, '%')}"
            for x in ((kr or {}).get("items") or [])[:2]
            if x.get("pct") is not None
        ]
        if bits:
            return f"韩台半导体：{' · '.join(bits)}（首尔盘中）；{cls._S2_MAP}"
        missing = [n for n in ((kr or {}).get("missing_names") or []) if n]
        if missing:
            return f"映射：{cls._S2_MAP}（未取到 {'、'.join(missing)}）"
        return f"映射：{cls._S2_MAP}"

    @classmethod
    def _macro_moved(cls, macro: Optional[dict]) -> list:
        """显著因子，按折算幅度降序。

        两套量纲要折算到同一个尺度才能排序：百分比因子直接用 |pct|，收益率用
        |bp| / 10（10bp 与 1% 同档）。不折算的话 10Y 永远排在最后——它一天走
        10bp 已经是大行情，pct 却只有 0.2%。
        """
        if not macro:
            return []
        scored = []
        for x in macro.get("items") or []:
            if x.get("pct") is None:
                continue
            if x.get("bp") is not None:
                if abs(float(x["bp"])) < cls._MACRO_MIN_BP:
                    continue
                weight = abs(float(x["bp"])) / cls._MACRO_MIN_BP
            else:
                threshold = (
                    cls._MACRO_MIN_PCT_FX
                    if x.get("key") in cls._MACRO_FX_KEYS
                    else cls._MACRO_MIN_PCT
                )
                if abs(float(x["pct"])) < threshold:
                    continue
                # 分母跟着阈值走，否则 0.3% 的汇率会永远排在商品后面。
                weight = abs(float(x["pct"])) / threshold
            scored.append((weight, x))
        scored.sort(key=lambda pair: -pair[0])
        return [x for _w, x in scored]

    @classmethod
    def _macro_stock_line(cls, macro: Optional[dict], rows: Optional[list]) -> str:
        """第三句：映射到的题材里，昨日谁在被做、什么形态。

        数据来自晚报三类桶（题材 + 成员）与 ``zt_pool`` 的连板数，都是收盘数据，
        所以句末标「昨日」——早报 09:02 起跑，这一刻拿不到今天的封板。

        只认涨停/连板：没有封板就没有形态可写，硬写「谁在被做」就是编。
        某个映射题材在晚报里没出现、或出现了但昨日无票封板，都不印那一条；
        一条都凑不齐就整句不印，不拿别的题材的票顶替。
        """
        if not macro or not rows:
            return ""
        picked: list = []
        used: set = set()
        for factor in cls._macro_moved(macro)[:3]:
            words = cls._MACRO_THEME_WORDS.get(str(factor.get("key") or ""))
            if not words:
                continue
            for row in rows:
                theme = str(row.get("theme") or "").strip()
                if not theme or theme in used:
                    continue
                if not any(word in theme for word in words):
                    continue
                names = list(row.get("stocks") or [])
                marks = list(row.get("limit_up") or [])
                pairs = [
                    (name, int(mark))
                    for name, mark in zip(names, marks)
                    if name and mark
                ]
                if not pairs:
                    continue
                pairs.sort(key=lambda pair: -pair[1])
                bits = "、".join(
                    f"{name} {mark}连板" if mark > 1 else f"{name} 首板"
                    for name, mark in pairs[:2]
                )
                picked.append(f"{theme}（{bits}）")
                used.add(theme)
                break
            if len(picked) >= 2:
                break
        if not picked:
            return ""
        return f"个股：{'；'.join(picked)}（昨日收盘）"

    @staticmethod
    def _asia_line(asia: Optional[dict], labels: dict, date: str) -> str:
        """亚太那一行：开市的给开盘价，休市的给原因。

        休市的市场过去是直接从这一行里消失的——2026-11-23 日本勤劳感谢日，
        日经那一格没有出现，读者分不清是休市还是取数断了。现在它留在原位，
        写成「日经225 因勤劳感谢日休市」；查不到原因就写「今日休市」，不编。

        整行标题跟着内容走：一个开盘价都没有时，标题不能再叫「今日开盘」。
        """
        if not asia:
            return ""
        rows = asia.get("rows") or []
        closed = asia.get("closed") or []
        # 一个开盘价都没有时，这一行不能印。
        #
        # 2026-12-09 早上就是这么错的：推送在开盘前发出，东京、首尔、台北、
        # 香港的报价日期都还停在上一交易日，``closed`` 因此把五个市场全列了进去，
        # 标题落到「亚太今日休市」——而那天五个市场全部正常开市。
        #
        # 「报价日期早于今天」只能说明该市场此刻还没有今日成交，
        # 不能说明它今天不开市；而 ``rows`` 空就说明整条街都还没开。
        # 两者都不是休市，所以整行不印，日志留现场。
        if not rows:
            logger.warning(
                "Asia line: no open prints for %s (closed=%s); row skipped",
                date,
                ",".join(str(item.get("name")) for item in closed) or "none",
            )
            return ""
        bits = [
            f"{_escape_markdown(row['name'])} {row['last']:,.2f} {row['pct']:+.2f}%"
            for row in rows
        ]
        for item in closed:
            name = str(item.get("name") or "").strip()
            if name:
                bits.append(
                    _escape_markdown(market_calendar.closed_line(name, date))
                )
        if not bits:
            return ""
        head = labels["asia_open"] if rows else labels["asia_closed"]
        text = _chunked_line(head, bits)
        _cache_card_fragment(date, "asia", text)
        return text

    @staticmethod
    def _trading_day(date: str) -> Optional[bool]:
        """今天 A 股开不开市。``None`` 是判不出来，不是休市。

        判据与开盘块同一条：东财涨停池当天落了快照就是开市；没落才问一次
        池子的报价日期。问不到就是 ``None``——调用方按「不印」处理，因为把
        昨日晚报的判断印在今天的标题下，比少印一块更糟。
        """
        try:
            return session.opened(date)
        except Exception as exc:  # noqa: BLE001 - 判不出来不等于休市
            logger.warning("Session probe failed for %s: %s", date, exc)
            return None

    @staticmethod
    def _closed_banner(labels: dict, date: str, trading: Optional[bool]) -> str:
        """今天 A 股休市时的一行提示，开市或判不出来时为空。

        这块解释的是「下面为什么少了两块」。没有它，读者看到的是早报突然
        不印开盘异动和题材，分不清是休市还是任务失败。
        """
        if trading is not False:
            return ""
        # 周末本来就不开市，读者不会以为是任务失败——2026-11-28 那份周六早报
        # 印的是「周末版」，不该多一行「今日休市」。提示只给工作日休市：那才是
        # 「今天该开盘却没开」的那种意外。
        if _is_weekend(date):
            return ""
        why = market_calendar.reason(date, "CN")
        key = "cn_closed" if why else "cn_closed_noreason"
        text = labels[key].format(reason=why) if why else labels[key]
        return f"{text}\n\n---\n\n"

    async def _opening_block(
        self, labels: dict, date: str, snapshot: Optional[Dict] = None
    ) -> str:
        """开盘五分钟：封板、炸板，与上一交易日同口径对比。

        早报 09:35 触发，晚到开盘已经有形状，早到形状还是新闻。块是可选的：
        任何一个源不通就整块不印，日志留一行诊断，第二天能查是哪个源断的。

        ``snapshot`` 是 orchestrator 在流程开头就抓好的那一份。不自己再抓一次：
        炸板池会随盘中推移继续变长，晚抓的炸板数偏高。
        """
        if snapshot is not None:
            block = opening.render_block(snapshot, labels)
            return f"{block}\n" if block else ""
        compact = str(date or "").replace("-", "")
        if len(compact) != 8:
            return ""
        try:
            # snapshot 缺席（任务创建失败）时才走这里，同样按 09:45 口径、09:50 取数。
            data = await opening.fetch_opening(compact, at=opening.READ_AT)
        except Exception as exc:  # noqa: BLE001 - 少一块不该让早报失败
            logger.warning("Opening block unavailable: %s", exc)
            return ""
        block = opening.render_block(data, labels)
        return f"{block}\n" if block else ""

    def _calendar_block(self, labels: dict, brief: Optional[dict] = None) -> str:
        """Today's scheduled events, printed under the overnight tape.

        A calendar belongs in the morning: by 19:10 the limit-up board has
        already answered what happened today, and what the reader needs then is
        tomorrow's list, not today's. The calendar page lists the whole day —
        new listings, ex-rights dates and unlocks, with the amount or the plan
        attached — and keeps today's group through the session, so the morning run
        sees the full set. The morning page's own list is not read at all: it
        carries unlocks only and no amounts.
        """
        brief = brief or {}
        if not brief:
            return ""
        events = (brief.get("events") or "").strip()
        calendar = brief.get("calendar") or []
        if not events and not calendar:
            return ""
        # Full-width brackets keep the macro line out of the Markdown escaper.
        if events:
            events = events.replace("(", "（").replace(")", "）")
        # 前缀辅助块，层级低于五个新闻板块：标题用三级，宏观另起一行。
        # 那天没有三星宏观时，标题也要留下：否则下面三类股票就是没头没尾的一串代码。
        lines: list[str] = [f"### {labels['calendar']}"]
        if events:
            lines.append(_calendar_text(events))
        grouped: dict[str, list] = {}
        for row in calendar:
            grouped.setdefault(str(row.get("tag") or ""), []).append(row)
        # 当天能不能动手，比谁压力更大更要紧：新股申购要决定打不打，除权除息
        # 改的是持仓的价格基准，限售解禁只是往后的供给。
        order = {"新股申购": 0, "除权除息": 1, "限售解禁": 2}
        for tag in sorted(grouped, key=lambda name: (order.get(name, 9), name)):
            cells = []
            for row in grouped[tag]:
                cell = f"{_calendar_text(row.get('name') or '')} {row.get('code') or ''}".strip()
                note = str(row.get("note") or "").strip()
                if note and not _ZERO_NOTE.match(note):
                    cell += f"（{_calendar_text(note)}）"
                cells.append(cell)
            lines.append(f"**{_escape_markdown(tag)}**：{'、'.join(cells)}")
        return "\n\n".join(lines) + "\n\n"

    def _morning_news_entries(
        self, items: List[ContentItem], labels: dict, brief: Optional[dict] = None
    ) -> list[str]:
        """The morning headlines the digest does not already carry, as list rows.

        The 09:25 snapshot is newer than most of the digest's own sources, but
        it overlaps both with our items and with itself: the site listed
        「沪深北交易所降低融资保证金比例下限至80%」 next to 「沪深北交易所调整融资
        保证金比例」 as two separate lines. A headline is kept only when no
        selected item and no earlier kept headline says the same thing, compared
        on two-character grams so a reworded version still matches.
        """
        news = (brief or {}).get("news") or []
        if not news:
            return []
        existing = []
        for item in items:
            existing.append(getattr(item, "title", ""))
            analysis = getattr(getattr(item, "processing", None), "analysis", None)
            if analysis and getattr(analysis, "summary", ""):
                existing.append(analysis.summary)
        kept: list[dict] = []
        for row in news:
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            if any(_same_topic(title, other) for other in existing):
                continue
            if any(_same_topic(title, other["title"]) for other in kept):
                continue
            kept.append({**row, "title": title})
        if not kept:
            return []
        rows = []
        for row in kept:
            # 要闻补充没有做受益/受损分析，源站的「利好/利空」标签不单独印，
            # 否则读者会把一条油价上涨当成对所有板块都利好（2026-12-18 审计）。
            stamp = _escape_markdown(row.get("time") or "")
            rows.append(f"- **{stamp}** {_escape_markdown(row['title'])}")
        return rows

    def generate_webhook_overview(
        self,
        items: List[ContentItem],
        date: str,
        total_fetched: int,
        language: str = "en",
    ) -> str:
        """Generate a compact overview for multi-message webhook delivery."""
        labels = LABELS.get(language, LABELS["en"])
        if not items:
            return self._generate_empty_summary(date, total_fetched, labels, language)

        # 推送正文的这一屏同样被 tests/test_summarizer.py 断言住：
        # 改这里的标题或统计行，要在同一个 PR 里同步改那里的断言。
        if language == "zh":
            # 推送正文的第一屏就是这个标题：品牌一行、刊期一行。
            header = (
                "# Kenny's Horizon\n\n"
                f"# 新闻早报 {date} {_weekday_cn(date, long=True)}\n\n"
                f"> 从 {total_fetched} 条内容中筛选出 {len(items)} 条重要资讯。\n\n"
                "下面会按内容逐条发送详情，你可以只看感兴趣的标题。\n\n"
            )
        else:
            header = (
                f"# {labels['header']} - {date}\n\n"
                f"> Selected {len(items)} important items from {total_fetched} fetched items.\n\n"
                "Details will be sent item by item so you can read only the topics you care about.\n\n"
            )

        sections = []
        view = self.build_view(items, language)
        for group in view.groups:
            profile_name = _escape_markdown(group.name)
            if language == "zh":
                profile_name = _pangu(profile_name)
            entries = [f"**{profile_name}**"]
            for view_item in group.items:
                title = _escape_markdown(view_item.title)
                if language == "zh":
                    title = _pangu(title)
                url = _safe_url(view_item.item.url)
                title_link = f"[{title}]({url})" if url else title
                entries.append(
                    f"{view_item.index}. {title_link} "
                    f"\u2b50\ufe0f {view_item.score}/10"
                )
            sections.append("\n".join(entries))

        return normalize_language(header + "\n\n".join(sections), language)

    def generate_webhook_item(
        self,
        item: ContentItem,
        language: str,
        index: int,
        total: int,
        *,
        title: Optional[str] = None,
        score: float | str | None = None,
    ) -> str:
        """Generate one item message for multi-message webhook delivery."""
        labels = LABELS.get(language, LABELS["en"])
        prefix = f"第 {index}/{total} 条\n\n" if language == "zh" else f"Item {index}/{total}\n\n"
        return normalize_language(
            prefix
            + self._format_item(
                item,
                labels,
                language,
                index,
                title_override=title,
                score_override=score,
            ).rstrip("-\n "),
            language,
        )

    def _format_item(
        self,
        item: ContentItem,
        labels: dict,
        language: str,
        index: int,
        *,
        heading_level: int = 2,
        anchor_id: Optional[str] = None,
        title_override: Optional[str] = None,
        score_override: float | str | None = None,
        section: str = "",
    ) -> str:
        """Format a single ContentItem into Markdown."""
        artifact = item.processing.artifacts.get(language) if item.processing else None
        analysis = item.processing.analysis if item.processing else None
        _title = title_override or (artifact.title if artifact else item.title)
        _title = _attach_company_name(_title)
        title = _escape_markdown(_title)
        raw_url = str(item.url)
        url = _safe_url(raw_url)
        score = (
            score_override
            if score_override is not None
            else analysis.score
            if analysis and analysis.score is not None
            else "?"
        )
        meta = item.metadata

        summary = analysis.summary if not artifact and analysis else ""
        primary_block = (
            next((block for block in artifact.blocks if block.primary), None)
            if artifact
            else None
        )

        summary = _escape_markdown(summary)
        primary_content = (
            _attach_company_name(_escape_markdown(primary_block.content))
            if primary_block
            else ""
        )

        if language == "zh":
            title = _pangu(title)
            summary = _pangu(summary)
            primary_content = _pangu(primary_content)

        # Source line with parts joined by " · ", link appended at end
        source_type = item.source_type.value
        source_parts = [_escape_markdown(source_type)]
        if meta.get("subreddit"):
            source_parts.append(_escape_markdown(f"r/{meta['subreddit']}"))
        if meta.get("feed_name"):
            source_parts.append(_escape_markdown(meta["feed_name"]))
        else:
            source_parts.append(_escape_markdown(item.author or "unknown"))
        # 有些 feed 不带日期字段，抓取侧按「现在」计入并打了 date_source 标记。
        # 这里必须说出来：那个时刻是抓取时间，不是发布时间，读者要能分清。
        date_source = meta.get("date_source")
        if date_source in ("fallback_now", "updated_burst"):
            source_parts.append("日期未知" if language == "zh" else "date unknown")
        elif date_source == "updated" and item.published_at:
            # ``updated`` 是条目最后修改时间，也可能是整个 feed 重新生成的时刻，
            # 都不是发布时间。照实写「更新于」，不拿它冒充发布。
            if language == "zh":
                source_parts.append(
                    f"更新于 {item.published_at.month}月{item.published_at.day}日 "
                    f"{item.published_at:%H:%M}"
                )
            else:
                day = item.published_at.strftime("%d").lstrip("0")
                source_parts.append(
                    item.published_at.strftime(f"updated %b {day}, %H:%M")
                )
        elif item.published_at:
            if language == "zh":
                source_parts.append(
                    f"{item.published_at.month}月{item.published_at.day}日 "
                    f"{item.published_at:%H:%M}"
                )
            else:
                day = item.published_at.strftime("%d").lstrip("0")
                source_parts.append(item.published_at.strftime(f"%b {day}, %H:%M"))
        source_line = " \u00b7 ".join(source_parts)  # ·

        discussion_url = meta.get("discussion_url")
        if discussion_url:
            safe_discussion_url = _safe_url(discussion_url)
            if safe_discussion_url and str(discussion_url) != raw_url:
                source_line += f' · [{labels["discussion"]}]({safe_discussion_url})'

        title_link = f"[{title}]({url})" if url else title

        lines = [
            f'<a id="{anchor_id or f"item-{index}"}"></a>',
            f"{'#' * heading_level} {title_link} \u2b50\ufe0f {score}/10",  # ⭐️
        ]
        if summary.strip():
            lines.extend(["", summary])
        if primary_content.strip():
            lines.extend(["", primary_content])
        lines.extend(["", source_line])

        if artifact:
            for block in artifact.blocks:
                if block.primary:
                    continue
                block_title = _escape_markdown(block.title)
                block_content = _escape_markdown(block.content)
                if language == "zh":
                    block_title = _pangu(block_title)
                    block_content = _pangu(block_content)
                lines.extend(["", f"「{block_title}」 {block_content}"])

        # A-share theme lookup: a plain rule match, so it is labelled as inferred
        # and never phrased as advice. Only the Chinese digest carries it.
        if language == "zh":
            themes = (item.metadata or {}).get("ashare_themes") or []
            theme_block = _render_theme_annotation(
                themes,
                getattr(self, "_brief_doc", None),
                seen=self.__dict__.setdefault("_theme_seen", {}),
                index=index,
                item=item,
                section=section,
                rendered=self.__dict__.setdefault("_rendered_pairs", []),
            )
            if theme_block:
                lines.extend(["", theme_block])

        sources = artifact.sources if artifact else []
        if sources:
            reference_items = []
            for source in sources:
                reference_title = html.escape(source.title, quote=True)
                reference_url = _safe_url(source.url)
                if reference_url:
                    reference_items.append(f'<li><a href="{reference_url}">{reference_title}</a></li>\n')
                else:
                    reference_items.append(f"<li>{reference_title}</li>\n")
            items_html = "".join(reference_items)
            lines += [
                "",
                f'<details><summary>{labels["references"]}</summary>\n<ul>\n{items_html}\n</ul>\n</details>',
            ]

        if analysis and analysis.tags:
            # 标签是英文 hashtag，30 条每条末尾挂一行，对中文读者是噪音：他要看的是
            # 这条讲了什么，不是 #Federal Reserve policy。收进 <details>，跟参考链接
            # 一个处理，需要时点开，不要它占正文。
            tags_str = ", ".join(_format_tags(analysis.tags))
            lines += [
                "",
                f'<details><summary>{labels["tags"]}</summary>\n\n{tags_str}\n\n</details>',
            ]

        lines.append("")
        lines.append("---")

        return "\n".join(lines) + "\n\n"

    def _generate_empty_summary(
        self, date: str, total_fetched: int, labels: dict, language: str = "en"
    ) -> str:
        """Generate summary when no high-scoring items were found."""
        # 空摘要这一屏也有断言（tests/test_summarizer.py 的 empty 用例）：
        # 改这里的 header 或统计行，要在同一个 PR 里同步改断言。
        header = (
            f"# 新闻早报 {date} {_weekday_cn(date, long=True)}"
            if language == "zh"
            else f"# {labels['header']} - {date}"
        )
        return (
            f"{header}\n\n"
            f"> {labels['empty_analyzed'].format(total=total_fetched)}\n\n"
            + labels["empty_body"]
        )


def _cache_card_fragment(date: str, key: str, text: str) -> None:
    """给微信卡片摘要留一份结构化片段。

    卡片上只放得下一两行，所以要从 digest 里挑「亚太今日开盘」与
    「财经要闻」。这两块原来只拼进 markdown / HTML，没有字段可读，
    只能从页面正则抓——那是同一份数据取两次。这里在生成处顺手存
    一份，**不改动任何现有输出**：函数返回值不变，只多一个落盘动作。

    写不了不报错、不报 WARNING：它不是产物，丢了只是卡片少一句。
    """
    if not date or not text:
        return
    try:
        folder = Path("data") / "morning_card"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{date}.json"
        doc = {}
        if path.exists():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                doc = {}
        if not isinstance(doc, dict):
            doc = {}
        doc["date"] = date
        doc[key] = text
        path.write_text(
            json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    except Exception:  # noqa: BLE001 - 卡片摘要不能拖停早报
        pass


def _cache_news_titles(view: DailySummaryView, date: str) -> None:
    """把「财经要闻」前两条标题写进卡片片段。

    ``build_view`` 已经把每个板块的标题拆好了，在这里顺手存一份。
    只取前两条：Server酱摘要超长会被截，两条标题已经能看出今天在说什么。

    用板块名匹配而不是 profile_id：名字就是读者在页面上看到的那个，
    改名了卡片跟着变，不会出现“页面叫 A、卡片说 B”。
    """
    try:
        for group in view.groups:
            if "财经要闻" not in str(group.name or ""):
                continue
            titles = [str(x.title or "").strip() for x in group.items[:2]]
            titles = [t for t in titles if t]
            if titles:
                _cache_card_fragment(date, "news", "；".join(titles))
            return
    except Exception:  # noqa: BLE001 - 卡片摘要不能拖停早报
        pass


def _fold_concept(name: object) -> str:
    x = unescape_markdown_label(name).strip().lower()
    for suf in ("概念", "板块", "指数"):
        if x.endswith(suf) and len(x) > len(suf):
            x = x[: -len(suf)]
    return x


def _stock_metric_rows(theme: dict, members: list, board: dict, root: str = "data", today: str = "") -> list:
    """关联个股盘面指标（全部同花顺口径，取不到标「—」）。返回 [{name, code, note, bits, flow_bits}]。

    2026-12-29：bits 只留涨跌幅与 60 日位置，个股主力净额不进关联个股一句话总结的模型输入。
    2027-01-01 用户要求：个股主力净额也上早报，与板块行同口径发布前日/前5日主力净额——
    读前一交易日 data/stock_flow/<前日>.json（source=ths），取不到标「—」不补 0；
    单独放 flow_bits；同日用户放开，flow_bits 与 bits 一起进一句话总结的模型输入。
    """
    from datetime import datetime as _dt
    from ..processing import ths_stock_metrics as _sm

    if not members:
        return []
    if not today:
        today = _dt.now(_CN_TZ).strftime("%Y%m%d")
    parsed = [_sm.parse_member(m) for m in members]
    codes = [c for _, c, _ in parsed]
    kline = _sm.fetch_many(codes, today)
    quotes = _sm.ensure_opening_quotes(root, today, codes)
    yday = str((board or {}).get("date") or "").replace("-", "")
    flow_doc = _sm.load_stock_flow_doc(root, yday) if len(yday) == 8 else None

    def _p(v):
        return "—" if v is None else f"{v:+.2f}%"

    def _n(v):
        return "—" if v is None else f"{v:+.2f} 亿"

    rows = []
    for name, code, note in parsed:
        km = kline.get(code) or {}
        q = quotes.get(code) if isinstance(quotes, dict) else None
        if isinstance(q, dict):
            q = q.get("pct")
        q_pct = float(q) if isinstance(q, (int, float)) else None
        bits = [
            f"昨日 {_p(km.get('y_pct'))}",
            f"今日 09:45 {_p(q_pct)}",
        ]
        if km.get("gain60") is not None:
            sixty = f"60 日 {km['gain60']:+.2f}%"
        else:
            sixty = "60 日 —"
        if km.get("new_high60"):
            sixty += " · 创 60 日新高"
        elif km.get("high60_dist") is not None:
            sixty += f" · 距 60 日高点 {km['high60_dist']:+.2f}%"
        else:
            sixty += " · 距 60 日高点 —"
        bits.append(sixty)
        fm = _sm.stock_flow_metrics(flow_doc, code)
        flow_bits = []
        for label, key in (("前日主力净额", "main_force_net"), ("前5日主力净额", "main_force_net_5d")):
            val = fm.get(key)
            txt = _n(val)
            if val is not None:
                txt += "（同花顺）"
            flow_bits.append(f"{label} {txt}")
        rows.append({
            "name": name, "code": code, "note": note, "bits": bits, "flow_bits": flow_bits,
        })
    return rows

def _carry_suffix(theme: dict, name: str, code: str = "") -> str:
    """该股在题材里被判 carrier 档时返回展示后缀；其余返回空串。

    2026-12-28 起标签只认 ``theme["carry_tier"]``（gate_shadow 四档，carrier 档才标）；
    ``theme["carry"]``（member_profile.carry_mark 参考字段）不再驱动标签。
    """
    tiers = theme.get("carry_tier") if isinstance(theme.get("carry_tier"), dict) else {}
    for raw, tier in tiers.items():
        if str(tier or "").strip() != "carrier":
            continue
        key = _member_name(raw)
        hit = _TICKER_RE.match(key)
        member_code = hit.group(2) if hit else ""
        if not member_code:
            found = re.search(r"[（(](\d{6})[)）]", key)
            member_code = found.group(1) if found else ""
        if code and member_code:
            if member_code == code:
                return "（主营无对应，属资金承载）"
            continue
        pure = hit.group(1).strip() if hit else key.split("（")[0].split("(")[0].strip()
        if pure == name:
            return "（主营无对应，属资金承载）"
    return ""


def _stock_lines(theme: dict, members: list, board: dict, item: object = None, root: str = "data", today: str = "", rendered: list = None) -> list:
    """关联个股：每行一只（名称+代码），下一行指标+一句话总结（全部同花顺口径，取不到标「—」）。

    2026-12-29：rendered 传入 list 时记录实际渲染的 [题材名, 代码]（资金承载覆盖率分母）；
    同题材去重不重印的成员不经过这里，自然不计入。
    """
    rows = _stock_metric_rows(theme, members, board, root=root, today=today)
    if not rows:
        return []
    lead = str(board.get("lead") or "")
    summaries = theme.get("stock_summaries") if isinstance(theme.get("stock_summaries"), dict) else {}
    out = []
    for r in rows:
        name, code = r["name"], r["code"]
        label = f"{_escape_markdown(name)} {code}".strip()
        if lead and name == lead:
            label += "（正主）"
        if r["note"]:
            label += f"（{_escape_markdown(r['note'])}）"
        label += _carry_suffix(theme, name, code)
        out.append(f"  - {label}")
        if rendered is not None and code:
            rendered.append([str(theme.get("name") or "").strip(), code])
        bits = list(r["bits"]) + list(r.get("flow_bits") or [])
        summary = str(summaries.get(code) or "").strip()
        if summary:
            bits.append(_escape_markdown(summary))
        out.append("    - " + " · ".join(bits))
    return out


def _sector_line(theme: dict, item: object = None, root: str = "data", today: str = "") -> str:
    """题材行下的板块数据行（2026-12-23 用户方案第 2 条，全部同花顺口径）：

    昨日涨跌幅取 market_history.strength_all（同花顺收盘）；
    今日 09:45 涨跌幅取 opening/<今日>.json 的 concepts.all（同花顺概念资金流）；
    昨日是否进主线及连续几日取 market_history.lines（连板网主线矩阵）；
    前日主力净额与前5日主力净额优先取前日落盘 data/board_flow/<前日>.json（source=ths，
    2026-12-31 起自算），该文件存在时不再回退；缺失时才回退 market_history.board_flow /
    strength_all.main_force_net；第三方 board_flow 不冒充同花顺主力净额。取不到标「—」，不补 0。
    """
    import json as _json
    import os as _os
    from datetime import datetime as _dt

    name = str(theme.get("name") or "")
    if not name:
        return ""
    key = _fold_concept(name)
    board = theme.get("board") or {}
    yday = str(board.get("date") or "").replace("-", "")
    if not today:
        today = _dt.now(_CN_TZ).strftime("%Y%m%d")

    def _load(path: str):
        try:
            with open(path, encoding="utf-8") as fh:
                return _json.load(fh)
        except Exception:  # noqa: BLE001
            return None

    y_pct = y_net = d5_net = None
    y_net_src = ""
    main_txt = "未进主线"
    s945 = None
    if len(yday) == 8:
        mh = _load(_os.path.join(root, "market_history", f"{yday[:4]}-{yday[4:6]}-{yday[6:]}.json")) or {}
        for it in mh.get("strength_all") or []:
            if _fold_concept(it.get("name")) == key:
                if isinstance(it.get("pct"), (int, float)):
                    y_pct = float(it["pct"])
                if isinstance(it.get("main_force_net"), (int, float)):
                    y_net = float(it["main_force_net"])
                    y_net_src = "ths"
                break
        # 2026-12-31：优先读前日落盘 data/board_flow/<前日>.json（同花顺口径，自算），
        # 取前日主力净额（y_net）与前5日主力净额（d5_net）；该文件存在时不再回退旧口径。
        bf_source = ""
        bf_ths = _load(
            _os.path.join(root, "board_flow", f"{yday[:4]}-{yday[4:6]}-{yday[6:]}.json")
        )
        if isinstance(bf_ths, dict) and bf_ths.get("source") == "ths":
            y_net, y_net_src, d5_net = None, "", None
            bf_source = "ths"
            for bucket in ("concept", "industry"):
                rows = bf_ths.get(bucket) or {}
                if not isinstance(rows, dict):
                    continue
                hit_name = ""
                for rn in rows:
                    rk = _fold_concept(rn)
                    if rk and key and (rk == key or rk in key or key in rk):
                        hit_name = rn
                        break
                if not hit_name:
                    continue
                row = rows.get(hit_name) or {}
                if isinstance(row.get("y_net"), (int, float)):
                    y_net = float(row["y_net"])
                    y_net_src = "ths"
                if isinstance(row.get("d5_net"), (int, float)):
                    d5_net = float(row["d5_net"])
                break
        else:
            # 落盘缺失时的旧口径回退：market_history.board_flow 全量表（net / net_5d 直接取用，
            # 不相加）；命中时昨日也取该表 net，保证两组同口径。
            bf = mh.get("board_flow") or {}
            bf_source = str(bf.get("source") or "")
            for bucket in ("concept", "industry"):
                for row in bf.get(bucket) or []:
                    rn = _fold_concept(row.get("name"))
                    if not rn or not key:
                        continue
                    if rn == key or rn in key or key in rn:
                        if isinstance(row.get("net"), (int, float)):
                            y_net = float(row["net"])
                            y_net_src = bf_source or "third"
                        if isinstance(row.get("net_5d"), (int, float)):
                            d5_net = float(row["net_5d"])
                        break
                if d5_net is not None:
                    break
        for ln in mh.get("lines") or []:
            fl = _fold_concept(ln.get("line"))
            if fl and key and (fl == key or fl in key or key in fl):
                try:
                    streak = int(ln.get("streak") or 0)
                    today_n = int(ln.get("today") or 0)
                except (TypeError, ValueError):
                    streak, today_n = 0, 0
                if today_n > 0 or streak > 0:
                    main_txt = "主线" + (f"（连续 {streak} 天）" if streak >= 2 else "")
                break
    op = _load(_os.path.join(root, "opening", f"{today}.json")) or {}
    for it in ((op.get("concepts") or {}).get("all") or []):
        if _fold_concept(it.get("n")) == key:
            if isinstance(it.get("p"), (int, float)):
                s945 = float(it["p"])
            break

    def _p(v):
        return "—" if v is None else f"{v:+.2f}%"

    def _n(v):
        return "—" if v is None else f"{v:+.2f} 亿"

    def _src_label(src):
        if src == "ths":
            return "同花顺"
        if src == "eastmoney":
            return "东方财富"
        return "第三方口径"

    src_txt = ""
    if y_net is not None and y_net_src:
        src_txt = f"（{_src_label(y_net_src)}）"
    d5_txt = _n(d5_net)
    if d5_net is not None:
        d5_txt += f"（{_src_label(bf_source)}）"
    return (
        f"  - 板块：昨日 {_p(y_pct)} · 今日 09:45 {_p(s945)} · 昨日{main_txt}"
        f" · 前日主力净额 {_n(y_net)}{src_txt} · 前5日主力净额 {d5_txt}"
    )
