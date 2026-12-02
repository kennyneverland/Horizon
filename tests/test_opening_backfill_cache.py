"""同花顺回填的落盘缓存：同一缺失日期重跑不该再花两次请求。

背景：归档缺那一天、东财的 dated pool 又拿不到历史时，基线只能走同花顺按日期
回填（涨停池 + 炸板池，分页时更多）。这一天已经收盘，池子不会再变，可早报、
晚报、重跑会反复问到同一个日期，每次都是现抓。缓存落在 ``data/opening/backfill``
下，不进 ``load_previous`` 的扫描范围，也不会丢掉 ``backfilled`` 标记。

所有用例都不碰网络：``_ths_pool`` 被打桩。
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import src.processing.opening as opening

CST = timezone(timedelta(hours=8))


def _ts(hour: int, minute: int) -> int:
    return int(datetime(2026, 12, 1, hour, minute, tzinfo=CST).timestamp())


def _stub_pool(calls):
    async def fake(client, url, date, **kwargs):
        calls.append((url, date))
        if url == opening.THS_ZT_URL:
            return [
                {
                    "name": "甲股份",
                    "code": "000001",
                    "first_limit_up_time": _ts(9, 30),
                    "high_days": "首板",
                }
            ]
        return []

    return fake


def test_second_call_reads_the_disk_cache(tmp_path, monkeypatch):
    calls: list = []
    monkeypatch.setattr(opening, "_ths_pool", _stub_pool(calls))
    store = tmp_path / "opening"
    cache = opening._backfill_path(store, "20261201")

    first = asyncio.run(opening._ths_previous(None, "20261201", cache=cache))
    assert len(calls) == 2  # 涨停池 + 炸板池，各一次

    second = asyncio.run(opening._ths_previous(None, "20261201", cache=cache))
    assert len(calls) == 2, "第二次仍在请求，缓存没生效"
    assert second == first
    assert first["backfilled"] is True
    assert (store / opening.BACKFILL_DIR / "20261201.json").is_file()


def test_without_a_store_every_call_refetches(monkeypatch):
    """没给存档目录就不落盘：单次调用、测试不该在仓库里留下文件。"""
    calls: list = []
    monkeypatch.setattr(opening, "_ths_pool", _stub_pool(calls))
    asyncio.run(opening._ths_previous(None, "20261201"))
    asyncio.run(opening._ths_previous(None, "20261201"))
    assert len(calls) == 4


def test_cache_for_another_date_is_ignored(tmp_path):
    cache = opening._backfill_path(tmp_path, "20261201")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"date": "20261128", "backfilled": True}), encoding="utf-8")
    assert opening._load_backfill(cache, "20261201") is None


def test_snapshot_without_the_backfilled_mark_is_not_used(tmp_path):
    """存档那份是 09:40 实时快照，口径比回填低 6–7 只，不能当回填结果读回来。"""
    cache = opening._backfill_path(tmp_path, "20261201")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"date": "20261201", "sealed_open": 48}), encoding="utf-8")
    assert opening._load_backfill(cache, "20261201") is None
