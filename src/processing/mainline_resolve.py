# -*- coding: utf-8 -*-
"""Resolve theme rows to the row names the board is using today.

``mainline_map.json`` keys on row names, and the board reorders its rows by
heat every session. A stored key therefore stops matching the day the board
renames a row, and nothing complains: ``lines_for`` falls back to the theme's
own name, which lives in a different namespace, and the theme silently earns
no weight and no overheat flag. On 2026-12-07 nine of the board's seventeen
rows were in the map and thirteen of the map's twenty-two rows pointed at
names the board had stopped using.

So the board decides the rows and the theme-to-row edge is computed per
session. ``bonus_for`` and ``overheated_lines`` are untouched: they still read
``{theme: [row]}``, only the row is today's rather than a stored one.

Three ways a theme reaches a row, in decreasing confidence:

``name``   the theme's normalised name equals a row's normalised name.
           ``数字经济(量子科技)`` normalises to ``数字经济``, which is a pool
           theme, so the edge is one the reader can check by eye.
``alias``  a hand-checked pair such as ``酿酒 -> 酿酒概念``. The board uses its
           own wording and no rule recovers it; only a person can.
``prior``  ``mainline_map.json`` already claims this theme under a row whose
           normalised name matches a row present today. This is the map
           earning its keep as prior knowledge instead of as authority.

Limit-up counts are deliberately not a tier here. The board reports counts per
row and the pool reports counts per theme, so they can be cross-checked, but a
count is not an identifier: several themes share the same count, and a
roll-up row like ``数字经济`` is a sum rather than any single theme. Counting
belongs in ``verify``, which flags disagreements for a person to look at.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .theme_key import unescape_markdown_label

# Rows that are buckets, not industries. A theme under one of these is not on a
# line, so it must not inherit the row's weight or its overheat flag.
PSEUDO_LINES = ("未归类", "事件驱动", "当日涨停")

# The board and the pool disagree on these suffixes for the same industry.
SUFFIXES = ("概念", "板块")

_BRACKET = re.compile(r"[（(][^）)]*[）)]")
_WS = re.compile(r"\s+")


def norm(name: Any) -> str:
    """The key two names are compared on.

    ``机器人概念 -> 机器人``; ``PCB概念 -> PCB``; ``数字经济(量子科技) -> 数字经济``.
    The bracket content is dropped rather than kept as a qualifier: the board
    writes ``数字经济(量子科技)`` for the row that plain ``数字经济`` themes
    belong to, and keeping the qualifier would make the two unmatchable.
    """
    if not name:
        return ""
    n = _BRACKET.sub("", unescape_markdown_label(name))
    n = _WS.sub("", n).strip()
    for suffix in SUFFIXES:
        if n.endswith(suffix) and len(n) > len(suffix):
            n = n[: -len(suffix)]
    return n.strip()


ALIAS_PATH = "data/mainline_alias.json"


def load_aliases(path: Optional[str] = None) -> Dict[str, List[str]]:
    """The hand-confirmed ``{row: [themes]}`` edges.

    A missing or unreadable file returns ``{}`` rather than raising: the
    resolution still works off ``name`` and ``prior``, it just loses the
    confirmed edges. The caller can log that, and a silent empty dict here is
    the same failure mode as a stored row name going dead - so do log it.
    """
    try:
        with open(path or ALIAS_PATH, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return {}
    out: Dict[str, List[str]] = {}
    for row, members in (doc.get("lines") or {}).items():
        if row and isinstance(members, list):
            out[str(row)] = [str(m).strip() for m in members if str(m).strip()]
    return out


def today_rows(snapshot: Dict[str, Any]) -> List[str]:
    """The row names the board is using in this snapshot, buckets excluded."""
    rows = [
        str(row)
        for row in (snapshot.get("lines") or {})
        if row and str(row) not in PSEUDO_LINES
    ]
    return rows


def resolve(
    snapshot: Dict[str, Any],
    prior: Optional[Dict[str, Any]] = None,
    themes: Optional[Iterable[str]] = None,
    aliases: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Map each theme the board can weigh to the row it belongs to today.

    ``themes`` is the pool's theme names; pass it to let the ``name`` tier find
    edges nobody wrote down. Omit it and only ``alias`` and ``prior`` apply.

    ``aliases`` is ``{row: [themes]}``, the same shape as the map, but it is the
    confirmed copy: it runs before ``prior`` so a person's edge is never
    displaced by one the map guessed. Use it for a roll-up the pool splits into
    pieces, such as 地产链, which the pool only carries as 产业地产,
    商业地产, 房地产, 房地产开发 and 房地产服务.

    Returns ``{theme: {"line": row, "via": "name"|"alias"|"prior"}}``. A theme
    with no edge is absent rather than mapped to ``None``: the caller decides
    whether an absent theme is a gap to log or simply a theme off the board.
    """
    rows = today_rows(snapshot)
    if not rows:
        return {}
    by_norm: Dict[str, str] = {}
    for row in rows:
        by_norm.setdefault(norm(row), row)

    out: Dict[str, Dict[str, Any]] = {}

    def put(theme: str, row: str, via: str) -> None:
        # First writer wins, and the tiers run strongest first, so a name edge
        # is never overwritten by a prior one.
        if theme and theme not in out:
            out[theme] = {"line": row, "via": via}

    # name: a pool theme whose normalised name is a row's normalised name.
    if themes is not None:
        for theme in themes:
            name = str(theme or "")
            row = by_norm.get(norm(name))
            if row:
                put(name, row, "name")

    # alias: pairs a person checked, because no rule recovers the board's
    # wording and the pool may not carry the roll-up at all. Runs before prior,
    # so a confirmed edge is never displaced by one the map guessed.
    for row, members in (aliases or {}).items():
        target = by_norm.get(norm(row))
        if not target or not isinstance(members, list):
            continue
        for theme in members:
            put(str(theme or "").strip(), target, "alias")

    # prior: the map's claim, but only where the board still uses that row.
    for row, members in ((prior or {}).get("lines") or {}).items():
        target = by_norm.get(norm(row))
        if not target or not isinstance(members, list):
            continue
        for theme in members:
            put(str(theme or "").strip(), target, "prior")

    return out


# --------------------------------------------------------------------------
# 建表方向的判定：一个矩阵行名能挂哪些题材。
#
# resolve() 走 theme -> row，为今天的每个题材找它在哪一行；本函数走
# row -> theme，离线维护时为矩阵新出现的行名决定挂什么。方向相反，判据必须
# 同源，否则表里写进去的边和运行时算出来的边对不上。2026-12-09 实测：
# maintain 自己判「地产链(房地产)」只挂 4 条，漏掉别名表里人工确认的
# 「产业地产」「商业地产」，而运行时靠 alias 层能挂 5 条。
#
# 分层，强到弱：
#   name     主名 norm 相等              conf 1.00
#   alias    data/mainline_alias.json     conf 1.00  人工确认，压过机器判据
#   inner    行名括号内 norm 相等          conf 0.95  地产链(房地产) -> 房地产
#   contains 行名是题材名的一部分          conf 0.90  核电 -> 核能核电
#   members  线的成员落在题材里的比例      conf = 比例  固态电池 -> 电池化学品
#
# contains 和 members 只在离线开：运行时拿不到题材成员；contains 反向用会把
# 「农业(水产品)」挂满「农业种植」「生态农业」这类同级题材。
#
# 本函数不做「这个题材已被别的行占了」的过滤。占用是全局状态，由调用方维护。
# --------------------------------------------------------------------------

MEMBERS_STRONG = 0.60
MEMBERS_WEAK = 0.30


def _codes(theme_obj: Any) -> set:
    """A pool theme's member codes, the part that identifies the line."""
    out = set()
    for member in (theme_obj or {}).get("members") or []:
        code = str(member.get("code") or "").strip()
        if len(code) == 6:
            out.add(code)
    return out


def inner_name(name: Any) -> str:
    """The text inside a row's brackets, empty when there are none.

    ``地产链(房地产) -> 房地产``. Kept separate from ``norm`` because the two
    answer different questions: ``norm`` asks what the row is called, this asks
    what the row is a slice of.
    """
    match = _BRACKET.search(unescape_markdown_label(name))
    return match.group(0)[1:-1].strip() if match else ""


def row_keys(row: Any) -> List[str]:
    """Every spelling of a row worth comparing, main name first."""
    keys = [norm(row)]
    inner = norm(inner_name(row))
    if inner:
        keys.append(inner)
    return [key for key in keys if key]


def line_fingerprint(row: Any, themes: Dict[str, Any]) -> Tuple[set, str]:
    """The line's own members, taken from a theme that shares its name.

    ``(codes, "pool:<theme>")`` when the pool carries the row's name or the
    text inside its brackets, ``(set(), "none")`` when it carries neither.
    Using the named theme alone - not the union of everything mounted - is what
    keeps the ratio meaningful: a line of 6 gold names scores 1.00 against
    贵金属, while diluting it with every theme already mounted would score 0.36
    and lose an edge a person can check.
    """
    for piece in (str(row or "").strip(), inner_name(row)):
        if piece and piece in themes:
            codes = _codes(themes.get(piece))
            if codes:
                return codes, "pool:" + piece
    return set(), "none"


def edges_for_row(
    row: Any,
    themes: Dict[str, Any],
    aliases: Optional[Dict[str, List[str]]] = None,
    prior: Optional[Dict[str, Any]] = None,
    members: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """What a row can mount, strongest evidence first.

    ``themes`` is ``pool.json``'s ``themes``: name -> ``{"members": [...]}``.
    ``members`` overrides the line's own fingerprint; omit it and the
    fingerprint is the union of the themes already mounted by the upper tiers
    plus whatever ``prior`` claims for this row.

    Returns ``[{"theme", "via", "conf", "tier"}]`` with ``tier`` 4..0:
    4 name / 3 alias / 2 inner or contains / 1 members >= 0.60 /
    0 members 0.30~0.60. A theme appears once, at its strongest tier.
    """
    keys = row_keys(row)
    if not keys:
        return []
    key = keys[0]
    out: List[Dict[str, Any]] = []
    seen: set = set()

    def put(theme: Any, via: str, conf: float, tier: int) -> None:
        name = str(theme or "").strip()
        if not name or name in seen or name not in themes:
            return
        seen.add(name)
        out.append({"theme": name, "via": via, "conf": conf, "tier": tier})

    # name: the row and the theme are the same name once normalised.
    for theme in themes:
        if norm(theme) == key:
            put(theme, "name", 1.0, 4)

    # alias: a person checked this edge; it outranks anything a rule infers.
    for row_name, mounted in (aliases or {}).items():
        if norm(row_name) != key:
            continue
        for theme in mounted:
            put(theme, "alias", 1.0, 3)

    # inner: the bracket holds a theme the row is a slice of.
    for extra in keys[1:]:
        for theme in themes:
            if norm(theme) == extra:
                put(theme, "inner", 0.95, 2)

    # contains: the row names part of a longer theme (核电 -> 核能核电).
    for piece in keys:
        for theme in themes:
            theme_name = norm(theme)
            if theme_name and theme_name != piece and piece in theme_name:
                put(theme, "contains", 0.90, 2)

    # members: how much of the line's membership sits in the theme. The
    # direction matters - a line with 40 names all inside a narrow theme is a
    # real mount, while a broad theme that merely contains the line is not.
    if members is None:
        members, _src = line_fingerprint(row, themes)
        if not members:
            # No same-named theme, so the line's membership is whatever the
            # themes already mounted here hold. Weaker, and it says so.
            acc: set = set()
            for hit in out:
                acc |= _codes(themes.get(hit["theme"]))
            for row_name, mounted in ((prior or {}).get("lines") or {}).items():
                if norm(row_name) != key:
                    continue
                for theme in mounted:
                    acc |= _codes(themes.get(theme))
            members = acc
    if members:
        for theme in themes:
            if theme in seen:
                continue
            theme_codes = _codes(themes.get(theme))
            if not theme_codes:
                continue
            ratio = len(theme_codes & set(members)) / float(len(set(members)))
            if ratio >= MEMBERS_STRONG:
                put(theme, "members", round(ratio, 3), 1)
            elif ratio >= MEMBERS_WEAK:
                put(theme, "members", round(ratio, 3), 0)

    out.sort(key=lambda hit: (-hit["tier"], -hit["conf"], hit["theme"]))
    return out


def lines_for(resolved: Dict[str, Dict[str, Any]]) -> Dict[str, List[str]]:
    """The ``{theme: [row]}`` shape ``theme_weight.lines_for`` expects."""
    out: Dict[str, List[str]] = {}
    for theme, hit in resolved.items():
        row = hit.get("line")
        if row:
            out.setdefault(theme, []).append(str(row))
    return out


def verify(
    resolved: Dict[str, Dict[str, Any]],
    snapshot: Dict[str, Any],
    theme_counts: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """Flag edges the day's limit-up counts do not support.

    A row's count is the sum over everything on it, so a theme's own count can
    only ever be a lower bound. This returns the rows where a theme's count
exceeds its row's count - impossible if the edge were right - and the rows
    where the counts agree exactly, which is weak evidence but worth counting.
    A disagreement is reported, never used to move the edge.
    """
    rows = today_rows(snapshot)
    dates = list(snapshot.get("dates") or [])
    if not rows or not dates or not theme_counts:
        return []
    today = dates[0]
    row_counts = {
        row: (snapshot.get("lines") or {}).get(row, {}).get(today)
        for row in rows
    }
    findings: List[Dict[str, Any]] = []
    for theme, hit in resolved.items():
        row = hit.get("line")
        have = theme_counts.get(theme)
        cap = row_counts.get(row)
        if have is None or cap is None:
            continue
        try:
            have_n, cap_n = int(have), int(cap)
        except (TypeError, ValueError):
            continue
        if have_n > cap_n:
            findings.append(
                {"theme": theme, "line": row, "theme_count": have_n,
                 "line_count": cap_n, "verdict": "exceeds_row"}
            )
        elif have_n == cap_n:
            findings.append(
                {"theme": theme, "line": row, "theme_count": have_n,
                 "line_count": cap_n, "verdict": "equal"}
            )
    return findings


def coverage(
    resolved: Dict[str, Dict[str, Any]],
    pool_size: int,
) -> Dict[str, Any]:
    """How many of the pool's themes can earn a weight today, and how."""
    by_via: Dict[str, int] = {}
    for hit in resolved.values():
        via = str(hit.get("via") or "")
        by_via[via] = by_via.get(via, 0) + 1
    total = len(resolved)
    return {
        "themes": total,
        "pool": pool_size,
        "ratio": (total / pool_size) if pool_size else 0.0,
        "by_via": by_via,
    }


SNAPSHOT_PATH = "data/mainline_snapshot.json"
PRIOR_PATH = "data/mainline_map.json"
POOL_PATH = "data/theme_pool/pool.json"


def build_map(resolved: Dict[str, Dict[str, Any]], prior: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Turn a resolution into ``mainline_map.json``'s own shape.

    Callers downstream read ``{"lines": {row: [themes]}}`` and should not have
    to learn a second layout just because the edges are computed now. The
    version string says where it came from so a reader can tell a resolved map
    from the stored one.
    """
    lines: Dict[str, List[str]] = {}
    for theme, hit in resolved.items():
        row = hit.get("line")
        if row:
            lines.setdefault(str(row), []).append(str(theme))
    return {
        "version": "resolved",
        "source": "mainline_snapshot.json",
        "lines": lines,
    }


def load_effective_map(
    snapshot_path: Optional[str] = None,
    prior_path: Optional[str] = None,
    pool_path: Optional[str] = None,
    alias_path: Optional[str] = ALIAS_PATH,
    record_path: Any = None,
) -> Optional[Dict[str, Any]]:
    """The mapping to use today, or ``None`` when it cannot be computed.

    Returns ``None`` rather than an empty map on failure. An empty map would
    look like "no theme is on any line" and silently stop every lift and every
    overheat flag; the caller is expected to fall back to the stored map and
    log that it did.

    ``record_path`` writes the rows that resolved to nothing: ``True`` uses the
    default log path, a string writes there, and ``None`` writes nothing - which
    is what the tests want, so a test run cannot rewrite the real log.
    """
    try:
        with open(snapshot_path or SNAPSHOT_PATH, encoding="utf-8") as handle:
            snapshot = json.load(handle)
        with open(pool_path or POOL_PATH, encoding="utf-8") as handle:
            pool = json.load(handle)
    except (OSError, ValueError):
        return None
    rows = today_rows(snapshot)
    if not rows:
        return None
    themes = [str(k) for k in (pool.get("themes") or {})]
    prior: Dict[str, Any] = {}
    try:
        with open(prior_path or PRIOR_PATH, encoding="utf-8") as handle:
            prior = json.load(handle)
    except (OSError, ValueError):
        prior = {}
    aliases = load_aliases(alias_path) if alias_path else {}
    resolved = resolve(snapshot, prior, themes, aliases)
    if not resolved:
        return None
    if record_path:
        record_unresolved(
            snapshot, resolved, themes,
            record_path if isinstance(record_path, str) else None,
        )
    return build_map(resolved, prior)


UNRESOLVED_PATH = "log/mainline_unresolved.json"


def _candidates(row: str, themes: Iterable[str], limit: int = 5) -> List[str]:
    """Pool themes whose normalised name shares text with this row.

    Hints only. A row like AI疫苗 contains 疫苗, but mounting it on the
    older 疫苗 theme would merge two different lines - the same mistake as
    folding every digital-economy branch into one. So these are shown to a
    person and never used to move an edge.
    """
    n = norm(row)
    if not n:
        return []
    hits: List[str] = []
    for theme in themes:
        name = str(theme or "")
        tn = norm(name)
        if not tn:
            continue
        if tn in n or n in tn:
            hits.append(name)
    # Longer matches are closer to the row name, so they sort first.
    hits.sort(key=lambda t: (-len(norm(t)), t))
    return hits[:limit]


def unresolved_rows(
    snapshot: Dict[str, Any],
    resolved: Dict[str, Dict[str, Any]],
    themes: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """Rows the board is showing today that no theme reached.

    These are the rows that earn nothing: no lift, no overheat flag, and no
    state line in the digest. Reporting them turns a silent hole into
    something a person can confirm once and pin with an alias.
    """
    used = {hit.get("line") for hit in resolved.values()}
    pool = list(themes or [])
    out: List[Dict[str, Any]] = []
    for row in today_rows(snapshot):
        if row in used:
            continue
        out.append({"line": row, "candidates": _candidates(row, pool)})
    return out


def record_unresolved(
    snapshot: Dict[str, Any],
    resolved: Dict[str, Dict[str, Any]],
    themes: Optional[Iterable[str]] = None,
    path: Optional[str] = None,
) -> Optional[str]:
    """Write the unresolved rows for today, overwriting that date only.

    Keyed by the snapshot's own first date rather than the wall clock: the
    snapshot is what the resolution used, so a stale snapshot should not be
    filed under today. Returns the path written, or None when there is
    nothing to record.
    """
    dates = list(snapshot.get("dates") or [])
    if not dates:
        return None
    rows = unresolved_rows(snapshot, resolved, themes)
    if not rows:
        return None
    target = Path(path or UNRESOLVED_PATH)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({"date": dates[0], "rows": rows}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except OSError:
        return None
    return str(target)