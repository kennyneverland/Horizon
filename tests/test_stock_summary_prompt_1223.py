# -*- coding: utf-8 -*-
"""2026-12-23 关联个股一句话总结提示词与挂载。"""
import asyncio
from types import SimpleNamespace

from src.ai import summarizer
from src.ai.prompting.stock_summary import STOCK_SUMMARY_SYSTEM, build_blocks


def test_prompt_has_reason_binding_constraints():
    assert "题材理由" in STOCK_SUMMARY_SYSTEM
    assert "不得编造" in STOCK_SUMMARY_SYSTEM
    assert "不写买卖建议" in STOCK_SUMMARY_SYSTEM
    blocks = build_blocks([{"title": "某新闻", "summary": "摘要", "themes": [
        {"name": "机器人", "direction": "positive", "reason": "订单落地", "members": [("旋极信息", "300324")]}]}])
    assert "理由：订单落地" in blocks and "旋极信息(300324)" in blocks


class _FakeClient:
    async def complete(self, system, user):
        return '{"summaries": [{"theme": "机器人", "code": "300324", "summary": "双轮驱动"}]}'


def test_attach_stock_summaries():
    themes = [{"name": "机器人", "direction": "positive", "reason": "x",
               "members": ["旋极信息(300324)"]}]
    item = SimpleNamespace(title="t", metadata={"ashare_themes": themes},
                           processing=SimpleNamespace(analysis=SimpleNamespace(summary="s")))
    s = summarizer.DailySummarizer(ai_client=_FakeClient())
    asyncio.run(s._attach_stock_summaries([item], "2026-12-24"))
    assert themes[0]["stock_summaries"]["300324"] == "双轮驱动"


def test_attach_without_client_is_noop():
    themes = [{"name": "机器人", "members": ["旋极信息(300324)"]}]
    item = SimpleNamespace(title="t", metadata={"ashare_themes": themes}, processing=None)
    s = summarizer.DailySummarizer()
    asyncio.run(s._attach_stock_summaries([item], "2026-12-24"))
    assert "stock_summaries" not in themes[0]
