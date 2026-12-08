# -*- coding: utf-8 -*-
"""题材成员抓取：三种「拿不到成员」必须分开处理，下架要攒够天数，缓存要过龄。

2026-12-08 早报实测：国产芯片的题材页已经消失，抓取返回空，旧逻辑却退了
11-23 的缓存（已 15 天），还给它分了 4 只票；智算中心是同一天被 429 限流，
退的 12-07 缓存本来就是最新。两件事共用一个分支，结果一个有损、一个无损，
日志上却长得一样。

这里钉六件事：
- 429 限流且缓存可用 → 用缓存，不进 suspected；
- 429 限流且无缓存 → 本次空，但不进 suspected；
- 缓存超过 MEMBERS_MAX_STALE_DAYS 天 → 不给，也不剔题材，只报 WARNING；
- 页面 200 但解析不出成员 → 只记怀疑，名单先照常交回去；
- 要连续 RETIRE_STREAK_DAYS 个交易日都空才剔，同一天跑两次只算一天；
- 抓到成员就把计数清零。

另钉一条保护：多个题材同时「没成员」时一律不剔。解析规则一旦失效，每个
题材都会走进这个分支，那时剔就是把整池题材删光。
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest

from src.processing import ashare_themes as at


class _Boom(Exception):
    code = 429


def _run(coro):
    return asyncio.run(coro)


def _days_before(day: str, n: int) -> str:
    return (date.fromisoformat(day) - timedelta(days=n)).isoformat()


@pytest.fixture(autouse=True)
def _fast(monkeypatch, tmp_path):
    """重试间隔归零；账本和成员缓存都落到临时目录，不碰仓库。"""
    monkeypatch.setattr(at, "FETCH_SPACING", 0)
    monkeypatch.setattr(at, "FETCH_RETRY_WAIT", 0)
    monkeypatch.setattr(at, "RATE_LIMIT_COOLDOWN", 0)
    monkeypatch.setattr(at, "MEMBERS_CACHE_DIR", tmp_path)
    at.MemberFetcher._shared_used = 0
    at.MemberFetcher._shared_cooldown_until = 0.0
    at.MemberFetcher._shared_exhausted = False
    at.MemberFetcher._shared_cache.clear()
    at.MemberFetcher._shared_members = None
    at.MemberFetcher._shared_streak = None
    at.MemberFetcher._shared_members_dirty = False
    at.MemberFetcher._stale_reported.clear()
    yield


def _new_run(monkeypatch, fetch=None) -> "at.MemberFetcher":
    """模拟新进程：限流计数、实例缓存、本运行共享缓存都归零。

    fetch 必须重新挂到新实例上：monkeypatch 只作用于具体对象，新实例拿不到。
    """
    at.MemberFetcher._shared_used = 0
    at.MemberFetcher._shared_cooldown_until = 0.0
    at.MemberFetcher._shared_exhausted = False
    at.MemberFetcher._shared_cache.clear()
    f = at.MemberFetcher()
    if fetch is not None:
        monkeypatch.setattr(f, "_fetch_sync", fetch)
    return f


def _seed_cache(key, members, days_ago=3):
    """播种一份 days_ago 天前的成员表（相对当前 _today）。"""
    day = _days_before(at.MemberFetcher._today(), days_ago)
    at.MemberFetcher._load_members()[key] = {"date": day, "members": list(members)}
    return day


def test_throttled_falls_back_to_cache(monkeypatch):
    """429 是这次没抓到，名单本身没变，退缓存是对的（智算中心那天就是）。"""
    _seed_cache(at._normalise("智算中心（AIDC）"), ["丙(000003)"], days_ago=1)
    f = _new_run(monkeypatch)

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    monkeypatch.setattr(f, "_fetch_sync", _boom)
    out = _run(f.get("/ticai/sjzx-3c81.html", 182, "智算中心（AIDC）"))
    assert out == ["丙(000003)"]
    assert f.suspected == set()


def test_throttled_without_cache_is_not_retired(monkeypatch):
    """限流且没缓存：本次空，但题材没下架，不能剔除。"""
    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    f = _new_run(monkeypatch, _boom)
    out = _run(f.get("/ticai/xxx.html", 5, "某题材"))
    assert out == []
    assert f.suspected == set()
    assert f.retire_verdict() == set()


def test_overaged_cache_is_not_used(monkeypatch):
    """缓存超过上限就不当成员用：宁缺不旧。题材本身不剔。"""
    day = _seed_cache(
        at._normalise("国产芯片"), ["甲(000001)", "乙(000002)"],
        days_ago=at.MEMBERS_MAX_STALE_DAYS + 1,
    )
    assert day

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    f = _new_run(monkeypatch, _boom)
    out = _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert out == []
    # 超龄不是下架：不进 suspected，不会被剔
    assert f.suspected == set()
    assert f.retire_verdict() == set()
    # 但要记下来，当天不进题材块（空条目没信息量）
    assert f.overaged == {"/ticai/gcxp-c95b.html"}


def test_fresh_cache_still_used_within_limit(monkeypatch):
    """刚好在上限内还是得用，否则限流两天就全空了。"""
    _seed_cache(
        at._normalise("国产芯片"), ["甲(000001)"],
        days_ago=at.MEMBERS_MAX_STALE_DAYS,
    )

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    f = _new_run(monkeypatch, _boom)
    out = _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert out == ["甲(000001)"]
    assert f.overaged == set()


def test_first_empty_day_does_not_retire(monkeypatch):
    """只空一天不剔：可能是当天改版、次日就恢复。名单照常交回去。"""
    _seed_cache(at._normalise("国产芯片"), ["甲(000001)", "乙(000002)"], days_ago=2)
    f = _new_run(monkeypatch, lambda slug: [])
    out = _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert out == ["甲(000001)", "乙(000002)"]
    assert "/ticai/gcxp-c95b.html" in f.suspected
    assert f.retire_verdict() == set()
    assert f.streak_record("/ticai/gcxp-c95b.html")["count"] == 1


def test_retires_after_streak_days(monkeypatch):
    """连续 RETIRE_STREAK_DAYS 天都空，才真的剔。"""
    days = ["2026-12-01", "2026-12-02", "2026-12-03"]
    for i, day in enumerate(days, 1):
        monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda d=day: d))
        if i == 1:
            _seed_cache(at._normalise("国产芯片"), ["甲(000001)"], days_ago=2)
        f = _new_run(monkeypatch, lambda slug: [])
        _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
        verdict = f.retire_verdict()
        if i < at.RETIRE_STREAK_DAYS:
            assert verdict == set(), "第 %d 天就剔了" % i
        else:
            assert verdict == {"/ticai/gcxp-c95b.html"}

    rec = f.streak_record("/ticai/gcxp-c95b.html")
    assert rec["count"] == at.RETIRE_STREAK_DAYS
    assert rec["first"] == "2026-12-01"
    assert rec["last"] == "2026-12-03"


def test_same_day_twice_counts_once(monkeypatch):
    """早报和晚报同一天各跑一次，只能算一天。"""
    monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda: "2026-12-01"))
    _seed_cache(at._normalise("国产芯片"), ["甲(000001)"], days_ago=2)
    for _ in range(2):
        f = _new_run(monkeypatch, lambda slug: [])
        _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert f.streak_record("/ticai/gcxp-c95b.html")["count"] == 1
    assert f.retire_verdict() == set()


def test_fetch_success_clears_streak(monkeypatch):
    """恢复出成员就把计数清零，别让旧账本拖着。"""
    monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda: "2026-12-01"))
    _seed_cache(at._normalise("国产芯片"), ["甲(000001)"], days_ago=2)
    f = _new_run(monkeypatch, lambda slug: [])
    _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert f.streak_record("/ticai/gcxp-c95b.html")["count"] == 1

    monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda: "2026-12-02"))
    f2 = _new_run(monkeypatch, lambda slug: ["甲(000001)"])
    _run(f2.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert f2.streak_record("/ticai/gcxp-c95b.html") == {}


def test_two_empty_pages_are_not_retired(monkeypatch):
    """两个题材同时没成员：更像解析失效，一个都不剔（哪怕天数攒够了）。"""
    monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda: "2026-12-01"))
    _seed_cache(at._normalise("国产芯片"), ["甲(000001)"], days_ago=2)
    _seed_cache(at._normalise("智算中心（AIDC）"), ["丙(000003)"], days_ago=1)
    f = _new_run(monkeypatch, lambda slug: [])
    for slug, expected, name in (
        ("/ticai/gcxp-c95b.html", 10, "国产芯片"),
        ("/ticai/sjzx-3c81.html", 182, "智算中心（AIDC）"),
    ):
        _run(f.get(slug, expected, name))
    assert len(f.suspected) == 2
    assert f.retire_verdict() == set()


def test_streak_survives_restart(monkeypatch, tmp_path):
    """账本要能跨运行累积，否则永远攒不到三天。"""
    monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda: "2026-12-01"))
    _seed_cache(at._normalise("国产芯片"), ["甲(000001)"], days_ago=2)
    f = _new_run(monkeypatch, lambda slug: [])
    _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    at.MemberFetcher.save_streak()
    assert (tmp_path / at.RETIRE_STREAK_FILE).exists()

    at.MemberFetcher._shared_streak = None  # 模拟第二天新进程
    monkeypatch.setattr(at.MemberFetcher, "_today", staticmethod(lambda: "2026-12-02"))
    f2 = _new_run(monkeypatch, lambda slug: [])
    _run(f2.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert f2.streak_record("/ticai/gcxp-c95b.html")["count"] == 2
