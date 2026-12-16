# -*- coding: utf-8 -*-
"""主线强度题材映射：物理AI 用两项同花顺概念等权合成，基础建设对 PPP概念。"""
from __future__ import annotations

import json

import scripts.lianban_extra as le
import scripts.post_market as pm


def test_physical_ai_composite_and_infra_alias(monkeypatch):
    boards = [
        {"name": "多模态AI", "pct": -0.01, "net": 7.4},
        {"name": "机器视觉", "pct": 0.75, "net": 36.43},
        {"name": "PPP概念", "pct": -1.06, "net": -15.59},
    ]
    monkeypatch.setattr(
        pm, "_ths_block_all", lambda kind="gnzjl", pages=0: boards if kind == "gnzjl" else []
    )
    payload = {
        "date": "2026-12-16",
        "matrix": {
            "lines": [
                {"line": "物理AI", "today": 3, "prev": 0},
                {"line": "基础建设", "today": 2, "prev": 0},
            ]
        },
        "extra": {},
    }
    rows = pm._concept_strength(payload)
    assert rows is not None
    by_name = {r["name"]: r for r in rows}
    # 物理AI：多模态AI -0.01% 与 机器视觉 +0.75% 等权平均 = +0.37% -> +0.4%
    assert by_name["物理AI"]["pct"] == "+0.4%"
    assert by_name["物理AI"]["matched"] == "多模态AI+机器视觉"
    assert by_name["物理AI"]["composite"] == "多模态AI+机器视觉"
    # 基础建设：沿用题材映射表的 PPP概念，不再漏成「无对应」。
    assert by_name["基础建设"]["pct"] == "-1.1%"
    assert by_name["基础建设"]["matched"] == "PPP概念"
    assert payload["extra"]["strength_meta"]["hit"] == 2
    assert not payload["extra"].get("strength_missing")

    payload["extra"]["strength_em"] = rows
    note = " ".join(pm._strength_note(payload))
    assert "物理AI 取多模态AI+机器视觉等权平均" in note
    lines = pm._strength_lines(payload)
    assert any("物理AI +0.4%（多模态AI+机器视觉等权平均）" in x for x in lines)
    hint = le._strength_hint(payload, rows)
    assert "物理AI 取多模态AI+机器视觉等权平均" in hint


def test_strength_aliases_read_theme_map(tmp_path, monkeypatch):
    """主线强度别名只读 data/ths_theme_map.json，代码里不再有第二份别名表。"""
    assert not hasattr(pm, "_STRENGTH_ALIASES")
    real = pm._load_strength_aliases()
    assert real["基础建设"] == ("PPP概念",)
    assert real["光通信"] == ("共封装光学(CPO)",)
    mp = tmp_path / "ths_theme_map.json"
    mp.write_text(json.dumps({"map": {"测试题材": "测试板块"}}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(pm, "_THEME_MAP_PATH", mp)
    hit, name = pm._concept_match("测试题材", [{"name": "测试板块", "pct": 1.0, "net": 1.0}])
    assert hit is not None and name == "测试板块"
