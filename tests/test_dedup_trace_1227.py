# -*- coding: utf-8 -*-
"""2026-12-27：AI 去重原始输出与同事件折叠落盘（data/dedup_trace/<日期>.json）。"""

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from rich.console import Console

from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator
from src.processing import dedup_trace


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


def make_orch():
    orch = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orch.config = SimpleNamespace(ai=None)
    orch.console = Console(record=True)
    return orch


def test_merge_topic_duplicates_persists_raw_response_and_decisions(monkeypatch, tmp_path):
    import src.orchestrator as orchestrator_module

    monkeypatch.setattr(dedup_trace, "TRACE_DIR", tmp_path)
    raw = json.dumps({"duplicates": [[0, 1]], "keep_extra": []})

    class FakeClient:
        async def complete(self, **kwargs):
            return raw

    monkeypatch.setattr(orchestrator_module, "create_ai_client", lambda cfg: FakeClient())
    orch = make_orch()
    items = [
        make_item("a", 9.0, event_key="us-china-trade-truce"),
        make_item("b", 8.0, event_key="us-china-trade-truce"),
        make_item("c", 7.0, event_key="ecb-rate-hike"),
    ]
    kept = asyncio.run(orch.merge_topic_duplicates(items, log=False))
    assert [i.id for i in kept] == ["a", "c"]

    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    doc = json.loads(files[0].read_text(encoding="utf-8"))
    assert len(doc["passes"]) == 1
    p = doc["passes"][0]
    assert p["stage"] == "topic_dedup"
    assert p["cross_profile"] is False
    assert p["raw_response"] == raw
    assert p["parsed"] == {"duplicates": [[0, 1]], "keep_extra": []}
    assert p["kept_ids"] == ["a", "c"]
    assert p["dropped_ids"] == ["b"]
    assert [x["event_key"] for x in p["input"]] == [
        "us-china-trade-truce",
        "us-china-trade-truce",
        "ecb-rate-hike",
    ]

    # 第二次（跨板块）调用追加到同一天同一文件
    kept2 = asyncio.run(
        orch.merge_topic_duplicates(kept, log=False, cross_profile=True)
    )
    assert [i.id for i in kept2] == ["a"]
    doc = json.loads(files[0].read_text(encoding="utf-8"))
    assert len(doc["passes"]) == 2
    assert doc["passes"][1]["cross_profile"] is True


def test_merge_topic_duplicates_records_parse_failure(monkeypatch, tmp_path):
    import src.orchestrator as orchestrator_module

    monkeypatch.setattr(dedup_trace, "TRACE_DIR", tmp_path)

    class FakeClient:
        async def complete(self, **kwargs):
            return "not json"

    monkeypatch.setattr(orchestrator_module, "create_ai_client", lambda cfg: FakeClient())
    orch = make_orch()
    items = [make_item("a", 9.0), make_item("b", 8.0)]
    kept = asyncio.run(orch.merge_topic_duplicates(items, log=False))
    assert [i.id for i in kept] == ["a", "b"]
    doc = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    p = doc["passes"][0]
    assert p["note"] == "parse_failed"
    assert p["raw_response"] == "not json"
    assert p["kept_ids"] == ["a", "b"]


def test_write_dedup_trace_never_raises_when_dir_unwritable(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    path = dedup_trace.write_dedup_trace(
        "event_collapse",
        items=[make_item("a", 8.0, event_key="k1")],
        kept=[],
        dropped=[],
        trace_dir=blocker / "sub",
    )
    assert path is None
