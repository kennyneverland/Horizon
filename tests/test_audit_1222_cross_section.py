# -*- coding: utf-8 -*-
"""审计 12-22 复发项：同一事件跨板块只留一条。"""
import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from rich.console import Console

import src.orchestrator as orchestrator_module
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator


def make_item(item_id, score, profile):
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=f"title {item_id}",
        url=f"https://example.com/{item_id}",
        content=f"body {item_id}",
        published_at=datetime.now(timezone.utc),
        profile=profile,
        processing=ProcessingResult(
            classification=ClassificationResult(profile=profile, method="source_override"),
            analysis=ContentAnalysis(score=score, reason="test", summary=item_id),
        ),
    )


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.systems = []

    async def complete(self, **kwargs):
        self.systems.append(kwargs.get("system", ""))
        return json.dumps(self.response)


def run_dedup(monkeypatch, items, response, **kwargs):
    client = FakeClient(response)
    monkeypatch.setattr(orchestrator_module, "create_ai_client", lambda config: client)
    orchestrator = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orchestrator.config = SimpleNamespace(ai=None)
    orchestrator.console = Console(record=True)
    return asyncio.run(orchestrator.merge_topic_duplicates(items, log=False, **kwargs)), client


def test_default_keeps_cross_profile_items(monkeypatch):
    items = [make_item("a", 9.0, "china-market"), make_item("b", 8.0, "ai-hardware")]
    result, _ = run_dedup(monkeypatch, items, {"duplicates": [[0, 1]]})
    assert [item.id for item in result] == ["a", "b"]


def test_cross_profile_merges_and_ignores_keep_extra(monkeypatch):
    items = [
        make_item("a", 9.0, "china-market"),
        make_item("b", 8.0, "ai-hardware"),
        make_item("c", 7.0, "other-tech"),
    ]
    result, client = run_dedup(
        monkeypatch, items, {"duplicates": [[0, 1, 2]], "keep_extra": [1]}, cross_profile=True
    )
    assert [item.id for item in result] == ["a"]
    assert "CROSS-SECTION" in client.systems[0]
    assert "body b" in result[0].content
