# -*- coding: utf-8 -*-
"""题材成员抓取：三种「拿不到成员」必须分开处理。

2026-12-08 早报实测：国产芯片的题材页已经消失，抓取返回空，旧逻辑却退了
11-23 的缓存，还给它分了 4 只票；智算中心是同一天被 429 限流，退的 12-07
缓存本来就是最新。两件事共用一个分支，结果一个有损、一个无损，日志上却
长得一样。

这里钉四件事：
- 页面 200 但解析不出成员 → 只记怀疑，名单先照常交回去，不当场剔；
- 429 限流且缓存可用 → 用缓存，不进 suspected；
- 429 限流且无缓存 → 本次空，但不进 suspected；
- 正常抓到 → 用新名单。

另钉一条保护：多个题材同时「没成员」时一律不剔。解析规则一旦失效，每个
题材都会走进这个分支，那时剔就是把整池题材删光。
"""

from __future__ import annotations

import asyncio

import pytest

from src.processing import ashare_themes as at


class _Boom(Exception):
    code = 429


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    """把重试间隔归零，否则每个用例要真睡几秒。"""
    monkeypatch.setattr(at, "FETCH_SPACING", 0)
    monkeypatch.setattr(at, "FETCH_RETRY_WAIT", 0)
    monkeypatch.setattr(at, "RATE_LIMIT_COOLDOWN", 0)
    at.MemberFetcher._shared_used = 0
    at.MemberFetcher._shared_cooldown_until = 0.0
    at.MemberFetcher._shared_exhausted = False
    at.MemberFetcher._shared_cache.clear()
    yield


def _fetcher_with_cache(key, members, date="2026-11-23"):
    f = at.MemberFetcher()
    at.MemberFetcher._load_members()[key] = {"date": date, "members": list(members)}
    return f


def test_page_without_members_keeps_list_but_flags(monkeypatch):
    """页面还在但没成员：记怀疑，名单先不丢，等一轮跑完再裁定。"""
    f = _fetcher_with_cache(at._normalise("国产芯片"), ["甲(000001)", "乙(000002)"])
    monkeypatch.setattr(f, "_fetch_sync", lambda slug: [])
    out = _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert out == ["甲(000001)", "乙(000002)"]
    assert "/ticai/gcxp-c95b.html" in f.suspected
    assert f.retire_verdict() == {"/ticai/gcxp-c95b.html"}


def test_throttled_falls_back_to_cache(monkeypatch):
    """429 是这次没抓到，名单本身没变，退缓存是对的（智算中心那天就是）。"""
    f = _fetcher_with_cache(at._normalise("智算中心（AIDC）"), ["丙(000003)"])

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    monkeypatch.setattr(f, "_fetch_sync", _boom)
    out = _run(f.get("/ticai/sjzx-3c81.html", 182, "智算中心（AIDC）"))
    assert out == ["丙(000003)"]
    assert f.suspected == set()


def test_throttled_without_cache_is_not_retired(monkeypatch):
    """限流且没缓存：本次空，但题材没下架，不能剔除。"""
    f = at.MemberFetcher()

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    monkeypatch.setattr(f, "_fetch_sync", _boom)
    out = _run(f.get("/ticai/xxx.html", 5, "某题材"))
    assert out == []
    assert f.suspected == set()
    assert f.retire_verdict() == set()


def test_two_empty_pages_are_not_retired(monkeypatch):
    """两个题材同时没成员：更像解析失效，一个都不剔。"""
    f = _fetcher_with_cache(at._normalise("国产芯片"), ["甲(000001)"])
    at.MemberFetcher._load_members()[at._normalise("智算中心（AIDC）")] = {
        "date": "2026-12-07",
        "members": ["丙(000003)"],
    }
    monkeypatch.setattr(f, "_fetch_sync", lambda slug: [])
    _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    _run(f.get("/ticai/sjzx-3c81.html", 182, "智算中心（AIDC）"))
    assert len(f.suspected) == 2
    assert f.retire_verdict() == set()


def test_fresh_fetch_wins(monkeypatch):
    """抓到就用新的，不碰缓存也不进 suspected。"""
    f = _fetcher_with_cache(at._normalise("智算中心（AIDC）"), ["旧(000009)"])
    monkeypatch.setattr(f, "_fetch_sync", lambda slug: ["新(000010)", "新二(000011)"])
    out = _run(f.get("/ticai/sjzx-3c81.html", 2, "智算中心（AIDC）"))
    assert out == ["新(000010)", "新二(000011)"]
    assert f.suspected == set()
