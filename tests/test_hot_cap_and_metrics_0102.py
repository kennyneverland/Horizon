# -*- coding: utf-8 -*-
"""2027-01-02 建议一收尾（热点软上限、3 日未兑现降权）与建议三/四（分板块漏斗、热点覆盖）。"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import news_noise_audit as nna  # noqa: E402
from src.processing import digest_rules as dr  # noqa: E402
from src.processing import morning_context as mc  # noqa: E402


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False))


def _item(iid, score, hot=""):
    analysis = SimpleNamespace(score=score, hot_theme_match=hot)
    return SimpleNamespace(id=iid, processing=SimpleNamespace(analysis=analysis))


def _orch():
    return SimpleNamespace(console=SimpleNamespace(print=lambda *a, **k: None), icons={"balance": "*"})


def test_hot_theme_cap_two_and_backfill():
    a = _item("a", 8.0, "数字经济")
    b = _item("b", 7.8, "数字经济")
    c = _item("c", 7.5, "数字经济")
    d = _item("d", 7.0, "")
    kept, removed = dr.cap_by_hot_theme(_orch(), [a, b, c], [a, b, c, d], cap=2)
    assert removed == 1
    assert [x.id for x in kept] == ["a", "b", "d"]
    # 未命中热点的条目不受上限影响
    kept2, removed2 = dr.cap_by_hot_theme(_orch(), [d, _item("e", 6.0, "")], [d], cap=2)
    assert removed2 == 0 and [x.id for x in kept2] == ["d", "e"]


def _seed_missed(root: Path):
    # 12-28、12-29、12-30 连续三日进焦点题材「数字经济」，次日涨幅均 ≤0 → 12-31 视图降权
    for day in ("2026-12-28", "2026-12-29", "2026-12-30"):
        _write(root / "data" / "focus_themes" / ("%s.json" % day), {"buckets": {"主线": [{"theme": "数字经济", "stocks": []}]}})
    for day in ("2026-12-29", "2026-12-30", "2026-12-31"):
        _write(root / "data" / "market_history" / ("%s.json" % day), {"strength_all": [{"name": "数字经济", "pct": -1.2}]})
    _write(root / "data" / "market_history" / "2026-12-31.json", {
        "lines": [{"line": "数字经济", "today": 31, "streak": 7}],
        "strength_all": [{"name": "数字经济", "pct": -1.2}],
    })
    _write(root / "data" / "focus_themes" / "2026-12-31.json", {"buckets": {"主线": [{"theme": "数字经济", "stocks": []}]}})


def test_three_day_miss_demotes_hot_theme(tmp_path):
    _seed_missed(tmp_path)
    doc = mc.build("2027-01-04", tmp_path)
    row = doc["themes"][0]
    assert row["missed_streak"] == 3
    assert row["is_confirmed"] is False
    assert "未兑现" in row.get("demote_reason", "")
    assert doc["confirmed"] == []


def test_collect_day_metrics_by_profile_and_hot(tmp_path):
    _write(tmp_path / "data" / "morning_history" / "2027-01-04.json", {"items": [{"profile": "china-market"}, {"profile": "ai-app"}]})
    rows = [
        {"id": "1", "profile": "china-market", "score": 7.2, "threshold": 6.0, "passed": True, "gated": False, "themes": ["数字经济"], "hot_theme_match": "数字经济", "hot_boost": 2},
        {"id": "2", "profile": "china-market", "score": 8.5, "threshold": 6.0, "passed": True, "gated": False, "themes": [], "hot_theme_match": "", "hot_boost": 0},
        {"id": "3", "profile": "ai-app", "score": 5.0, "threshold": 6.0, "passed": False, "gated": False, "themes": ["AI智能体"], "hot_theme_match": "", "hot_boost": 0},
    ]
    p = tmp_path / "data" / "analysis" / "20270104.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    _write(tmp_path / "data" / "morning_context" / "2027-01-04.json", {"confirmed": ["数字经济"]})
    dm = nna.collect_day_metrics(tmp_path, "2027-01-04")
    cm = dm["by_profile"]["china-market"]
    assert cm["analyzed"] == 2 and cm["passed"] == 2 and cm["themed"] == 1 and cm["high"] == 1
    assert dm["by_profile"]["ai-app"]["passed"] == 0
    assert dm["hot"]["confirmed_themes"] == 1
    assert dm["hot"]["hot_match"] == 1 and dm["hot"]["hot_boosted"] == 1 and dm["hot"]["hot_passed"] == 1
