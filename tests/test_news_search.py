# -*- coding: utf-8 -*-
"""题材名定向检索与共振召回补充的单元测试。"""

from __future__ import annotations

import json

import pytest

from src.processing import news_search as ns
from src.processing import resonance_judge as rj

ITEMS = [
    {
        "title": "旅游酒店概念反复活跃 桂林旅游2连板",
        "date": "2026-12-11 09:40:38",
        "url": "u1",
        "mediaName": "东财",
        "content": "导语一",
    },
    {
        "title": "我国新增4个最佳旅游乡村",
        "date": "2026-12-05 10:00:00",
        "url": "u2",
        "mediaName": "新华",
        "content": "导语二",
    },
    {
        "title": "量子科技概念拉升",
        "date": "2026-12-10 09:00:00",
        "url": "u3",
        "mediaName": "东财",
    },
    {
        "title": "旅游板块走强",
        "date": "2026-11-01 09:00:00",
        "url": "u4",
        "mediaName": "东财",
    },
]


def _jsonp(items):
    body = json.dumps({"result": {"cmsArticleWebOld": items}, "code": 0}, ensure_ascii=False)
    return "cb(" + body + ")"


class TestParseJsonp:
    def test_reads_items(self):
        got = ns.parse_jsonp(_jsonp(ITEMS))
        assert len(got) == 4
        assert got[0]["title"].startswith("旅游酒店")

    def test_plain_text_returns_empty(self):
        assert ns.parse_jsonp("not jsonp at all") == []
        assert ns.parse_jsonp("") == []

    def test_missing_result_returns_empty(self):
        assert ns.parse_jsonp('cb({"code":0})') == []


class TestSearchTheme:
    def test_keeps_title_hits_within_window(self, monkeypatch):
        monkeypatch.setattr(ns, "_fetch", lambda url, timeout: _jsonp(ITEMS))
        rows = ns.search_theme("旅游", today="2026-12-11")
        titles = [r["title"] for r in rows]
        # 标题不含「旅游」的剔除；超出 7 天窗口的剔除
        assert titles == ["旅游酒店概念反复活跃 桂林旅游2连板", "我国新增4个最佳旅游乡村"]

    def test_marks_source_and_kind(self, monkeypatch):
        monkeypatch.setattr(ns, "_fetch", lambda url, timeout: _jsonp(ITEMS))
        rows = ns.search_theme("旅游", today="2026-12-11")
        assert all(r["from_search"] is True for r in rows)
        assert rows[0]["source"].startswith("东财搜索")
        assert rows[0]["news_kind"] in ("fact", "panel", "rating")

    def test_respects_limit(self, monkeypatch):
        monkeypatch.setattr(ns, "_fetch", lambda url, timeout: _jsonp(ITEMS))
        rows = ns.search_theme("旅游", today="2026-12-11", limit=1)
        assert len(rows) == 1

    def test_fetch_failure_degrades_to_empty(self, monkeypatch):
        def boom(url, timeout):
            raise OSError("network down")

        monkeypatch.setattr(ns, "_fetch", boom)
        assert ns.search_theme("旅游", today="2026-12-11") == []

    def test_blank_name_returns_empty(self):
        assert ns.search_theme("") == []


class TestMerge:
    def test_pool_first_and_deduped(self):
        pooled = [{"title": "A"}, {"title": "B"}]
        found = [{"title": "B"}, {"title": "C"}]
        got = ns.merge(pooled, found, limit=10)
        assert [r["title"] for r in got] == ["A", "B", "C"]

    def test_limit_applies_after_merge(self):
        got = ns.merge([{"title": "A"}], [{"title": "B"}, {"title": "C"}], limit=2)
        assert [r["title"] for r in got] == ["A", "B"]


class TestCollectCandidatesSearch:
    def _streak(self, name="旅游"):
        return [{"name": name, "caliber": "industry", "level": "watch", "days": 2}]

    def test_search_fills_empty_recall(self):
        built = rj.collect_candidates(
            self._streak(),
            [],
            search_fn=lambda name, extra=None: [
                {"title": "旅游板块走强", "date": "2026-12-10", "source": "东财搜索", "from_search": True},
                {"title": "新增旅游乡村", "date": "2026-12-09", "source": "东财搜索", "from_search": True},
            ],
        )
        rows = built["news"]["旅游"]
        assert len(rows) == 2
        assert [r["idx"] for r in rows] == [0, 1]
        assert all(r["from_search"] for r in rows)

    def test_no_search_fn_keeps_pool_only(self):
        built = rj.collect_candidates(self._streak(), [])
        assert built["news"]["旅游"] == []

    def test_search_failure_does_not_raise(self):
        def boom(name, extra=None):
            raise RuntimeError("boom")

        built = rj.collect_candidates(self._streak(), [], search_fn=boom)
        assert built["news"]["旅游"] == []

    def test_skips_search_when_pool_is_rich(self):
        pool = [
            {"title": f"旅游新闻{i}", "date": "2026-12-10", "source": "rss"} for i in range(12)
        ]
        called = []

        def spy(name, extra=None):
            called.append(name)
            return []

        rj.collect_candidates(self._streak(), pool, search_fn=spy)
        # 召回已够 SEARCH_MIN_TRIGGER，不再花这次请求
        assert called == []

    def test_dedupes_same_title(self):
        pool = [{"title": "旅游板块走强", "date": "2026-12-10", "source": "rss"}]
        built = rj.collect_candidates(
            self._streak(),
            pool,
            search_fn=lambda name, extra=None: [
                {"title": "旅游板块走强", "date": "2026-12-10", "source": "东财搜索", "from_search": True},
            ],
        )
        assert len(built["news"]["旅游"]) == 1
