# -*- coding: utf-8 -*-
"""诗句留痕：连续两天没有开篇引子，得能查到每一次尝试拿到了什么。

``log/poem.json`` 是相对路径，测试里 chdir 到 tmp_path，写到的是临时目录。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_poem_log", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _read_log(tmp_path):
    return json.loads((tmp_path / "log" / "poem.json").read_text(encoding="utf-8"))


def test_one_run_is_appended_with_its_trace(post_market, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    trace = [
        {"attempt": "first", "verdict": "ok", "poem": "无边落木萧萧下，", "poem_from": "《登高》"},
        {"attempt": "final", "verdict": "printed", "poem": "无边落木萧萧下，", "poem_from": "《登高》"},
    ]
    post_market._write_poem_log("2026-12-10", trace, {"《次北固山下》"})

    rows = _read_log(tmp_path)
    assert len(rows) == 1
    assert rows[0]["date"] == "2026-12-10"
    assert rows[0]["banned"] == ["《次北固山下》"]
    assert [step["attempt"] for step in rows[0]["trace"]] == ["first", "final"]


def test_a_second_run_keeps_the_first(post_market, tmp_path, monkeypatch):
    """只追加，不覆盖：昨天那次的痕迹不能因为今天跑了一次就没了。"""
    monkeypatch.chdir(tmp_path)
    post_market._write_poem_log("2026-12-09", [{"attempt": "first", "verdict": "blank"}], set())
    post_market._write_poem_log("2026-12-10", [{"attempt": "first", "verdict": "ok"}], set())

    rows = _read_log(tmp_path)
    assert [row["date"] for row in rows] == ["2026-12-09", "2026-12-10"]


def test_only_the_last_entries_survive(post_market, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(post_market, "POEM_LOG_KEEP", 3)
    for day in range(1, 6):
        post_market._write_poem_log(f"2026-12-0{day}", [], set())

    rows = _read_log(tmp_path)
    assert [row["date"] for row in rows] == [
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
    ]


def test_a_broken_file_does_not_stop_the_run(post_market, tmp_path, monkeypatch):
    """旧文件坏了就当没有，重写一份新的，而不是抛出去拖垮晚报。"""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "log").mkdir()
    (tmp_path / "log" / "poem.json").write_text("{not json", encoding="utf-8")

    post_market._write_poem_log("2026-12-10", [{"attempt": "first"}], set())

    rows = _read_log(tmp_path)
    assert len(rows) == 1
    assert rows[0]["date"] == "2026-12-10"

def test_the_fallback_asks_for_one_poem_only(post_market):
    """补诗请求只带四段研判：字段越少，模型越没有省掉 poem 的余地。"""
    body = post_market._poem_only_body(
        {"model": "qwen-test"},
        {
            "sections": [
                {"h": "盘面总结", "p": "沪指微跌，成交缩到七千亿"},
                {"h": "重点信号", "p": "连板高度降到三板"},
            ]
        },
        {"kpi": {"date": "2026-12-10"}},
    )
    assert body["model"] == "qwen-test"
    assert body["max_tokens"] == 300
    assert len(body["messages"]) == 2
    assert "沪指微跌" in body["messages"][1]["content"]
    assert "必填" in body["messages"][0]["content"]


def test_the_fallback_carries_the_days_market_facts(post_market):
    """补诗要贴着盘面挑：盘面事实必须进正文，不能只给四段研判。"""
    payload = {
        "kpi": {"date": "2026-12-10", "limit_up": 62, "limit_down": 9},
        "extra": {"breadth": {"max_board": 4, "turnover": "1.87万亿"}},
    }
    body = post_market._poem_only_body(
        {"model": "qwen-test"}, {"sections": [{"h": "盘面总结", "p": "缩量分化"}]}, payload
    )
    text = body["messages"][1]["content"]
    assert "当日盘面事实" in text
    assert "缩量分化" in text
    assert "62" in text or "1.87万亿" in text


def test_no_facts_and_no_read_means_no_poem(post_market):
    """盘面与研判都没有时不发：此时挑任何一首都是「不顾盘面给一首」。"""
    assert post_market._poem_only_body({}, {}, {"kpi": {"date": "2026-12-10"}}) is None
    assert post_market._poem_only_body({}, {}, {}) is None