"""Markdown hard line breaks for the morning brief's watch lines."""

from __future__ import annotations

_LABEL_PREFIXES = ("  重点观察：", "  早盘动向：", "  另可关注：")


def harden_watch_lines(text: str) -> str:
    """Ensure each watch line starts on its own rendered line.

    CommonMark/kramdown only treats two trailing spaces as a hard break;
    leading indentation alone collapses the next line into the same paragraph.
    Server酱 also does not honour <br>, so the two spaces are the shared carrier.
    """
    lines = str(text or "").split("\n")
    for i in range(len(lines) - 1):
        if lines[i + 1].startswith(_LABEL_PREFIXES):
            lines[i] = lines[i].rstrip() + "  "
    return "\n".join(lines)
