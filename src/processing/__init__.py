"""Profile-driven content processing."""

from .profiles import LoadedProfile, ProfileRegistry
from . import next_day as _next_day
from .markdown_breaks import harden_watch_lines

_ORIGINAL_RENDER_MATRIX = _next_day.render_matrix


def _render_matrix_with_watch_lines(result, labels=None):
    return harden_watch_lines(_ORIGINAL_RENDER_MATRIX(result, labels))


_next_day.render_matrix = _render_matrix_with_watch_lines

__all__ = ["LoadedProfile", "ProfileRegistry"]
