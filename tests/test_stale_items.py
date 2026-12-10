"""硬闸门：超 7 天的条目不进当日要闻（AUDIT 2026-12-09 的 P1-6/7/8）。"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from src.orchestrator import STALE_ITEM_DAYS, drop_stale_items

NOW = datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc)


def _item(item_id, published):
    return SimpleNamespace(id=item_id, published_at=published)


def test_drops_items_older_than_the_hard_window():
    old = _item("old", NOW - timedelta(days=8))
    fresh = _item("fresh", NOW - timedelta(days=6))

    kept, dropped = drop_stale_items([old, fresh], now=NOW)

    assert [i.id for i in kept] == ["fresh"]
    assert dropped == 1


def test_keeps_items_without_a_publish_time():
    """无日期条目不能凭猜测丢掉，否则整源会空。"""
    undated = _item("undated", None)

    kept, dropped = drop_stale_items([undated], now=NOW)

    assert [i.id for i in kept] == ["undated"]
    assert dropped == 0


def test_boundary_day_is_kept():
    edge = _item("edge", NOW - timedelta(days=STALE_ITEM_DAYS))

    kept, dropped = drop_stale_items([edge], now=NOW)

    assert [i.id for i in kept] == ["edge"]
    assert dropped == 0


def test_naive_datetimes_are_treated_as_utc():
    naive = _item("naive", (NOW - timedelta(days=8)).replace(tzinfo=None))

    kept, dropped = drop_stale_items([naive], now=NOW)

    assert kept == []
    assert dropped == 1
