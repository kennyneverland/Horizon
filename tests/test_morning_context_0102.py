# -*- coding: utf-8 -*-
"""2027-01-02 优化建议方案 建议一：前日晚报热点上下文（morning_context）。"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ai.prompting.analysis import analysis_system_prompt, analysis_user_prompt  # noqa: E402
from src.models import ContentAnalysis, ContentItem  # noqa: E402
from src.processing import morning_context as mc  # noqa: E402


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False))


def _seed(root: Path) -> None:
    _write(root / "data" / "focus_themes" / "2026-12-31.json", {
        "date": "2026-12-31",
        "buckets": {
            "主线": [{"theme": "数字经济", "stocks": []}, {"theme": "机器人概念", "stocks": []}],
            "潜伏": [{"theme": "金属锌", "stocks": []}],
        },
        "cited_news": [{"time": "20:00", "title": "工信部发布数字经济三年行动方案", "source": "x"}],
    })
    _write(root / "data" / "market_history" / "2026-12-31.json", {
        "date": "2026-12-31",
        "lines": [{"line": "数字经济", "today": 31, "streak": 7}],
        "strength_all": [
            {"name": "数字经济", "pct": 3.59},
            {"name": "机器人概念", "pct": 2.58},
            {"name": "金属锌", "pct": 2.8},
        ] + [{"name": "填充%d" % i, "pct": 9.0 - i * 0.1} for i in range(12)],
        "board_flow_ths": {"concept": [{"name": "数字经济", "main_force_net": 1.2e9}]},
    })


def test_switch_modes(monkeypatch):
    assert mc.mode("shadow") == "shadow"
    assert mc.mode("off") == "off"
    assert mc.mode("") == "on"
    assert mc.mode("weird") == "on"
    monkeypatch.setenv(mc.SWITCH_ENV, "off")
    assert mc.mode() == "off"


def test_build_confirms_only_market_confirmed(tmp_path):
    _seed(tmp_path)
    doc = mc.build("2027-01-04", tmp_path)
    assert doc["source_date"] == "2026-12-31"
    assert doc["confirmed"] == ["数字经济"]
    by = {t["theme"]: t for t in doc["themes"]}
    assert by["数字经济"]["is_confirmed"] is True
    assert by["数字经济"]["streak"] == 7 and by["数字经济"]["limit_up"] == 31
    assert by["数字经济"]["focus_bucket"] == "主线"
    assert by["机器人概念"]["is_confirmed"] is False
    assert by["金属锌"]["is_confirmed"] is False
    assert doc["cited_news"] == ["工信部发布数字经济三年行动方案"]
    saved = json.loads((tmp_path / "data" / "morning_context" / "2027-01-04.json").read_text(encoding="utf-8"))
    assert saved["confirmed"] == ["数字经济"]
    assert mc.ensure("2027-01-04", tmp_path)["confirmed"] == ["数字经济"]


def test_build_without_focus_themes_returns_none(tmp_path):
    assert mc.build("2027-01-04", tmp_path) is None
    assert mc.prompt_block(None) == ""
    assert mc.prompt_block({"themes": [{"theme": "x", "is_confirmed": False}]}) == ""


def test_prompt_block_and_prompt_injection():
    doc = {"source_date": "2026-12-31", "themes": [{"theme": "数字经济", "focus_bucket": "主线", "streak": 7, "limit_up": 31, "is_confirmed": True}]}
    block = mc.prompt_block(doc)
    assert "数字经济" in block and "不因热点加分" in block
    item = ContentItem(id="t1", title="工信部发布数字经济三年行动方案", url="https://x/1", content="正文", source_type="rss", published_at="2027-01-01T00:00:00+08:00")
    user = analysis_user_prompt(item, "Content: 正文", "", block)
    assert "数字经济" in user and user.endswith(block)
    plain = SimpleNamespace(analysis_prompt="POLICY")
    assert '"hot_theme_match":' not in analysis_system_prompt(plain)
    hot = analysis_system_prompt(plain, hot_context=True)
    assert '"hot_theme_match":' in hot and '"hot_boost":' in hot and '"hot_reason":' in hot


def test_hot_fields_model_and_cited():
    ca = ContentAnalysis.model_validate({"score": 6.5, "reason": "r", "summary": "s", "hot_theme_match": "数字经济", "hot_boost": 2, "hot_reason": "预算"})
    assert ca.hot_theme_match == "数字经济" and ca.hot_boost == 2.0
    assert mc.is_cited("工信部发布数字经济三年行动方案", ["工信部发布数字经济三年行动方案"]) is True
    assert mc.is_cited("英伟达发布新一代 GPU", ["工信部发布数字经济三年行动方案"]) is False


def test_board_flow_net_field_confirms_robot(tmp_path):
    """2027-01-02 审计修复：同花顺 board_flow.concept 字段是 net（亿元），不是 main_force_net。"""
    _write(tmp_path / "data" / "focus_themes" / "2026-12-31.json", {
        "buckets": {"主线": [{"theme": "数字经济", "stocks": []}, {"theme": "机器人概念", "stocks": []}]},
    })
    concepts = [{"name": "机器人概念", "net": 112.66}]
    concepts += [{"name": "填充%d" % i, "net": 50.0 - i} for i in range(7)]
    concepts += [{"name": "数字经济", "net": 1.2}]
    _write(tmp_path / "data" / "market_history" / "2026-12-31.json", {
        "lines": [{"line": "数字经济", "today": 31, "streak": 7}],
        "strength_all": [{"name": "数字经济", "pct": 3.59}, {"name": "机器人概念", "pct": 2.58}],
        "board_flow": {"source": "ths", "concept": concepts},
    })
    doc = mc.build("2027-01-04", tmp_path)
    by = {t["theme"]: t for t in doc["themes"]}
    assert by["机器人概念"]["net"] == 112.66
    assert by["机器人概念"]["is_confirmed"] is True
    assert any("主力净额第" in r for r in by["机器人概念"]["confirm_reasons"])


def test_missed_streak_counts_limit_up_decline_and_absent_strength(tmp_path):
    """未兑现口径补涨停家数回落；主题不在 strength_all 时仍按涨停家数判断。"""
    for day in ("2026-12-28", "2026-12-29", "2026-12-30"):
        _write(tmp_path / "data" / "focus_themes" / ("%s.json" % day), {
            "buckets": {"主线": [{"theme": "数字经济", "stocks": []}]}
        })
    for day, lu in (("2026-12-28", 30), ("2026-12-29", 20), ("2026-12-30", 12), ("2026-12-31", 8)):
        _write(tmp_path / "data" / "market_history" / ("%s.json" % day), {
            "lines": [{"line": "数字经济", "today": lu, "streak": 5}],
            "strength_all": [{"name": "数字经济", "pct": 1.5}],
        })
    _write(tmp_path / "data" / "market_history" / "2026-12-31.json", {
        "lines": [{"line": "数字经济", "today": 8, "streak": 5}],
        "strength_all": [{"name": "数字经济", "pct": 1.5}],
    })
    # 次日涨幅仍为正，但涨停家数连续回落 → 计 3 日未兑现
    assert mc._missed_streak(tmp_path, "2027-01-04", "数字经济") == 3


def test_filter_cited_and_apply_hot_boost():
    doc = {"cited_news": ["工信部发布数字经济三年行动方案"]}
    a = SimpleNamespace(title="工信部发布数字经济三年行动方案")
    b = SimpleNamespace(title="英伟达发布新一代 GPU")
    kept, dropped = mc.filter_cited([a, b], doc)
    assert kept == [b] and dropped == [a]
    assert mc.filter_cited([a, b], {"cited_news": []}) == ([a, b], [])

    ca = ContentAnalysis.model_validate({"score": 5.5, "reason": "r", "summary": "s",
                                         "hot_theme_match": "数字经济", "hot_boost": 2, "hot_reason": "预算"})
    boosted = mc.apply_hot_boost(ca)
    assert boosted.score == 7.0
    hi = ContentAnalysis.model_validate({"score": 8.5, "reason": "r", "summary": "s",
                                         "hot_theme_match": "数字经济", "hot_boost": 2})
    assert mc.apply_hot_boost(hi).score == 8.5
    zero = ContentAnalysis.model_validate({"score": 5.5, "reason": "r", "summary": "s",
                                           "hot_theme_match": "数字经济", "hot_boost": 0})
    assert mc.apply_hot_boost(zero).score == 5.5
