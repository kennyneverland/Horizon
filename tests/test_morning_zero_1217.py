"""2026-12-17 早报 0 条故障回归：国内源清空、严格观察口径、空报保护。"""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from rich.console import Console

from src.ai.prompting import analysis
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    ProcessingResult,
    ProfileSettingsConfig,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator
from src.processing.analysis_log import write_analysis_log
from src.processing.source_cap import apply_balanced_digest_with_cap


def _item(item_id, publisher, *, score=6.0, tradability=1, tradability_strict=None):
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=item_id,
        url=f"https://example.com/{item_id}",
        published_at=datetime.now(timezone.utc),
        metadata={"source_name": publisher},
        processing=ProcessingResult(
            classification=ClassificationResult(profile="china-market", method="source_override"),
            analysis=ContentAnalysis(
                score=score,
                reason="test",
                summary=item_id,
                tradability=tradability,
                tradability_strict=tradability_strict,
            ),
        ),
    )


def test_domestic_balance_does_not_empty_all_domestic_pool():
    """没有国外源时，不能再把国内源逐条删到 0（12-17 早报 4→0）。"""
    orchestrator = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orchestrator.console = Console(record=True)
    items = [
        _item("a", "财联社"),
        _item("b", "证券时报"),
        _item("c", "第一财经"),
        _item("d", "证券之星"),
    ]
    result = apply_balanced_digest_with_cap(
        orchestrator,
        items,
        lambda pool, log=False: SimpleNamespace(items=list(pool)),
        limit=None,
        log=True,
    )
    assert [item.id for item in result.items] == ["a", "b", "c", "d"]


def test_domestic_balance_still_works_when_foreign_items_exist():
    orchestrator = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orchestrator.console = Console(record=True)
    items = [
        _item("d1", "财联社"),
        _item("d2", "证券时报"),
        _item("d3", "第一财经"),
        _item("f1", "Bloomberg"),
        _item("f2", "Reuters"),
    ]
    result = apply_balanced_digest_with_cap(
        orchestrator,
        items,
        lambda pool, log=False: SimpleNamespace(items=list(pool)),
        limit=None,
        log=True,
    )
    # 规则仍是「国内源少于国外源」：2 个国外源时只留 1 个国内源。
    ids = {item.id for item in result.items}
    assert ids == {"d1", "f1", "f2"} or ids == {"d2", "f1", "f2"} or ids == {"d3", "f1", "f2"}
    assert sum(1 for item_id in ids if item_id.startswith("d")) == 1
    assert {"f1", "f2"} <= ids


def test_strict_tradability_is_logged_but_does_not_block(tmp_path):
    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    item = _item("x", "财联社", score=6.5, tradability=1, tradability_strict=0)
    path = write_analysis_log(
        [item],
        settings,
        tmp_path,
        today="20261217",
        console=Console(record=True),
    )
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert row["tradability"] == 1
    assert row["tradability_strict"] == 0
    assert row["gated"] is False
    assert row["passed"] is True


def test_prompt_moves_strict_caliber_out_of_shared_rules():
    """2026-12-17 用户确认：严格口径移出共享系统提示，仅中国股市保留中等 tradability 判断。"""
    rules = analysis.ANALYSIS_RULES
    assert "tradability_strict" not in rules
    assert "只有同行业、同主题、海外扩产或海外初创融资" not in rules
    assert "tradability 只做粗筛" in rules
    prompt = analysis.analysis_system_prompt(SimpleNamespace(analysis_prompt=""))
    assert '"tradability"' in prompt
    assert '"tradability_strict"' not in prompt
    china = (Path(__file__).resolve().parents[1] / "profiles/china-market/analysis.md").read_text(encoding="utf-8")
    assert "# tradability 判定（中国股市）" in china
    assert "不要因为「没有点名具体 A 股上市公司」" in china


def test_empty_digest_stops_and_marks_failure():
    orchestrator = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orchestrator.console = Console(record=True)
    with pytest.raises(RuntimeError, match="0 条"):
        orchestrator._require_digest_items([])
    assert "入报 0 条" in orchestrator.console.export_text()
