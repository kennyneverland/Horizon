"""P0-7 watch 透传：模型写了观察点，解析层不许把它丢掉。

2026-12-10 首次落地时漏了 ``_parse_read`` 的白名单，模型即使按模板给出
``watch``，也会在重建 dict 时被丢掉，页面 ``watch`` 恒为空数组、次日没有
可回检的条件。这里守四件事：

1. 合规条目原样保留 kind／if／then／metric；
2. 缺 if 或 then 的条目丢弃——半条条件判不了；
3. kind 与 metric 缺省时给「观察点」「其他」，不留空串；
4. 补诗短请求的模板必须留 ``{recent}`` 位，否则禁用清单传不进去。
"""

from __future__ import annotations

import json

import scripts.post_market as pm


def _raw(**extra):
    doc = {"headline": "降温", "sections": [{"h": "盘面总结", "p": "指数分化。"}]}
    doc.update(extra)
    return json.dumps(doc, ensure_ascii=False)


def test_watch_is_kept():
    read = pm._parse_read(
        _raw(
            watch=[
                {
                    "kind": "观察点",
                    "if": "若明日涨跌比维持80%以上且成交破1.67万亿",
                    "then": "则扩散确认",
                    "metric": "涨跌比",
                },
                {
                    "kind": "风险",
                    "if": "若芯片断板",
                    "then": "则退潮",
                    "metric": "涨停家数",
                },
            ]
        )
    )
    assert len(read["watch"]) == 2
    assert read["watch"][0]["if"] == "若明日涨跌比维持80%以上且成交破1.67万亿"
    assert read["watch"][1]["kind"] == "风险"


def test_watch_item_without_then_is_dropped():
    read = pm._parse_read(
        _raw(
            watch=[
                {"if": "若A", "then": ""},
                {"if": "", "then": "则B"},
                {"if": "若C", "then": "则D"},
            ]
        )
    )
    assert [item["if"] for item in read["watch"]] == ["若C"]


def test_watch_defaults_kind_and_metric():
    item = pm._parse_read(_raw(watch=[{"if": "若A", "then": "则B"}]))["watch"][0]
    assert item["kind"] == "观察点"
    assert item["metric"] == "其他"


def test_watch_absent_is_empty_list():
    assert pm._parse_read(_raw())["watch"] == []


def test_poem_only_prompt_takes_recent_banned_list():
    text = pm.POEM_ONLY_PROMPT.format(friday="", recent="- 不许再用《登高》")
    assert "不许再用《登高》" in text

def test_review_is_kept():
    read = pm._parse_read(
        _raw(
            review=[
                {"if": "若成交额站上1.6万亿", "verdict": "成立", "evidence": "收盘成交1.65万亿"},
                {"if": "若芯片断板", "verdict": "未成立", "evidence": "收盘最高5板"},
                {"if": "若机器人净流出", "verdict": "无法判定", "evidence": "缺收盘净额"},
            ]
        )
    )
    assert [x["verdict"] for x in read["review"]] == ["成立", "未成立", "无法判定"]
    assert read["review"][0]["if"] == "若成交额站上1.6万亿"
    assert read["review"][0]["evidence"] == "收盘成交1.65万亿"


def test_review_bad_verdict_or_empty_if_dropped():
    read = pm._parse_read(
        _raw(
            review=[
                {"if": "若A", "verdict": "兑现"},
                {"if": "", "verdict": "成立"},
                {"if": "若B", "verdict": "成立", "evidence": "x"},
            ]
        )
    )
    assert [x["if"] for x in read["review"]] == ["若B"]


def test_review_absent_is_empty_list():
    assert pm._parse_read(_raw())["review"] == []
