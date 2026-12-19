# -*- coding: utf-8 -*-
"""12-18 晚报审计完整落地（12-19）：第 4 条口径与名单一致、第 10 条回检原始值、第 21 条英文标题译中文。"""
from __future__ import annotations

import json

import scripts.post_market as pm
import scripts.post_market_page as page
from src.processing import focus_ledger


def _entry():
    return {
        "date": "2026-12-16",
        "rule_version": 1,
        "model": {
            "活跃": [
                {
                    "theme": "机器人概念",
                    "signal": "巨轮智能若放量则继续走强",
                    "stocks": [{"name": "露笑科技", "role": ""}],
                    "shown": True,
                },
                {
                    "theme": "减速器",
                    "signal": "鸣志电器若高开则启动",
                    "stocks": [{"name": "鸣志电器", "role": ""}],
                    "shown": True,
                },
            ],
        },
        "verify": None,
    }


def test_theme_zt_count_and_names_same_basis(monkeypatch, tmp_path):
    monkeypatch.setattr(focus_ledger, "_DIR", tmp_path)
    focus_ledger._upsert(_entry())
    payload = {
        "em_zt": [
            {"c": "002031", "n": "巨轮智能", "lbc": 1},
            {"c": "603988", "n": "神驰机电", "lbc": 1},
            {"c": "603360", "n": "百傲化学", "lbc": 1},
            {"c": "002617", "n": "露笑科技", "lbc": 1},
            {"c": "603728", "n": "鸣志电器", "lbc": 2},
            {"c": "000678", "n": "襄阳轴承", "lbc": 1},
        ],
        "matrix": {"lines": [{"line": "机器人", "today": 3}]},
        "extra": {
            "theme_members": [
                {
                    "theme": "机器人概念",
                    "members": [
                        {"name": "巨轮智能"},
                        {"name": "神驰机电"},
                        {"name": "百傲化学"},
                        {"name": "露笑科技"},
                    ],
                },
                {"theme": "减速器", "members": [{"name": "鸣志电器"}, {"name": "襄阳轴承"}]},
            ]
        },
        "concepts": {},
    }
    focus_ledger.verify(payload, "2026-12-17")
    row = json.loads((tmp_path / "2026-12.jsonl").read_text(encoding="utf-8").splitlines()[0])
    verdicts = {v["theme"]: v for v in row["verify"]["verdicts"]}
    robot = verdicts["机器人概念"]
    assert robot["theme_zt_count"] == 3
    # 题材库成员 4 个与矩阵 3 家对不上：只写家数不列名单，避免「3 家」跟 4 个名字
    assert robot["theme_zt_names"] == []
    assert "题材当日 3 家涨停（主线追踪口径" not in robot["why"]
    assert "进主线追踪（3 家涨停）" in robot["why"]
    red = verdicts["减速器"]
    assert red["theme_zt_count"] == 2
    assert set(red["theme_zt_names"]) == {"鸣志电器", "襄阳轴承"}
    assert "涨停池口径" in red["why"]


def test_prior_watch_turnover_check_uses_raw_value(monkeypatch):
    monkeypatch.setattr(
        pm.next_day,
        "load",
        lambda day: {
            "_source_date": "2026-12-16",
            "watch": [{"if": "若明日成交额低于1.35万亿", "then": "则量能不足"}],
        },
    )
    monkeypatch.setattr(pm.next_day, "opening_snapshot", lambda day: None)
    monkeypatch.setattr(pm, "_prior_watch_from_trace", lambda d: {})
    payload = {"kpi": {}, "breadth_history": {"today": {"turnover_yi": 13466.43}}}
    out = pm._prior_watch_input(payload, "2026-12-17")
    chk = out["watch"][0]["turnover_check"]
    assert "13,466 亿" in chk
    assert "低于阈值 1.35万亿" in chk


def test_foreign_news_title_translated_with_original(monkeypatch):
    class _Resp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    zh = "阿科玛（Arkema）将中国 PVDF 产能扩大 35%，并因电池需求上调扩产目标"
    reply = {"choices": [{"message": {"content": json.dumps({"titles": [{"i": 0, "zh": zh}]}, ensure_ascii=False)}}]}
    monkeypatch.setattr(
        pm.urllib.request,
        "urlopen",
        lambda req, timeout=0: _Resp(json.dumps(reply, ensure_ascii=False).encode("utf-8")),
    )
    monkeypatch.setenv("KUKU_TEST_KEY", "x")
    orig = "Arkema Expands PVDF Capacity in China by 35% - European Coatings"
    payload = {
        "resonance": {
            "strong_only": [
                {
                    "name": "PVDF概念",
                    "caliber": "concept",
                    "level": "watch",
                    "days": 1,
                    "latest_limit_up": 1,
                    "concept_members": 17,
                    "latest_in_concept_rate": 5.88,
                    "gap_to_resonance": 4.12,
                    "news_count": 1,
                    "news_related": [{"title": orig, "source": "google_news/European Coatings", "url": ""}],
                }
            ]
        }
    }
    n = pm.translate_foreign_news(payload, {"base_url": "http://example.invalid/v1", "model": "m", "api_key_env": "KUKU_TEST_KEY"})
    assert n == 1
    title = payload["resonance"]["strong_only"][0]["news_related"][0]["title"]
    assert title == f"{zh}（原文 {orig}）"
    html = page._resonance_html(payload)
    assert zh in html
    assert f"原文 {orig}" in html
