# -*- coding: utf-8 -*-
"""2026-12-22 审计 P2-1 + 拍板 2+3：外溢票归属题材取同花顺强概念第一条、同票一行、命中记日志。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import post_market as pm  # noqa: E402


def _payload():
    return {
        "date": "2026-12-22",
        "filter": {"0": {"rows": [{"name": "红太阳", "code": "000525"}]}},
        "concepts": {
            "000525": {
                "name": "红太阳",
                "concepts": [
                    {"name": "农药", "why": "主营农药"},
                    {"name": "草甘膦", "why": "草甘膦产品"},
                ],
                "sector": "农化制品",
                "themes": [],
            }
        },
    }


def _read():
    return {
        "date": "2026-12-22",
        "focus": {
            "主线": [
                {"theme": "食品饮料", "stocks": [{"name": "红太阳", "sector": "农化制品"}]},
                {"theme": "农业", "stocks": [{"name": "红太阳", "sector": "农化制品"}]},
            ],
            "活跃": [],
            "潜伏": [],
        },
    }


def test_owner_is_first_strong_concept_and_one_row(tmp_path, monkeypatch):
    log = tmp_path / "ov.jsonl"
    monkeypatch.setattr(pm, "_OVERFLOW_LOG_PATH", log)
    payload = _payload()
    read = _read()
    pm._mark_theme_overflow(payload, read)
    focus = read["focus"]
    assert focus["主线"] == []
    ov = focus["外溢"]
    assert len(ov) == 1
    assert ov[0]["theme"] == "农药"
    assert [s["name"] for s in ov[0]["stocks"]] == ["红太阳"]
    st = ov[0]["stocks"][0]
    assert st["theme_flag"] == "概念外溢（不作推荐依据）"
    assert st["overflow_from"] in ("食品饮料", "农业")
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(rows) == 2  # 两次命中都记日志，便于词表桥接复盘
    assert {r["model_theme"] for r in rows} == {"食品饮料", "农业"}
    assert all(r["owner_theme"] == "农药" and r["owner_source"] == "同花顺强概念" for r in rows)
    assert all(r["code"] == "000525" for r in rows)


def test_fallback_to_sector_when_no_ths_concepts(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "_OVERFLOW_LOG_PATH", tmp_path / "ov.jsonl")
    payload = {"date": "2026-12-22", "filter": {}, "concepts": {}}
    read = {
        "date": "2026-12-22",
        "focus": {
            "主线": [],
            "活跃": [{"theme": "食品饮料", "stocks": [{"name": "某股", "sector": "农化制品"}]}],
            "潜伏": [],
        },
    }
    pm._mark_theme_overflow(payload, read)
    ov = read["focus"]["外溢"]
    assert len(ov) == 1 and ov[0]["theme"] == "农化制品"
    rows = [json.loads(x) for x in (tmp_path / "ov.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[0]["owner_source"] == "板块"


def test_fail_open_when_no_labels_at_all(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "_OVERFLOW_LOG_PATH", tmp_path / "ov.jsonl")
    payload = {"date": "2026-12-22", "filter": {}, "concepts": {}}
    read = {
        "focus": {
            "主线": [{"theme": "食品饮料", "stocks": [{"name": "无数据股"}]}],
            "活跃": [],
            "潜伏": [],
        }
    }
    pm._mark_theme_overflow(payload, read)
    assert len(read["focus"]["主线"]) == 1
    assert not read["focus"].get("外溢")
