# -*- coding: utf-8 -*-
"""题材成员抓取：三种「拿不到成员」必须分开处理。

2026-12-08 早报实测：国产芯片的题材页已经消失，抓取返回空，旧逻辑却退了
11-23 的缓存，还给它分了 4 只票；智算中心是同一天被 429 限流，退的 12-07
缓存本来就是最新。两件事共用一个分支，结果一个有损、一个无损，日志上却
长得一样。

这里钉三件事：
- 页面 200 但解析不出成员 → 判下架，返回空并记入 retired，不碰缓存；
- 429 限流且缓存可用 → 用缓存，不进 retired；
- 正常抓到 → 用新名单。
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


def _fetcher_with_cache(key, members):
    f = at.MemberFetcher()
    at.MemberFetcher._load_members()[key] = {"date": "2026-11-23", "members": list(members)}
    return f


def test_page_without_members_is_retired_not_cached(monkeypatch):
    """页面还在但没成员 = 题材已下架，不许拿旧名单顶上。"""
    f = _fetcher_with_cache(at._normalise("国产芯片"), ["甲(000001)", "乙(000002)"])
    monkeypatch.setattr(f, "_fetch_sync", lambda slug: [])
    out = _run(f.get("/ticai/gcxp-c95b.html", 10, "国产芯片"))
    assert out == []
    assert "/ticai/gcxp-c95b.html" in f.retired


def test_throttled_falls_back_to_cache(monkeypatch):
    """429 是这次没抓到，名单本身没变，退缓存是对的（智算中心那天就是）。"""
    f = _fetcher_with_cache(at._normalise("智算中心（AIDC）"), ["丙(000003)"])

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    monkeypatch.setattr(f, "_fetch_sync", _boom)
    out = _run(f.get("/ticai/sjzx-3c81.html", 182, "智算中心（AIDC）"))
    assert out == ["丙(000003)"]
    assert "/ticai/sjzx-3c81.html" not in f.retired


def test_throttled_without_cache_is_not_retired(monkeypatch):
    """限流且没缓存：本次空，但题材没下架，不能剔除。"""
    f = at.MemberFetcher()

    def _boom(slug):
        raise _Boom("HTTP Error 429: Too Many Requests")

    monkeypatch.setattr(f, "_fetch_sync", _boom)
    out = _run(f.get("/ticai/xxx.html", 5, "某题材"))
    assert out == []
    assert f.retired == set()


def test_fresh_fetch_wins(monkeypatch):
    """抓到就用新的，不碰缓存也不进 retired。"""
    f = _fetcher_with_cache(at._normalise("智算中心（AIDC）"), ["旧(000009)"])
    monkeypatch.setattr(f, "_fetch_sync", lambda slug: ["新(000010)", "新二(000011)"])
    out = _run(f.get("/ticai/sjzx-3c81.html", 2, "智算中心（AIDC）"))
    assert out == ["新(000010)", "新二(000011)"]
    assert f.retired == set()
