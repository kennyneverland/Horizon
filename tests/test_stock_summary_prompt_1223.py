# -*- coding: utf-8 -*-
"""2026-12-23 关联个股一句话总结：贴合新闻理由 + 盘面指标提示机会/风险。"""
import asyncio
from types import SimpleNamespace

from src.ai import summarizer
from src.ai.prompting.stock_summary import STOCK_SUMMARY_SYSTEM, build_blocks
from src.processing import ths_stock_metrics as sm


def test_prompt_binds_reason_and_metrics():
    assert "题材理由" in STOCK_SUMMARY_SYSTEM
    assert "不得编造" in STOCK_SUMMARY_SYSTEM
    assert "不写买卖建议" in STOCK_SUMMARY_SYSTEM
    assert "机会" in STOCK_SUMMARY_SYSTEM and "风险" in STOCK_SUMMARY_SYSTEM
    assert "近 10 日走弱" in STOCK_SUMMARY_SYSTEM
    # 题材盘面保留板块主力净额；2027-01-01 用户放开，个股盘面也含前日/前5日主力净额
    assert "过去 5 日主力净额" in STOCK_SUMMARY_SYSTEM
    assert "个股盘面：昨日涨跌幅、今日 09:45 涨跌幅、60 日涨幅" in STOCK_SUMMARY_SYSTEM
    assert "前日主力净额、前5日主力净额（同花顺口径，亿元）" in STOCK_SUMMARY_SYSTEM
    assert "个股不放主力净额数值" not in STOCK_SUMMARY_SYSTEM
    blocks = build_blocks([{"title": "某新闻", "summary": "摘要", "themes": [
        {"name": "机器人", "direction": "positive", "reason": "订单落地",
         "board": "昨日 +1.20% · 昨日主线（连续 2 天） · 昨日主力净额 +3.40 亿 · 5 日主力净额 -6.10 亿",
         "members": [{"name": "旋极信息", "code": "300324", "note": "近 10 日走弱",
                      "metrics": "昨日 -1.51% · 60 日 +10.63%"}]}]}])
    assert "理由：订单落地" in blocks
    assert "题材盘面：昨日 +1.20%" in blocks
    assert "5 日主力净额 -6.10 亿" in blocks
    assert "旋极信息(300324)｜备注：近 10 日走弱｜盘面：昨日 -1.51%" in blocks


class _FakeClient:
    def __init__(self):
        self.user = ""

    async def complete(self, system, user):
        self.user = user
        return '{"summaries": [{"theme": "机器人", "code": "300324", "summary": "与订单落地相关，近 10 日走弱需防回调"}]}'


def test_attach_stock_summaries_with_metrics(monkeypatch):
    monkeypatch.setattr(sm, "fetch_many", lambda codes, today="": {
        "300324": {"y_pct": -1.51, "gain60": 10.63, "new_high60": False, "high60_dist": -36.3}})
    monkeypatch.setattr(sm, "load_opening_quotes", lambda root, today: {})
    monkeypatch.setattr(sm, "load_stock_flow", lambda root, yday: {})
    monkeypatch.setattr(
        sm, "load_stock_flow_doc",
        lambda root, date: {"source": "ths", "stocks": {"300324": {"y_net": 0.12, "d5_net": -0.34}}},
    )
    themes = [{"name": "机器人", "direction": "positive", "reason": "订单落地",
               "board": {"date": "20261223"},
               "members": ["旋极信息(300324)（近 10 日走弱）"]}]
    item = SimpleNamespace(title="t", metadata={"ashare_themes": themes},
                           processing=SimpleNamespace(analysis=SimpleNamespace(summary="s")))
    client = _FakeClient()
    s = summarizer.DailySummarizer(ai_client=client)
    asyncio.run(s._attach_stock_summaries([item], "2026-12-24"))
    assert "备注：近 10 日走弱" in client.user
    assert "昨日 -1.51%" in client.user and "60 日 +10.63%" in client.user
    assert "距 60 日高点 -36.30%" in client.user
    assert "前日主力净额 +0.12 亿（同花顺）" in client.user
    assert "前5日主力净额 -0.34 亿（同花顺）" in client.user
    assert "题材盘面：" in client.user
    assert themes[0]["stock_summaries"]["300324"].startswith("与订单落地相关")


def test_attach_without_client_is_noop():
    themes = [{"name": "机器人", "members": ["旋极信息(300324)"]}]
    item = SimpleNamespace(title="t", metadata={"ashare_themes": themes}, processing=None)
    s = summarizer.DailySummarizer()
    asyncio.run(s._attach_stock_summaries([item], "2026-12-24"))
    assert "stock_summaries" not in themes[0]
