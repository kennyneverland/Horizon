# -*- coding: utf-8 -*-
"""昨日观点回验交给模型写条件—结论对照句，代码校验事实与降级。"""

from __future__ import annotations

import json

import scripts.post_market as pm
from scripts.post_market_page import _prior_result_html
from src.processing import prior_review


def _prior():
    return {
        "checked_on": "2026-12-17",
        "source_date": "2026-12-16",
        "buckets": {"主线": {"hit": 1, "total": 1}},
        "hit": 1,
        "total": 1,
        "items": [
            {
                "bucket": "主线",
                "theme": "机器人概念",
                "status": "hit",
                "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
                "stocks": [{"name": "兆威机电", "role": "主攻"}],
                "why": "进主线追踪（12 家涨停）",
                "layer": "部分兑现（题材兑现，个股未兑现）",
                "member_ups": ["维宏股份", "景业智能", "兆威机电"],
                "theme_zt_count": 12,
                "theme_zt_names": ["A", "B"],
                "stock_today": [
                    {"name": "兆威机电", "pct": -0.79, "boards": None, "limit_up": False}
                ],
                "theme_today": {
                    "zt_count": 12,
                    "zt_names": ["A", "B"],
                    "sector_pct": 0.74,
                    "net_yi": -38.01,
                    "in_mainline": True,
                    "code_why": "进主线追踪（12 家涨停）",
                },
                "signal_eval": {
                    "subject": "兆威机电",
                    "subject_pct": -0.79,
                    "checks": [
                        {"kind": "boards", "text": "兆威机电今日跌0.8%、未涨停，未晋级3连板", "met": False}
                    ],
                    "condition_met": False,
                },
            }
        ],
        "miss": [],
        "no_sample": [],
    }


def _model_reply(**overrides):
    row = {
        "theme": "机器人概念",
        "condition_status": "triggered",
        "conclusion_status": "not_occurred",
        "review": "个股今日未晋级3板，触发了昨日风险条件；但板块今日未退潮，风险提示暂未应验，偏空结论今日未兑现。",
    }
    row.update(overrides)
    return json.dumps({"reviews": [row]}, ensure_ascii=False)


def test_build_input_keeps_signal_and_today_facts():
    doc = prior_review.build_input({}, _prior())
    assert doc["checked_on"] == "2026-12-17"
    assert len(doc["items"]) == 1
    item = doc["items"][0]
    assert item["signal"].startswith("兆威机电")
    assert item["stock_today"][0]["pct"] == -0.79
    assert item["theme_today"]["zt_count"] == 12
    assert item["theme_today"]["sector_pct"] == 0.74
    assert item["theme_today"]["net_yi"] == -38.01


def test_review_prior_result_attaches_valid_review_and_persists(monkeypatch, tmp_path):
    monkeypatch.setattr(prior_review, "_call_model", lambda *a, **k: (_model_reply(), ""))
    prior = _prior()
    out = prior_review.review_prior_result(
        {"date": "2026-12-17"}, prior, conf={"model": "test-model"}, out_dir=tmp_path
    )
    assert out["status"] == "ok"
    ai = prior["items"][0]["ai_review"]
    assert ai["condition_status"] == "triggered"
    assert ai["conclusion_status"] == "not_occurred"
    assert "风险提示暂未应验" in ai["review"]
    saved = json.loads((tmp_path / "2026-12-17.json").read_text(encoding="utf-8"))
    assert saved["reviews"][0]["theme"] == "机器人概念"
    assert saved["model"] == "test-model"
    assert saved["input"]["items"][0]["signal"].startswith("兆威机电")
    assert saved["input"]["items"][0]["theme_today"]["zt_count"] == 12


def test_review_rejects_invented_number_and_falls_back(monkeypatch, tmp_path):
    monkeypatch.setattr(
        prior_review,
        "_call_model",
        lambda *a, **k: (
            _model_reply(review="个股今日未晋级3板，但板块上涨5.55%、未退潮。"),
            "",
        ),
    )
    prior = _prior()
    out = prior_review.review_prior_result({}, prior, out_dir=tmp_path)
    assert out["status"] == "rejected"
    assert "ai_review" not in prior["items"][0]
    assert any("5.55" in x["reason"] for x in out["rejected"])


def test_review_rejects_triggered_condition_written_as_not_met(monkeypatch, tmp_path):
    monkeypatch.setattr(
        prior_review,
        "_call_model",
        lambda *a, **k: (
            _model_reply(review="个股今日未晋级3板，但条件未成立，板块今日未退潮。"),
            "",
        ),
    )
    prior = _prior()
    out = prior_review.review_prior_result({}, prior, out_dir=tmp_path)
    assert out["status"] == "rejected"
    assert "ai_review" not in prior["items"][0]
    assert any("条件未成立" in x["reason"] for x in out["rejected"])


def test_review_without_key_keeps_old_wording(monkeypatch, tmp_path):
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    prior = _prior()
    out = prior_review.review_prior_result(
        {},
        prior,
        conf={"api_key_env": "DASHSCOPE_API_KEY", "base_url": "http://127.0.0.1:1"},
        out_dir=tmp_path,
    )
    assert out["status"] == "failed"
    assert "ai_review" not in prior["items"][0]


def test_page_uses_ai_review_before_code_wording():
    prior = _prior()
    prior["items"][0]["ai_review"] = {
        "condition_status": "triggered",
        "conclusion_status": "not_occurred",
        "review": "个股今日未晋级3板，触发了昨日风险条件；但板块今日未退潮，风险提示暂未应验，偏空结论今日未兑现。",
    }
    html = _prior_result_html({"prior_result": prior})
    assert "今日回验：个股今日未晋级3板，触发了昨日风险条件；但板块今日未退潮，风险提示暂未应验" in html
    assert "部分兑现：题材兑现（机器人概念今日进主线追踪（12 家涨停））" in html
    assert "条件未成立" not in html


def test_page_miss_with_ai_review_does_not_say_condition_not_met():
    item = {
        "theme": "机器人概念",
        "status": "miss",
        "signal": "兆威机电若无法晋级3板，则需警惕板块退潮风险。",
        "signal_eval": {"subject": "兆威机电", "subject_pct": -0.79, "checks": [], "condition_met": False},
        "ai_review": {
            "condition_status": "triggered",
            "conclusion_status": "occurred",
            "review": "个股今日未晋级3板，触发了昨日风险条件；板块今日退潮，风险提示应验。",
        },
    }
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-16",
                "checked_on": "2026-12-17",
                "buckets": {"主线": {"hit": 0, "total": 1}},
                "hit": 0,
                "total": 1,
                "items": [item],
                "miss": [item],
                "no_sample": [],
            }
        }
    )
    assert "今日回验：个股今日未晋级3板，触发了昨日风险条件；板块今日退潮，风险提示应验，昨日推荐未兑现。" in html
    assert "与昨日判断不一致" not in html


def test_prior_result_exposes_theme_and_stock_facts(monkeypatch):
    entry = {
        "date": "2026-12-16",
        "rule_version": 1,
        "model": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "兆威机电", "role": "主攻"}],
                }
            ]
        },
        "verify": {
            "checked_on": "2026-12-17",
            "verdicts": [
                {
                    "bucket": "主线",
                    "theme": "机器人概念",
                    "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "兆威机电", "role": "主攻"}],
                    "hit": True,
                    "status": "hit",
                    "why": "进主线追踪（12 家涨停）",
                    "theme_zt_count": 12,
                    "theme_zt_names": ["A", "B"],
                    "member_ups": [],
                    "stock_hit": False,
                    "theme_hit": True,
                    "layer": "部分兑现（题材兑现，个股未兑现）",
                }
            ],
        },
    }
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda day: entry)
    payload = {
        "em_zt": [],
        "today_themes": [],
        "extra": {"strength_all": [{"name": "机器人概念", "pct": 0.74, "main_force_net": -38.01}]},
    }
    out = pm._prior_result(payload, "2026-12-17")
    v = out["items"][0]
    assert v["theme_today"]["zt_count"] == 12
    assert v["theme_today"]["sector_pct"] == 0.74
    assert v["theme_today"]["net_yi"] == -38.01
    assert v["theme_today"]["in_mainline"] is True
    assert v["stock_today"][0]["name"] == "兆威机电"


def test_name_code_map_uses_stock_codes_fallback_for_prior_names():
    codes = pm._name_code_map({})
    assert codes.get("鸣志电器") == "603728"
    assert codes.get("证通电子") == "002197"
    assert codes.get("百利电气") == "600468"


def test_prior_result_summary_labels_weak_partial_layer():
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-17",
                "total": 4,
                "hit": 4,
                "layers": {"部分兑现（题材有涨停，未成板块效应）": 2},
                "items": [],
                "no_sample": [],
            }
        }
    )
    assert "2 个部分兑现（题材有涨停，未成板块效应）" in html
