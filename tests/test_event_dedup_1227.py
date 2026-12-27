# -*- coding: utf-8 -*-
"""12-27 新闻筛选优化 1+2：同事件去重前置 + 去重后回填；财经要闻候选供给。

优化 1：
- 分析模型输出 event_key（主体+事件），去重前先按事件键折叠同事件重复；
- 跨板块同事件只留最高分主稿，同板块最多 1 主稿 + 1 第二角度；
- 被折叠/并走的同事件重复不再占名额，回填只补不同事件的过线条目；
- 跨板块去重后空出的名额从不同事件候选回填。

优化 2：
- config.github.json 增加国内财经/政策信源（国家统计局、东方财富、中新网财经）
  与两条中文财经 query；阈值不变。
"""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from rich.console import Console

from src.ai.prompting import analysis as analysis_prompt
from src.models import (
    CategoryGroupConfig,
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    DigestConfig,
    ProcessingConfig,
    ProcessingResult,
    ProfileSettingsConfig,
    SourceType,
)
from src.orchestrator import BalancedDigestResult, HorizonOrchestrator
from src.processing import ProfileRegistry
from src.processing.digest_rules import (
    _collapse_same_event,
    _event_key_of,
    _fill_group_quotas,
)

import pytest


@pytest.fixture(autouse=True)
def _trace_tmp(tmp_path, monkeypatch):
    from src.processing import dedup_trace as _dedup_trace

    monkeypatch.setattr(_dedup_trace, "TRACE_DIR", tmp_path)
ROOT = Path(__file__).resolve().parents[1]


def make_item(item_id, score, profile="finance-news", event_key=None, title=None):
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=title or f"title {item_id}",
        url=f"https://example.com/{item_id}",
        content=f"body {item_id}",
        published_at=datetime.now(timezone.utc),
        profile=profile,
        processing=ProcessingResult(
            classification=ClassificationResult(profile=profile, method="source_override"),
            analysis=ContentAnalysis(
                score=score, reason="test", summary=item_id, event_key=event_key
            ),
        ),
    )


def make_orch(groups, settings, max_items=33):
    orch = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orch.config = SimpleNamespace(
        digest=DigestConfig(
            max_items=max_items, group_by="profile", category_groups=groups
        ),
        processing=ProcessingConfig(profile_settings=settings),
    )
    orch.console = Console(record=True)
    orch.icons = {"filter": "", "cleanup": "", "balance": "", "detail": ""}
    orch.profiles = ProfileRegistry.load(ROOT / "profiles", "finance-news")
    return orch


def test_event_key_is_normalized_and_empty_values_ignored():
    assert _event_key_of(make_item("a", 8.0, event_key=" Nvidia H200 Export Rule ")) == (
        "nvidia-h200-export-rule"
    )
    assert _event_key_of(make_item("b", 8.0, event_key="")) == ""
    assert _event_key_of(make_item("c", 8.0, event_key="unknown")) == ""
    assert _event_key_of(make_item("d", 8.0)) == ""


def test_collapse_same_event_cross_profile_keeps_primary_and_same_profile_extra():
    orch = make_orch({}, {})
    items = [
        make_item("cn-hi", 9.0, "china-market", "us-china-trade-truce"),
        make_item("fn-hi", 8.8, "finance-news", "us-china-trade-truce"),
        make_item("fn-2", 8.5, "finance-news", "us-china-trade-truce"),
        make_item("fn-3", 8.0, "finance-news", "us-china-trade-truce"),
        make_item("fn-other", 7.0, "finance-news", "ecb-rate-hike"),
        make_item("fn-nokey", 6.5, "finance-news", None),
    ]
    kept, dropped = _collapse_same_event(orch, items, log=False)
    assert [i.id for i in kept] == ["cn-hi", "fn-other", "fn-nokey"]
    # 跨板块只留最高分主稿；同板块第二角度给 fn-2（fn-hi 已是另一板块主稿的重复），
    # fn-3 是第三条同事件，必须折叠。
    assert {i.id for i in dropped} == {"fn-hi", "fn-2", "fn-3"}


def test_collapse_same_event_same_profile_keeps_one_extra():
    orch = make_orch({}, {})
    items = [
        make_item("a1", 9.0, "finance-news", "japan-cpi"),
        make_item("a2", 8.5, "finance-news", "japan-cpi"),
        make_item("a3", 8.0, "finance-news", "japan-cpi"),
    ]
    kept, dropped = _collapse_same_event(orch, items, log=False)
    assert [i.id for i in kept] == ["a1", "a2"]
    assert [i.id for i in dropped] == ["a3"]


def test_dedup_before_quota_lets_next_different_event_take_the_slot(monkeypatch):
    """同事件重复不再占位：3 条同事件（1 主 + 1 角度 + 1 重复）+ 不同事件，
    limit=3 时第 3 个名额给不同事件，而不是给第三条同事件。"""
    orch = make_orch(
        {
            "finance-news": CategoryGroupConfig(
                name="财经要闻", limit=3, categories=["finance-news"]
            )
        },
        {"finance-news": ProfileSettingsConfig(threshold=6.0)},
        max_items=3,
    )

    async def fake_merge(input_items, *, log=True, cross_profile=False):
        return input_items

    monkeypatch.setattr(orch, "merge_topic_duplicates", fake_merge)
    items = [
        make_item("a1", 9.0, event_key="us-china-trade-truce"),
        make_item("a2", 8.8, event_key="us-china-trade-truce"),
        make_item("a3", 8.6, event_key="us-china-trade-truce"),
        make_item("b1", 8.0, event_key="ecb-rate-hike"),
        make_item("c1", 7.0, event_key="japan-cpi"),
    ]
    result = asyncio.run(orch.filter_items(items, log=False))
    ids = [i.id for i in result.items]
    assert ids == ["a1", "a2", "b1"]
    assert "a3" not in ids


def test_fill_group_quotas_skips_same_event_key():
    orch = make_orch(
        {
            "finance-news": CategoryGroupConfig(
                name="财经要闻", limit=3, categories=["finance-news"]
            )
        },
        {"finance-news": ProfileSettingsConfig(threshold=6.0)},
    )
    selected = [
        make_item("a1", 9.0, event_key="evt-k1"),
        make_item("b1", 8.0, event_key="evt-k2"),
    ]
    result = BalancedDigestResult(
        items=selected,
        enabled=True,
        group_counts={"finance-news": 2},
        group_limits={"finance-news": 3},
    )
    pool = [
        make_item("a2", 7.5, event_key="evt-k1"),  # 与已选同事件，不得回填
        make_item("c1", 7.0, event_key="evt-k3"),  # 不同事件，可以回填
    ]
    filled = _fill_group_quotas(orch, result, pool, [], [], log=False)
    assert [i.id for i in filled.items] == ["a1", "b1", "c1"]
    assert filled.group_counts["finance-news"] == 3


def test_cross_profile_dedup_refills_from_different_event(monkeypatch):
    """跨板块去重删掉一条后，空出的名额从同组不同事件的过线条目回填。"""
    orch = make_orch(
        {
            "china-market": CategoryGroupConfig(
                name="中国股市", limit=2, categories=["china-market"]
            )
        },
        {"china-market": ProfileSettingsConfig(threshold=6.0)},
    )

    async def fake_merge(input_items, *, log=True, cross_profile=False):
        if cross_profile:
            return [i for i in input_items if i.id != "x"]
        return input_items

    monkeypatch.setattr(orch, "merge_topic_duplicates", fake_merge)
    items = [
        make_item("x", 9.0, "china-market", "evt-kx"),
        make_item("y", 7.0, "china-market", "evt-ky"),
        make_item("z", 6.5, "china-market", "evt-kz"),
    ]
    result = asyncio.run(orch.filter_items(items, log=False))
    assert [i.id for i in result.items] == ["y", "z"]


def test_analysis_contract_outputs_event_key():
    assert "event_key" in analysis_prompt.ANALYSIS_RULES
    registry = ProfileRegistry.load(ROOT / "profiles", "finance-news")
    system = analysis_prompt.analysis_system_prompt(registry.get("finance-news"))
    assert '"event_key"' in system
    assert "tradability" not in analysis_prompt.ANALYSIS_RULES


def test_merge_prompt_shows_event_key(monkeypatch):
    import src.orchestrator as orchestrator_module

    captured = {}

    class FakeClient:
        async def complete(self, **kwargs):
            captured["user"] = kwargs.get("user", "")
            return json.dumps({"duplicates": [], "keep_extra": []})

    monkeypatch.setattr(orchestrator_module, "create_ai_client", lambda cfg: FakeClient())
    orch = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orch.config = SimpleNamespace(ai=None)
    orch.console = Console(record=True)
    items = [
        make_item("a", 9.0, event_key="us-china-trade-truce"),
        make_item("b", 8.0, event_key="ecb-rate-hike"),
    ]
    asyncio.run(orch.merge_topic_duplicates(items, log=False))
    assert "Event: us-china-trade-truce" in captured["user"]


def test_config_adds_finance_supply_without_touching_thresholds():
    cfg = json.loads((ROOT / "data" / "config.github.json").read_text(encoding="utf-8"))
    rss_urls = {s.get("url") for s in cfg["sources"]["rss"]}
    assert "https://www.stats.gov.cn/sj/zxfb/rss.xml" in rss_urls
    assert "http://rss.eastmoney.com/rss_partener.xml" in rss_urls
    assert "https://www.chinanews.com.cn/rss/finance.xml" in rss_urls
    finance_rss = [
        s
        for s in cfg["sources"]["rss"]
        if s.get("name") in {"国家统计局", "东方财富", "中新网财经"}
    ]
    assert len(finance_rss) == 3
    queries = [q.get("query", "") for q in cfg["sources"]["google_news"]]
    assert any("国务院" in q and "降准" in q for q in queries)
    assert any("社融" in q and "工业增加值" in q for q in queries)
    # 阈值口径不动
    settings = cfg["processing"]["profile_settings"]
    assert settings["finance-news"]["threshold"] == 6.0
    assert settings["china-market"]["threshold"] == 6.0
    assert settings["tech-news"]["threshold"] == 6.5
    assert settings["ai-hardware"]["threshold"] == 6.5
    assert settings["ai-app"]["threshold"] == 6.0
    # 板块配额不动
    groups = cfg["digest"]["category_groups"]
    assert groups["finance-news"]["limit"] == 8
    assert groups["china-market"]["limit"] == 10
    assert groups["tech-news"]["limit"] == 5
    assert groups["ai-hardware"]["limit"] == 5
    assert groups["ai-app"]["limit"] == 5


def test_finance_news_adds_foreign_sources_and_foreign_outweighs_domestic():
    import re

    cfg = json.loads((ROOT / "data" / "config.github.json").read_text(encoding="utf-8"))
    src = cfg["sources"]
    cjk = re.compile(r"[\u4e00-\u9fff]")
    rss_urls = {s.get("url") for s in src["rss"]}
    for url in (
        "https://www.cnbc.com/id/20910258/device/rss/rss.html",
        "https://www.economist.com/finance-and-economics/rss.xml",
        "https://www.ft.com/markets?format=rss",
        "https://www.federalreserve.gov/feeds/press_all.xml",
        "https://www.scmp.com/rss/92/feed",
    ):
        assert url in rss_urls
    queries = [q.get("query", "") for q in src["google_news"]]
    assert any("FOMC" in q for q in queries)
    assert any("nonfarm payrolls" in q for q in queries)

    def profiles_of(entry):
        p = entry.get("profile")
        return p if isinstance(p, list) else [p]

    counts = {}
    for entry in src["rss"]:
        if not entry.get("enabled", True):
            continue
        domestic = bool(cjk.search(entry.get("name", "")))
        for p in profiles_of(entry):
            counts.setdefault(p, [0, 0])[0 if domestic else 1] += 1
    for entry in src["google_news"]:
        if not entry.get("enabled", True):
            continue
        domestic = (
            entry.get("language") == "zh-CN"
            or entry.get("country") == "CN"
            or bool(cjk.search(entry.get("query", "")))
        )
        for p in profiles_of(entry):
            counts.setdefault(p, [0, 0])[0 if domestic else 1] += 1
    # 除中国股市外，早报各新闻板块的国外信源数都多于国内信源
    for p in ("finance-news", "tech-news", "ai-hardware", "ai-app"):
        domestic, foreign = counts[p]
        assert foreign > domestic, (p, domestic, foreign)
