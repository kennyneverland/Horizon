"""晚报融资余额的端到端守卫：面板里那一行要能走到 model input 的 breadth 里。

2026-11-28 的 A7 把「融资余额11-18」这种带 as-of 日期的整标签匹配改成了前缀匹配
（``lianban_extra._row_by_prefix``），但 ``post_market.py`` 里真正把面板值搬进
payload 的两行——``build_model_input`` 的 ``:1288`` 取值与 ``:1488/:1489`` 落字段——
此前没有任何测试碰到过：全仓没有 test_post_market*，CI 装包也只装依赖、不执行这两行，
所以这一格静默变 None 时没有任何东西会红。

这里从 ``extra.panel`` 一路走到 ``build_model_input`` 的返回值，锁住那条链路；
断言只取关键字段，不做整份输出快照。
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
    # 模块自己会把 scripts/ 与仓库根插进 sys.path（文件头两行 insert），
    # 所以这里只按路径加载，不依赖调用方的 cwd。
    spec = importlib.util.spec_from_file_location(
        "_post_market_margin_guard", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _payload(panel_rows):
    """最小 payload：只给 build_model_input 需读到的那几块，其余留空。"""
    return {
        "kpi": {"date": "2026-11-28", "_status": "final"},
        "matrix": {"day": {}, "lines": [], "dates": ["11-28"]},
        "extra": {"panel": panel_rows},
    }


def test_margin_balance_reaches_model_input(post_market):
    """源站标签带 as-of 日期时，值与原样标签下的附注都要落到 breadth。"""
    out = post_market.build_model_input(
        _payload([{"label": "融资余额11-19", "value": "1.87万亿", "sub": "较前值+0.02"}])
    )
    assert out["breadth"]["margin_balance"] == "1.87万亿"
    assert out["breadth"]["margin_change"] == "较前值+0.02"


def test_margin_label_date_rollover_still_matches(post_market):
    """日期滚到第二天（11-19 → 11-20）仍然命中；整标签匹配会在这里丢行。"""
    out = post_market.build_model_input(
        _payload([{"label": "融资余额11-20", "value": "1.88万亿", "sub": "较前值+0.01"}])
    )
    assert out["breadth"]["margin_balance"] == "1.88万亿"


def test_margin_label_with_space_still_matches(post_market):
    """``_panel_map`` 会去掉标签里的空格，带空格的源标签不该因此取空。"""
    out = post_market.build_model_input(
        _payload([{"label": "融资余额 11-19", "value": "1.87万亿", "sub": ""}])
    )
    assert out["breadth"]["margin_balance"] == "1.87万亿"


def test_missing_margin_row_is_none_not_crash(post_market):
    """源站整行没给时不抛异常，两个字段留空——晚报其余部分照常出。"""
    out = post_market.build_model_input(
        _payload([{"label": "两市成交", "value": "1.9万亿", "sub": "较前值+1000亿"}])
    )
    assert out["breadth"]["margin_balance"] is None
    assert out["breadth"]["margin_change"] is None


# ---------------------------------------------------------------------------
# 明日风险：模型写的那一段要先过数字校验，宁可整节不印，也不印输入里没有的数字。
# ---------------------------------------------------------------------------


def test_risk_text_keeps_numbers_that_exist_in_the_input(post_market):
    """正文数字都能在当日输入里找到时，原文照出。"""
    payload = {"kpi": {"limit_up": 352, "lianban": 15}}
    text = "今日涨停 352 家、连板 15 家；明日若连板回不到 15 家，情绪就转弱。"
    assert post_market._risk_text(payload, {"risk": text}) == text


def test_risk_text_drops_the_section_on_an_invented_number(post_market):
    """18 不在输入里——整节丢掉，不留给读者一个查不到的数。"""
    payload = {"kpi": {"limit_up": 352}}
    text = "今日涨停 352 家；明日若连板回不到 18 家，情绪就会转弱。"
    assert post_market._risk_text(payload, {"risk": text}) == ""


def test_risk_text_is_empty_without_model_output(post_market):
    """没有这一段、或只有空白，都不出这一节。"""
    assert post_market._risk_text({"kpi": {}}, {}) == ""
    assert post_market._risk_text({"kpi": {}}, {"risk": "   "}) == ""


def test_risk_text_truncates_on_a_sentence_boundary(post_market):
    """超长截断要落在句号上，不能把一句话切成半截。"""
    payload = {"kpi": {"limit_up": 352}}
    text = "今日涨停 352 家。" + "这句用来撑长度。" * 40
    out = post_market._risk_text(payload, {"risk": text})
    assert 0 < len(out) <= 220
    assert out.endswith("。")


# ---------------------------------------------------------------------------
# 外部因子：发报时点还在走的那几个数（10Y／美元／离岸人民币／金铜油／费半）。
# 2026-12-11 用户裁定：不改版面、不加板块，只作次日推演的参考输入喂给模型。
# 所以这里锁三件事——数值原样搬、缺项换成中文名、没取到时是空对象。
# ---------------------------------------------------------------------------


def test_external_macro_reaches_model_input_in_order(post_market):
    """有数时按固定顺序搬，10Y 的 bp 单独带上（收益率不按百分比讲）。"""
    payload = _payload([])
    payload["macro"] = {
        "as_of": "2026-12-11",
        "items": [
            {"name": "费城半导体", "value": 5123.4, "pct": 1.23, "unit": "点",
             "time": "05:00:00", "date": "2026-12-11"},
            {"name": "美债10年", "value": 4.891, "pct": -0.77, "unit": "%",
             "bp": -3.8, "time": "16:20", "date": "2026-12-10"},
            {"name": "美元指数", "value": 98.42, "pct": -0.21, "unit": "",
             "time": "06:00:00", "date": "2026-12-11"},
        ],
        "missing": ["gold", "copper", "oil", "usdcnh"],
        "missing_names": ["纽约黄金", "伦铜", "纽约原油", "离岸人民币"],
    }
    out = post_market.build_model_input(payload)["external_macro"]
    assert out["as_of"] == "2026-12-11"
    assert [x["name"] for x in out["items"]] == ["费城半导体", "美债10年", "美元指数"]
    assert out["items"][1]["bp"] == -3.8
    # 空单位不写：写成 "" 会让模型读成「无量纲的百分比」。
    assert "unit" not in out["items"][2]
    # 缺项给中文名，模型才能写「未取到纽约黄金」而不是自己补一个数。
    assert out["missing"] == ["纽约黄金", "伦铜", "纽约原油", "离岸人民币"]


def test_external_macro_is_empty_object_when_not_fetched(post_market):
    """没取到时是空对象，不是 None、也不是缺键——prompt 按「空」判断这期别提。"""
    out = post_market.build_model_input(_payload([]))["external_macro"]
    assert out == {}


def test_external_macro_drops_rows_without_pct(post_market):
    """半条（有价无涨跌幅）不许进：pct 是唯一判断「取到没有」的口径。"""
    payload = _payload([])
    payload["macro"] = {
        "as_of": "",
        "items": [{"name": "伦铜", "value": 9000, "pct": None}],
        "missing": ["copper"],
        "missing_names": ["伦铜"],
    }
    assert post_market.build_model_input(payload)["external_macro"] == {}


def test_prompt_states_macro_is_reference_only(post_market):
    """prompt 里必须写明这组数只是参考、不许当涨跌原因，否则模型会拿它编因果。"""
    text = post_market.SUMMARY_PROMPT.format(
        rule=post_market.ROTATION_RULE, friday="", recent=""
    )
    assert "external_macro 是发报时点" in text
    assert "只作趋势展望的参考输入" in text
    assert "不许拿它解释今天 A 股的涨跌" in text


def test_prompt_requires_citing_the_three_silent_blocks(post_market):
    """2026-12-29：AI trace 三块 0 命中（strength_trend/overseas/external_macro）→ 加引用约束。

    2026-12-30：首验仍近乎全静默（overseas 0 命中）→ 引用改为输出 JSON 的 block_refs 必填字段，
    由代码接在段落末尾；这里锁字段契约与「硬性要求」段。
    """
    text = post_market.SUMMARY_PROMPT.format(
        rule=post_market.ROTATION_RULE, friday="", recent=""
    )
    assert "overseas 是外盘快照" in text
    assert "strength_trend 非空时" in text
    assert "external_macro 非空时" in text
    assert "block_refs 的硬性要求" in text
    assert "block_refs.strength_trend" in text
    assert "block_refs.overseas" in text
    assert "block_refs.external_macro" in text
    assert '"block_refs": {' in text
    assert "趋势展望里至少点名" not in text
    assert "用不用、写不写、写进哪一段，你自己判断" not in text


# ---------------------------------------------------------------------------
# 核对底稿：模型用没用这组数，事后要能查。只存事实（输入、四段、命中），
# 不参与取舍；落盘失败也不能挡出报。
# ---------------------------------------------------------------------------


def test_ai_trace_records_input_and_body(tmp_path, post_market, monkeypatch):
    """底稿里输入与四段都在，命中按「名称」「数值」分开记。"""
    monkeypatch.setattr(post_market, "_AI_TRACE_DIR", (str(tmp_path / "data" / "ai_trace"),))
    payload = _payload([])
    payload["kpi"]["date"] = "2026-12-11"
    payload["macro"] = {
        "as_of": "2026-12-11",
        "items": [
            {"name": "美债10年", "value": 4.873, "pct": -1.14, "unit": "%", "bp": -5.6},
            {"name": "纽约黄金", "value": 3671.592, "pct": -1.98, "unit": "美元/盎司"},
        ],
        "missing": [],
        "missing_names": [],
    }
    read = {
        "headline": "缩量修复",
        "sections": [
            {"h": "趋势展望", "p": "美债10年收益率 4.87%，较前值下行 5.6 个基点，明早看它能否守住。"},
            {"h": "盘面总结", "p": "指数普跌，成交额较前一日下降 6.3%。"},
        ],
        "risk": "",
        "watch": [],
    }
    post_market._save_ai_trace(payload, read)

    doc = json.loads(
        (tmp_path / "data" / "ai_trace" / "2026-12-11.json").read_text(encoding="utf-8")
    )
    assert doc["external_macro"]["as_of"] == "2026-12-11"
    assert [s["h"] for s in doc["sections"]] == ["趋势展望", "盘面总结"]
    hits = {h["name"]: h for h in doc["macro_hits"]}
    # 4.873 被写成 4.87，两位小数与 bp 都要认出来。
    assert hits["美债10年"]["named"] is True
    assert "4.87" in hits["美债10年"]["value_hit"]
    assert "5.6" in hits["美债10年"]["value_hit"]
    # 黄金只在输入里、正文没提：两列都空，不能算「用了」。
    assert hits["纽约黄金"]["named"] is False
    assert hits["纽约黄金"]["value_hit"] == []


def test_ai_trace_without_read_writes_nothing(tmp_path, post_market, monkeypatch):
    """没有 read（--no-llm）时不落盘，避免留一份空底稿误导核对。"""
    monkeypatch.setattr(post_market, "_AI_TRACE_DIR", (str(tmp_path / "data" / "ai_trace"),))
    payload = _payload([])
    payload["kpi"]["date"] = "2026-12-11"
    post_market._save_ai_trace(payload, {})
    assert not (tmp_path / "data" / "ai_trace").exists()

# ---------------------------------------------------------------------------
# 块级覆盖：整份模型输入都要能回答「这块被用了吗」。
# 某块长期 0 命中就是白喂，得能在优化时看见，而不是靠人逐期翻正文。
# ---------------------------------------------------------------------------


def test_input_coverage_flags_silent_blocks(post_market):
    """被引用的块命中率高、没人理的块 0 命中，且按命中率升序排。"""
    model_input = {
        "breadth": {"limit_up": 352, "up_ratio_pct": 18.7, "lianban": 15},
        "lhb": {"items": [{"name": "某票", "net": 12345}]},
    }
    body = "涨停 352 家，涨跌比 18.7%，连板 15 家。"
    rows = {r["key"]: r for r in post_market._input_coverage(model_input, body)}
    # 三个数都在正文里：352、18.7、15（15 是两位整数，不算数字指纹，所以是 2/2）。
    assert rows["breadth"]["numbers_hit"] == rows["breadth"]["numbers"] == 2
    assert rows["breadth"]["names"] == 0  # 这块没有字符串值，退回数字口径
    # lhb 的名称是「某票」，正文没提——名称优先，直接判 0 命中。
    assert rows["lhb"]["names_hit"] == 0 and rows["lhb"]["ratio"] == 0
    # 升序：0 命中的排最前，直接就是这一期最被忽略的块。
    assert post_market._input_coverage(model_input, body)[0]["key"] == "lhb"


def test_fingerprints_skip_short_integers(post_market):
    """一位两位整数满地都是，拿它比对等于必然命中，必须排除。"""
    assert post_market._fingerprints('{"a": 1, "b": 15, "c": 352, "d": 18.7}') == ["352", "18.7"]


def test_ai_trace_keeps_the_whole_model_input(tmp_path, post_market, monkeypatch):
    """底稿要存整份输入：没有它，覆盖率对不上号，也没法复盘当时看到了什么。"""
    monkeypatch.setattr(post_market, "_AI_TRACE_DIR", (str(tmp_path / "trace"),))
    payload = _payload([])
    payload["kpi"]["date"] = "2026-12-11"
    model_input = {
        "date": "2026-12-11",
        "breadth": {"limit_up": 352, "up_ratio_pct": 18.7},
        "catalysts": [],
    }
    read = {"sections": [{"h": "盘面总结", "p": "涨停 352 家，涨跌比 18.7%。"}], "risk": "", "watch": []}
    post_market._save_ai_trace(payload, read, model_input)

    doc = json.loads((tmp_path / "trace" / "2026-12-11.json").read_text(encoding="utf-8"))
    assert doc["model_input"] == model_input
    assert doc["input_bytes"] > 0
    rows = {r["key"]: r for r in doc["input_coverage"]}
    assert rows["breadth"]["numbers_hit"] == 2
    assert rows["catalysts"]["numbers"] == 0  # 空块没有指纹，记 None 不是 0%
    assert rows["catalysts"]["ratio"] is None


def test_ths_flows_skips_when_primary_flows_present(post_market):
    payload = {"extra": {"flows": {"主力净流入": [{"name": "原有"}]}}, "errors": []}

    def _fetch():
        raise AssertionError("主源 flows 已存在时不应调用同花顺兜底")

    assert post_market._resolve_ths_flows(payload, fetch=_fetch) is False
    assert payload["extra"]["flows"] == {"主力净流入": [{"name": "原有"}]}
    assert "flows_source" not in payload["extra"]
    assert payload["errors"] == []


def test_ths_flows_fallback_writes_rows_and_source(post_market):
    payload = {"extra": {}, "errors": []}
    mf = {
        "industry": {
            "半导体": {"net": 3.5, "pct": 1.2},
            "银行": {"net": -2.0, "pct": -0.5},
            "无效": {"net": "3.0", "pct": 9.9},
        },
        "concept": {"算力": {"net": 1.0, "pct": 0.3}},
    }
    assert post_market._resolve_ths_flows(payload, fetch=lambda: mf) is True
    assert payload["extra"]["flows_source"] == "ths"
    flows = payload["extra"]["flows"]
    assert flows["主力净流入（同花顺）"] == [
        {"name": "半导体", "amount": "+3.50 亿", "pct": "+1.20%", "net_raw": 3.5}
    ]
    assert flows["主力净流出（同花顺）"] == [
        {"name": "银行", "amount": "-2.00 亿", "pct": "-0.50%", "net_raw": -2.0}
    ]
    assert payload["errors"] == []


def test_ths_flows_falls_back_to_concept_when_industry_empty(post_market):
    payload = {"extra": {}, "errors": []}
    mf = {"industry": {}, "concept": {"算力": {"net": 1.0, "pct": 0.3}}}
    assert post_market._resolve_ths_flows(payload, fetch=lambda: mf) is True
    flows = payload["extra"]["flows"]
    assert flows["主力净流入（同花顺）"][0]["name"] == "算力"
    assert flows["主力净流出（同花顺）"] == []


def test_ths_flows_empty_rows_records_error(post_market):
    payload = {"extra": {}, "errors": []}
    assert post_market._resolve_ths_flows(payload, fetch=lambda: {"industry": {}, "concept": {}}) is False
    assert payload["errors"] == ["ths flow: 同花顺凭证板块主力净额不可用，资金面块不出"]
    assert "flows" not in payload["extra"]
    assert "flows_source" not in payload["extra"]


def test_ths_flows_exception_records_error(post_market):
    payload = {"extra": {}, "errors": []}

    def _boom():
        raise RuntimeError("boom")

    assert post_market._resolve_ths_flows(payload, fetch=_boom) is False
    assert payload["errors"] == ["ths flow: boom"]
    assert "flows" not in payload["extra"]
    assert "flows_source" not in payload["extra"]
