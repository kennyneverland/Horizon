"""美股异动日志要说明天花板，否则「每天都是 40/40/16」会被当成假日志。

2026-12-11 的评估报告把它列为待查项：连续三天数字一字不变，怀疑是常量。
查下来是结构上限——每词召回 5 条、留 2 条，8 个词就是 40 与 16。
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from rich.console import Console

from src.main import _SourceCappedOrchestrator
from src.models import ContentItem, SourceType
from src.processing.us_movers import MOVER_MAX_PER_QUERY


def _mover_item(query: str, hours_ago: int) -> ContentItem:
    return ContentItem(
        id=f"{query}-{hours_ago}",
        source_type=SourceType.GOOGLE_NEWS,
        title=f"{query} moves",
        url=f"https://example.com/{query}/{hours_ago}",
        published_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
        metadata={"gn_query": query},
    )


def test_mover_log_names_the_ceiling():
    cli = _SourceCappedOrchestrator.__new__(_SourceCappedOrchestrator)
    cli.console = Console(record=True, width=200)
    cli._mover_queries = {"AAPL", "NVDA"}
    items = [_mover_item(q, h) for q in ("AAPL", "NVDA") for h in (1, 2, 3)]

    cli._filter_mover_items(items)

    text = cli.console.export_text()
    assert "美股异动筛选" in text
    assert "上限" in text
    # 6 条里每词留 2 条 → 4 条；上限写的是 2 词 × 2 = 4。
    assert f"留 {2 * MOVER_MAX_PER_QUERY} 条" in text
