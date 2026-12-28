# -*- coding: utf-8 -*-
"""资金承载标注口径统一（2026-12-28 用户裁决）：四档判定 → theme["carry_tier"] → 正文后缀。

验三件事：tiers_of 按 gate_shadow 四档判；annotate 写 carry_tier 且不改 members；
_record_gate_shadow 记档时同步写 carry_tier，供 summarizer._carry_suffix 使用。
"""

from src.ai import gate_shadow
from src.orchestrator import HorizonOrchestrator


class _Console:
    def print(self, *args, **kwargs):
        pass


class _Stub:
    console = _Console()


class _Item:
    def __init__(self, themes):
        self.metadata = {"ashare_themes": themes}


def _ctx():
    pool = {"题材甲": {"members": [{"code": "300324"}, {"code": "600519"}]}}
    prof = {"300324": "芯片设计61.0%", "600519": "白酒95.0%"}
    ind = {"300324": "半导体", "600519": "白酒"}
    terms = {"题材甲": ["芯片"]}
    return pool, prof, ind, terms


def test_tiers_of_four_tiers():
    pool, prof, ind, terms = _ctx()
    tiers = gate_shadow.tiers_of(
        "题材甲",
        ["旋极信息（300324）", "贵州茅台（600519）", "无代码成员"],
        pool, prof, ind, terms,
    )
    # 300324 主营词命中 → benefit；600519 行业不在主导集合 → drop；无代码不进字典
    assert tiers == {"旋极信息（300324）": "benefit", "贵州茅台（600519）": "drop"}


def test_tiers_of_carrier_when_business_word_misses_but_industry_in_top():
    pool = {"题材甲": {"members": [{"code": "300324"}, {"code": "000002"}]}}
    prof = {"300324": "芯片设计61.0%", "000002": "房地产开发90.0%"}
    ind = {"300324": "半导体", "000002": "半导体"}
    terms = {"题材甲": ["芯片"]}
    tiers = gate_shadow.tiers_of("题材甲", ["甲（000002）"], pool, prof, ind, terms)
    assert tiers == {"甲（000002）": "carrier"}


def test_annotate_writes_carry_tier_and_keeps_members():
    pool, prof, ind, terms = _ctx()
    themes = [{"name": "题材甲", "members": ["旋极信息（300324）", "贵州茅台（600519）"]}]
    n = gate_shadow.annotate(themes, (pool, prof, ind, terms))
    assert n == 1
    assert themes[0]["members"] == ["旋极信息（300324）", "贵州茅台（600519）"]
    assert themes[0]["carry_tier"] == {
        "旋极信息（300324）": "benefit",
        "贵州茅台（600519）": "drop",
    }


def test_record_gate_shadow_also_writes_carry_tier(tmp_path, monkeypatch):
    ctx = _ctx()
    monkeypatch.setattr(gate_shadow, "build", lambda: ctx)
    out = tmp_path / "gate_shadow.jsonl"
    monkeypatch.setattr(gate_shadow, "OUT", out)
    theme = {"name": "题材甲", "members": ["旋极信息（300324）"]}
    HorizonOrchestrator._record_gate_shadow(_Stub(), [_Item([theme])])
    assert theme["carry_tier"] == {"旋极信息（300324）": "benefit"}
    assert out.exists()
