# -*- coding: utf-8 -*-
"""主线强度题材映射：物理AI 用多模态AI+无人驾驶等权合成，基础建设对 PPP概念。"""
from __future__ import annotations

import scripts.lianban_extra as le
import scripts.post_market as pm


def test_physical_ai_composite_and_infra_alias(monkeypatch):
    boards = [
        {"name": "多模态AI", "pct": -0.01, "net": 7.4},
        {"name": "无人驾驶", "pct": 0.16, "net": 61.2},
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
    # 物理AI：多模态AI -0.01% 与 无人驾驶 +0.16% 等权平均 = +0.075% -> +0.1%
    assert by_name["物理AI"]["pct"] == "+0.1%"
    assert by_name["物理AI"]["matched"] == "多模态AI+无人驾驶"
    assert by_name["物理AI"]["composite"] == "多模态AI+无人驾驶"
    # 基础建设：沿用题材映射表的 PPP概念，不再漏成「无对应」。
    assert by_name["基础建设"]["pct"] == "-1.1%"
    assert by_name["基础建设"]["matched"] == "PPP概念"
    assert payload["extra"]["strength_meta"]["hit"] == 2
    assert not payload["extra"].get("strength_missing")

    payload["extra"]["strength_em"] = rows
    note = " ".join(pm._strength_note(payload))
    assert "物理AI 取多模态AI+无人驾驶等权平均" in note
    assert "数值为今日涨跌幅" in note
    lines = pm._strength_lines(payload)
    assert any("物理AI +0.1%（多模态AI+无人驾驶等权平均）" in x for x in lines)
    hint = le._strength_hint(payload, rows)
    assert "物理AI 取多模态AI+无人驾驶等权平均" in hint
    assert "数值为今日涨跌幅" in hint

def test_edge_ai_composite(monkeypatch):
    boards = [
        {"name": "AI眼镜", "pct": 1.73, "net": -5.5},
        {"name": "智能座舱", "pct": 1.13, "net": -21.01},
        {"name": "智能音箱", "pct": 2.31, "net": 8.4},
        {"name": "智能穿戴", "pct": 1.36, "net": 0.73},
    ]
    monkeypatch.setattr(
        pm, "_ths_block_all", lambda kind="gnzjl", pages=0: boards if kind == "gnzjl" else []
    )
    payload = {
        "date": "2026-12-17",
        "matrix": {"lines": [{"line": "端侧AI", "today": 5, "prev": 0}]},
        "extra": {},
    }
    rows = pm._concept_strength(payload)
    assert rows is not None
    by_name = {r["name"]: r for r in rows}
    # (1.73 + 1.13 + 2.31 + 1.36) / 4 = 1.6325 -> +1.6%
    assert by_name["端侧AI"]["pct"] == "+1.6%"
    assert by_name["端侧AI"]["matched"] == "AI眼镜+智能座舱+智能音箱+智能穿戴"
    assert by_name["端侧AI"]["composite"] == "AI眼镜+智能座舱+智能音箱+智能穿戴"
    assert payload["extra"]["strength_meta"]["hit"] == 1
    assert not payload["extra"].get("strength_missing")
