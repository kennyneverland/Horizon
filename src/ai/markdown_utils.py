"""Utilities for normalizing app-generated Markdown."""

import html
import re
from typing import Dict
from urllib.parse import urlsplit


_DETAILS_RE = re.compile(
    r"<details>\s*<summary>(.*?)</summary>\s*(.*?)\s*</details>",
    re.IGNORECASE | re.DOTALL,
)
_ANCHOR_LINK_RE = re.compile(
    r"^\s*<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>\s*$",
    re.IGNORECASE | re.DOTALL,
)
_LI_RE = re.compile(r"<li>\s*(.*?)\s*</li>", re.IGNORECASE | re.DOTALL)
_ANCHOR_ID_RE = re.compile(
    r"<a\s+[^>]*id=[\"'][^\"']+[\"'][^>]*>\s*</a>", re.IGNORECASE
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
# 括号不在转义集里：Markdown 只有 ``[文字](链接)`` 这种组合才有语法意义，
# 孤立的圆括号本来就按字面渲染。转义它纯属多余，而代价很具体——2026-12-09
# 的早报把「沪电股份(002463)」印成了「沪电股份\(002463\)」，反斜杠漏进正文。
# ``[`` ``]`` 仍在集内，链接语法照样挡得住。
_MARKDOWN_SPECIAL_RE = re.compile(r"([\\`*_{}\[\]<>#+!|])")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_UNSAFE_MARKDOWN_URL_CHAR_RE = re.compile(r"[\s<>\[\]\\]")
_SOFT_BREAK_RE = re.compile(r"(?<!\n)\n(?!\n)")
_TOC_ENTRY_RE = re.compile(
    r"^(?P<index>\d+)\.\s+\[(?P<title>(?:[^\]\\]|\\.)+)\]\(#[^)]*\)\s*"
    r"\u2b50\ufe0f\s*(?P<score>[\d.]+|\?)/10[ \t]*$",
    re.MULTILINE,
)
_ITEM_HEADING_RE = re.compile(
    r"^###\s+\[(?P<title>(?:[^\]\\]|\\.)+)\]\((?P<url>https?://[^)\s]+)\)",
    re.MULTILINE,
)
_TOC_SECTION_RE = re.compile(r"^\*\*(?P<name>[^*\n]+)\*\*[ \t]*$", re.MULTILINE)
# 网页端给板块名挂样式的行内 HTML。微信/Server酱 的 Markdown 渲染器不认行内
# HTML，会把整段标签当正文印出来——2026-11-24 的推送就是这样把
# 「<span class="toc-group">财经要闻</span>（标题汇总如下…」原样发给了读者。
_TOC_GROUP_SPAN_RE = re.compile(
    r'<span\s+class="toc-group">(.*?)</span>', re.IGNORECASE | re.DOTALL
)
_SOURCE_LINE_RE = re.compile(
    r"(?:\d{1,2}月\d{1,2}日\s*\d{1,2}:\d{2})"
    r"|(?:[A-Z][a-z]{2}\s+\d{1,2},\s+\d{1,2}:\d{2})"
)
_RANK_BADGES = {1: "\U0001F947", 2: "\U0001F948", 3: "\U0001F949"}
_BODY_SKIP_PREFIXES = ("#", ">", "- ", "* ", "|", "<", "---")
_BODY_SKIP_EXACT = ("**参考链接**", "**References**", "**标签**", "**Tags**")
# 标签块按约定不印进正文。之前只是不给它加 blockquote 前缀，于是标签照旧
# 留在页面上——2026-12-09 的评估把它记成「标签块仍在正文，未按约定隐藏」。
# 隐藏等于不输出：Markdown 推送没有 CSS 可用，留着样式钩子也盖不住。
_TAG_HEADINGS = ("**标签**", "**Tags**")
# 未闭合的 details 块剥掉标签后只剩「标签」两个字，正文里不该留这一行。
_TAG_WORDS = ("标签", "Tags")
_SAFE_URL_SCHEMES = {"http", "https", "mailto"}
# 漏网的 HTML 与 LaTeX 转义。2026-12-10 的评估仍报了两处：正文里出现
# 「<details><summary>标签</summary>」这样的字面标签，以及「\(688820\)」这种
# 反斜杠。前者是 details 块没被 _convert_details_to_markdown 认出来（summary
# 里不是「标签」两个字，或者块被拆行），后者是模型按 LaTeX 习惯写的括号。
# 两种都不该让读者看到，所以在 _drop_tag_blocks 之后统一兜一层。
_RESIDUAL_TAG_RE = re.compile(
    r"</?(?:details|summary|span|div|ul|ol|li|p|br|b|i|strong|em)\b[^>]*>",
    re.IGNORECASE,
)
# 只还原圆括号。方括号的转义是安全边界：label 里的 \[me\] 一旦还原成
# [me](url) 就是一个可点的链接，而 _escape_markdown_text 正是靠它挡住
# 新闻标题里塞进来的链接。
_LATEX_PAREN_RE = re.compile(r"\\([()])")
# 只解引号类、&amp; 与不换行空格：正文里 &lt; 这种实体几乎不出现，全量
# unescape 反而会把本该当文字显示的尖括号放回来，变成新标签。
_ENTITY_RE = re.compile(
    r"&#(?:[xX][0-9a-fA-F]+|\d+);|&(?:quot|nbsp|amp);", re.IGNORECASE
)


def _flatten_residual_markup(value: str) -> str:
    """Drop leftover tags and LaTeX escapes, keeping the words.

    The earlier passes handle the shapes the generator is supposed to emit:
    a well-formed details block, an anchor inside a list item. What reaches
    here is what they did not recognise — a details block split across lines,
    a tag with an attribute nobody expected — plus the parentheses the model
    escapes by LaTeX habit. Removing the tags instead of the text keeps the
    sentence readable; leaving them in is what printed the markup to readers
    on 2026-12-10.
    """
    value = _RESIDUAL_TAG_RE.sub("", value)
    value = "\n".join(
        line for line in value.split("\n") if line.strip() not in _TAG_WORDS
    )
    value = _ENTITY_RE.sub(lambda match: html.unescape(match.group(0)), value)
    return _LATEX_PAREN_RE.sub(r"\1", value)


def _strip_html_tags(value: str) -> str:
    """Remove simple HTML tags and decode HTML entities."""
    return html.unescape(_HTML_TAG_RE.sub("", value)).strip()


def _escape_markdown_text(value: str) -> str:
    """Escape user-controlled text before embedding it in generated Markdown."""
    clean_value = re.sub(r"\s+", " ", value).strip()
    return _MARKDOWN_SPECIAL_RE.sub(r"\\\1", clean_value)


def _is_safe_markdown_link_url(value: str) -> bool:
    """Return True when a URL can be emitted as an active Markdown link."""
    if _CONTROL_CHAR_RE.search(value):
        return False
    if _UNSAFE_MARKDOWN_URL_CHAR_RE.search(value):
        return False
    if value.count("(") != value.count(")"):
        return False

    try:
        parsed = urlsplit(value)
    except ValueError:
        return False

    scheme = parsed.scheme.lower()
    if scheme not in _SAFE_URL_SCHEMES:
        return False

    if scheme in {"http", "https"}:
        return bool(parsed.netloc)

    return bool(parsed.path)


def _convert_details_to_markdown(value: str) -> str:
    """Convert HTML details blocks into plain Markdown sections."""

    def _replace(match: re.Match) -> str:
        title = _escape_markdown_text(_strip_html_tags(match.group(1)) or "References")
        body = match.group(2)
        items: list[str] = []

        for item in _LI_RE.findall(body):
            link_match = _ANCHOR_LINK_RE.match(item)
            if link_match:
                href, label = link_match.groups()
                clean_label = _strip_html_tags(label)
                escaped_label = _escape_markdown_text(clean_label)
                clean_href = html.unescape(href).strip()
                if escaped_label and clean_href and _is_safe_markdown_link_url(clean_href):
                    items.append(f"- [{escaped_label}]({clean_href})")
                elif escaped_label:
                    items.append(f"- {escaped_label}")
                continue

            clean_item = _escape_markdown_text(_strip_html_tags(item))
            if clean_item:
                items.append(f"- {clean_item}")

        if not items:
            fallback = _escape_markdown_text(_strip_html_tags(body))
            return f"**{title}**\n\n{fallback}" if fallback else f"**{title}**"

        return f"**{title}**\n\n" + "\n".join(items)

    return _DETAILS_RE.sub(_replace, value)


def _rank_badge(index: int) -> str:
    """Return the rank marker placed at the start of a digest line."""
    badge = _RANK_BADGES.get(index)
    if badge:
        return badge
    if 4 <= index <= 20:
        return chr(0x2460 + index - 1)
    return f"**{index}**"


def _rank_padding(index: int) -> str:
    """Return the separator that follows a rank marker.

    Medal emojis render one emoji cell wide, while circled digits render
    narrower in the WeChat Markdown renderer, so entry text drifts left from
    the fourth item on. Circled ranks therefore get one extra space to keep
    every title starting at the same offset.
    """
    return "  " if 4 <= index <= 20 else " "


def _collect_item_urls(value: str) -> Dict[str, str]:
    """Map item titles to their article URLs using the detail headings."""
    return {
        match.group("title"): match.group("url")
        for match in _ITEM_HEADING_RE.finditer(value)
    }


def _render_ranked_entry(match: re.Match, url_by_title: Dict[str, str]) -> str:
    """Render one digest entry as a hot-list line with a rank badge.

    The title is unescaped here because the table of contents is the one path
    that never went through ``_strip_html_tags``: an entity like ``&#x27;``
    survived all the way to the page, so 2026-12-09 printed
    ``Heidi O&#x27;Neill`` in a headline. The raw form is still tried first
    when resolving the article URL, because ``_collect_item_urls`` keys on the
    un-decoded heading text.
    """
    index = int(match.group("index"))
    raw_title = match.group("title")
    title = html.unescape(raw_title)
    url = url_by_title.get(raw_title) or url_by_title.get(title)
    label = f"[**{title}**]({url})" if url else f"**{title}**"
    return (
        f"{_rank_badge(index)}{_rank_padding(index)}{label} "
        f"\u2b50\ufe0f {match.group('score')}/10"
    )


def _promote_toc_sections(value: str) -> str:
    """Turn table-of-contents group labels into headings so they stand out."""
    marker = "\n## "
    start = value.find(marker)
    if start == -1:
        return value

    head, tail = value[:start], value[start:]
    head = _TOC_SECTION_RE.sub(lambda m: f"### {m.group('name')}", head)
    return head + tail


def _promote_body_paragraphs(value: str) -> str:
    """Render digest body paragraphs as blockquotes so they stay legible.

    Chat renderers paint plain paragraphs in a dim grey that is hard to read on
    a dark background, while blockquote text uses the brighter body colour.
    Only the item detail area (everything after the first ``## `` heading) is
    rewritten, so the ranked table of contents keeps its plain layout, and
    source lines, tags and reference lists stay visually secondary.
    """
    marker = "\n## "
    start = value.find(marker)
    if start == -1:
        return value

    head, tail = value[:start], value[start:]
    out: list[str] = []
    for line in tail.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith(_BODY_SKIP_PREFIXES):
            out.append(line)
            continue
        if any(stripped.startswith(prefix) for prefix in _BODY_SKIP_EXACT):
            out.append(line)
            continue
        if " \u00b7 " in stripped and _SOURCE_LINE_RE.search(stripped):
            out.append(line)
            continue
        out.append(f"> {stripped}")

    return head + "\n".join(out)


def _drop_tag_blocks(value: str) -> str:
    """Remove the tag list that follows each item.

    The tag block is a styling hook for the web page, not reading material for
    the chat card, and the standing rule is that it stays hidden. Dropping the
    heading alone would leave the tags themselves behind, so the whole block
    goes: the heading line plus the non-blank lines under it, stopping at the
    first blank line. A blank line immediately after the heading means the tag
    list was already separated, and nothing else is swallowed.

    This must run before ``_SOFT_BREAK_RE`` expands lone newlines: that step
    turns ``**标签**\\n内容`` into two paragraphs, the blank line then ends the
    block early, and the tags survive — which is exactly what happened on
    2026-12-09 when this ran last.
    """
    out: list[str] = []
    skipping = False
    for line in value.split("\n"):
        stripped = line.strip()
        if stripped in _TAG_HEADINGS:
            skipping = True
            continue
        if skipping:
            if not stripped:
                skipping = False
            continue
        out.append(line)
    return "\n".join(out)


def clean_app_summary_markdown(value: str) -> str:
    """Flatten app-generated HTML snippets embedded in summary Markdown.

    Unknown raw HTML is intentionally left in place so callers can choose their
    own safety boundary. Email, for example, escapes after this cleanup step.

    Chat and webhook Markdown renderers treat a single newline as a soft break
    and merge adjacent lines into one paragraph, which turns the digest list
    into an unreadable block. Lone newlines are promoted to blank-line breaks so
    every entry renders on its own line, table-of-contents entries are rewritten
    as rank-badged single lines with the article link restored and the title
    bolded, group labels become headings, and body paragraphs become blockquotes
    so they render in the brighter body colour.

    Group labels arrive in two shapes: the plain ``**名称**`` a renderer-agnostic
    caller emits, and the ``<span class="toc-group">名称</span>`` the web page
    needs to size the label above its entries. The span is unwrapped here first,
    so both shapes reach ``_promote_toc_sections`` as ``**名称**`` and end up as
    the same ``###`` heading. Leaving it alone is not neutral: a chat renderer
    prints the tag as text, and the reader sees ``<span class="toc-group">``
    where a section title should be.
    """
    value = _ANCHOR_ID_RE.sub("", value)
    # 换行是必需的：网页上「<span>板块名</span>（标题汇总如下…）」是同一行，
    # 而 _TOC_SECTION_RE 要求整行只有 **名称** 才升级成 ###。不拆行的话板块名
    # 停在加粗，和正文小标题混在一起，读者分不清章节从哪开始。
    value = _TOC_GROUP_SPAN_RE.sub(
        lambda match: f"**{_strip_html_tags(match.group(1))}**\n", value
    )
    value = _convert_details_to_markdown(value)
    url_by_title = _collect_item_urls(value)
    value = _TOC_ENTRY_RE.sub(
        lambda match: _render_ranked_entry(match, url_by_title), value
    )
    value = _promote_toc_sections(value)
    value = _drop_tag_blocks(value)
    value = _flatten_residual_markup(value)
    value = _SOFT_BREAK_RE.sub("\n\n", value)
    value = _promote_body_paragraphs(value)
    return value
