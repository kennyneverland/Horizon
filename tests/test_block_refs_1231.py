"""2026-12-30 夜：晚报三块引用（strength_trend/overseas/external_macro）落位与度量修正。

12-29 只在提示词里加了引用要求，12-30 首验 overseas 仍 0 命中；改法：模型把三句写进
输出 JSON 的 block_refs 字段，代码原样接在对应段落末尾（缺了模板句兜底、正文已引不重复）；
度量侧修三处：数字独立匹配、overseas 名称取指数名、macro value_hit 认 pct。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_block_refs_1231", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _inputs():
    return {
        "strength_trend": {
            "dates": ["2026-12-30"],
            "strengthening": [
                {"name": "证金持股", "pct": 1.63, "days": 4, "run": 3, "avg": 0.45, "gap": 1.18}
            ],
            "weakening": [
                {"name": "广东自贸区", "pct": -2.94, "days": 4, "run": -4, "avg": -1.73, "gap": -1.21}
            ],
        },
        "overseas": {
            "亚太": {"恒指": "+1.01%", "日经": "+0.50%"},
            "美股": {"道指": "-0.05%", "纳综": "-0.61%"},
            "今日期指目前涨跌（18:31）": {"纳指期": "+0.31%"},
        },
        "external_macro": {
            "as_of": "2026-12-30",
            "items": [
                {"name": "费城半导体", "pct": -1.94, "value": 9634.7968, "unit": "点"},
                {"name": "美债10年", "pct": 0.237, "value": 5.076, "unit": "%", "bp": 1.2},
            ],
            "missing": [],
        },
    }


def _read(p_sum="指数分化，宽度走弱。", p_out="基准率偏修复，明日看量能。"):
    return {
        "headline": "冰点分化",
        "sections": [
            {"h": "盘面总结", "p": p_sum},
            {"h": "趋势展望", "p": p_out},
        ],
        "risk": "",
        "watch": [],
    }


def test_prompt_requires_block_refs_contract(post_market):
    text = post_market.SUMMARY_PROMPT.format(
        rule=post_market.ROTATION_RULE, friday="", recent=""
    )
    assert "block_refs 的硬性要求" in text
    assert "block_refs.strength_trend" in text
    assert "block_refs.overseas" in text
    assert "block_refs.external_macro" in text
    assert '"block_refs": {' in text
    assert "由系统接在盘面总结末尾" in text
    assert "由系统接在趋势展望末尾" in text


def test_model_block_refs_appended_to_target_sections(post_market):
    read = _read()
    read["block_refs"] = {
        "strength_trend": "证金持股连续 3 天收正、今日高于区间均值 1.18 个百分点",
        "overseas": "亚太同日恒指 +1.01%，美股前夜纳综 -0.61%",
        "external_macro": "美债10年 +1.2bp",
    }
    out, trace = post_market._apply_block_refs(read, _inputs())
    secs = {s["h"]: s["p"] for s in out["sections"]}
    assert "证金持股连续 3 天收正" in secs["盘面总结"]
    assert secs["盘面总结"].startswith("指数分化")
    assert "恒指 +1.01%" in secs["趋势展望"]
    assert "美债10年 +1.2bp" in secs["趋势展望"]
    assert secs["趋势展望"].startswith("基准率偏修复")
    by_key = {r["key"]: r for r in trace}
    assert by_key["strength_trend"]["source"] == "model_field"
    assert by_key["overseas"]["source"] == "model_field"
    assert by_key["external_macro"]["source"] == "model_field"
    assert by_key["strength_trend"]["target"] == "盘面总结"
    assert by_key["overseas"]["target"] == "趋势展望"


def test_fallback_when_model_omits_block_refs(post_market):
    out, trace = post_market._apply_block_refs(_read(), _inputs())
    secs = {s["h"]: s["p"] for s in out["sections"]}
    # strength_trend 模板句：板块名 + 连续天数 + gap 原值
    assert "证金持股连续 3 天收正" in secs["盘面总结"]
    assert "1.18 个百分点" in secs["盘面总结"]
    assert "广东自贸区连续 4 天收跌" in secs["盘面总结"]
    # overseas 模板句：时点组 + 指数名 + 涨跌幅
    assert "亚太同日恒指 +1.01%" in secs["趋势展望"]
    assert "美股前夜道指 -0.05%" in secs["趋势展望"]
    assert "期指（发报时点）纳指期 +0.31%" in secs["趋势展望"]
    # external_macro 模板句：美债 bp + 费城半导体 value/pct
    assert "美债10年 +1.2bp" in secs["趋势展望"]
    assert "费城半导体 9634.80点（-1.94%）" in secs["趋势展望"]
    assert all(r["source"] == "fallback" for r in trace)


def test_skip_when_body_already_cites_block(post_market):
    read = _read(
        p_sum="指数分化。",
        p_out="明早看外盘：亚太同日恒指 +1.01%，其余待观察。",
    )
    out, trace = post_market._apply_block_refs(read, _inputs())
    secs = {s["h"]: s["p"] for s in out["sections"]}
    assert secs["趋势展望"].count("恒指") == 1
    by_key = {r["key"]: r for r in trace}
    assert by_key["overseas"]["source"] == "model_body"


def test_empty_blocks_are_not_appended(post_market):
    model_input = {"strength_trend": {"dates": [], "strengthening": [], "weakening": []},
                   "overseas": {}, "external_macro": {}}
    out, trace = post_market._apply_block_refs(_read(), model_input)
    secs = {s["h"]: s["p"] for s in out["sections"]}
    assert secs["盘面总结"] == "指数分化，宽度走弱。"
    assert secs["趋势展望"] == "基准率偏修复，明日看量能。"
    assert trace == []


def test_macro_hits_accepts_pct_and_rejects_substring_false_hit(post_market):
    body = "明早需关注外盘扰动，费城半导体前夜下跌1.94%，成交额1.25万亿。"
    hits = {
        h["name"]: h
        for h in post_market._macro_hits(body, _inputs()["external_macro"])
    }
    assert hits["费城半导体"]["named"] is True
    assert "1.94" in hits["费城半导体"]["value_hit"]
    # 1.2 只在「1.25万亿」里出现，不能算美债 bp 命中（旧子串口径会假命中）
    assert hits["美债10年"]["value_hit"] == []


def test_num_in_text_boundaries(post_market):
    assert post_market._num_in_text("1.2", "美债10年 +1.2bp") is True
    assert post_market._num_in_text("1.2", "成交额1.25万亿") is False
    assert post_market._num_in_text("-1.94", "下跌-1.94%") is True
    assert post_market._num_in_text("-1.94", "下跌1.94%") is False
    assert post_market._num_in_text("1.94", "下跌1.94%") is True


def test_input_coverage_overseas_names_use_index_names(post_market):
    model_input = {
        "overseas": {
            "亚太": {"恒指": "+1.01%", "日经": "+0.50%"},
            "美股": {"道指": "-0.05%"},
        }
    }
    rows = {r["key"]: r for r in post_market._input_coverage(model_input, "恒指 +1.01%")}
    r = rows["overseas"]
    assert r["names"] == 3  # 恒指/日经/道指，不再是涨跌幅字符串
    assert r["names_hit"] == 1
    assert r["numbers_hit"] >= 1
    assert r["ratio"] > 0
