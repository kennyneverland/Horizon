# -*- coding: utf-8 -*-
"""12-18 晚报审计 P1 修复：回验行情字段、方向词、回检模板、属性板块剔除（12-19）。"""
from __future__ import annotations

import scripts.lianban_extra as le
import scripts.post_market as pm
from scripts.post_market_page import _recap_html
from src.processing import prior_review


def test_split_then_else():
    assert pm._split_then_else("确认缩量反弹结束；否则重回强势") == ("确认缩量反弹结束", "重回强势")
    assert pm._split_then_else("若 A，则 B；否则则 C")[1] == "C"
    assert pm._split_then_else("确认资金退潮") == ("确认资金退潮", "")


def test_normalize_watch_review_dedupes_overall_and_splits_then():
    prior_watch = {
        "watch": [
            {"kind": "观察点", "if": "若成交额跌破1.3万亿", "then": "确认退潮；否则维持震荡"},
            {"kind": "风险", "if": "若连板高度降到3板", "then": "确认情绪退潮"},
            {"kind": "观察点", "if": "若机器人概念涨停家数回落", "then": "题材切换确认"},
        ]
    }
    overall = "第三方基准率偏空，不完全同意基准率的偏空倾向"
    review = [
        {"if": "若成交额跌破1.3万亿", "then": "确认退潮；否则维持震荡", "verdict": "成立", "evidence": "x",
         "kind": "观察点", "triggered": "触发", "conclusion": overall, "conclusion_verdict": "成立"},
        {"if": "若连板高度降到3板", "then": "确认情绪退潮", "verdict": "成立", "evidence": "y",
         "kind": "风险", "triggered": "未触发", "conclusion": overall, "conclusion_verdict": "成立"},
    ]
    out = pm._normalize_watch_review([dict(r) for r in review], prior_watch)
    # 重复的整体结论只留第一条，标为整体结论
    assert out[0]["kind"] == "整体结论" and out[0]["conclusion"] == overall
    # 第二条重复结论改成按 then 句切分：未触发 + 无否则分支 → 该观察点无独立结论
    assert out[1]["conclusion"] == pm._NO_INDEPENDENT_CONCLUSION
    # 模型没回检的第三条补一条「无法判定」，不静默丢
    assert out[2]["if"] == "若机器人概念涨停家数回落"
    assert out[2]["triggered"] == "无法判定"
    # 未触发取否则分支
    out2 = pm._normalize_watch_review(
        [{"if": "若成交额跌破1.3万亿", "then": "确认退潮；否则维持震荡", "verdict": "成立", "evidence": "x",
          "kind": "观察点", "triggered": "未触发", "conclusion": "", "conclusion_verdict": ""}],
        prior_watch,
    )
    assert out2[0]["conclusion"] == "维持震荡"


def test_recap_html_renders_overall_once():
    html = _recap_html(
        {
            "review": [
                {"if": "整体结论", "then": "", "verdict": "成立", "evidence": "",
                 "kind": "整体结论", "triggered": "", "conclusion": "偏空",
                 "conclusion_verdict": "成立", "conclusion_evidence": "昨日偏空判断今日兑现：退潮期24°"},
                {"if": "若成交额跌破1.3万亿", "then": "确认退潮", "verdict": "成立", "evidence": "收盘1.35万亿",
                 "kind": "观察点", "triggered": "触发", "conclusion": "确认退潮", "conclusion_verdict": "成立",
                 "conclusion_evidence": "成交额未回升"},
            ]
        }
    )
    assert html.count("整体结论") == 1
    assert "偏空判断今日兑现" in html
    assert "昨日条件：若成交额跌破1.3万亿，则 确认退潮" in html


def test_prior_review_requires_direction_word():
    item = {"theme": "机器人概念"}
    allowed = prior_review._number_set(item)
    base = {"theme": "机器人概念", "condition_status": "triggered", "conclusion_status": "not_occurred"}
    # 无方向词 → 拒
    ok, why = prior_review._validate(item, {**base, "review": "个股今日未晋级，风险提示暂未应验"}, allowed)
    assert ok is None and "方向词" in why
    # 偏空 + 未兑现 + not_occurred → 收
    ok, _ = prior_review._validate(item, {**base, "review": "偏空结论今日未兑现，板块未退潮"}, allowed)
    assert ok and ok["review"].startswith("偏空结论今日未兑现")
    # 方向词与判定矛盾 → 拒
    ok, why = prior_review._validate(
        item, {**base, "conclusion_status": "occurred", "review": "偏多结论今日未兑现"}, allowed
    )
    assert ok is None and "未兑现" in why
    # unknown 不强制方向词
    ok, _ = prior_review._validate(
        item, {"theme": "机器人概念", "condition_status": "unknown", "conclusion_status": "unknown",
               "review": "今日数据暂无法核对"}, allowed
    )
    assert ok


def test_build_input_fallback_does_not_infer_limit_up_from_member_ups():
    prior = {
        "checked_on": "2026-12-18",
        "source_date": "2026-12-17",
        "items": [
            {"theme": "机器人概念", "status": "hit", "signal": "兆威机电若无法晋级3板，则警惕退潮",
             "stock_pct": [{"name": "兆威机电", "pct": 9.98}], "member_ups": ["兆威机电"]}
        ],
    }
    doc = prior_review.build_input({}, prior)
    row = doc["items"][0]["stock_today"][0]
    assert row["limit_up"] is None
    assert row["boards"] is None
    assert row["amount_wan"] is None and row["vol_ratio"] is None


def _prev_ledger(member_ups):
    return {
        "date": "2026-12-17",
        "rule_version": 1,
        "model": {},
        "verify": {
            "checked_on": "2026-12-18",
            "verdicts": [
                {
                    "theme": "机器人概念", "bucket": "主线", "status": "hit", "hit": True,
                    "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "兆威机电", "role": "主攻"}],
                    "member_ups": member_ups,
                    "why": "进主线追踪（12 家涨停）",
                }
            ],
        },
    }


def test_prior_result_stock_today_uses_market_fields_not_member_ups(monkeypatch):
    prev = _prev_ledger(["兆威机电"])
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda d: prev)
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"兆威机电": "002786"})
    monkeypatch.setattr(pm, "_batch_pct", lambda codes, day: {"002786": 10.0})
    monkeypatch.setattr(pm, "_batch_quote_extras", lambda codes, day: {"002786": {"amount_wan": 12345.0, "vol_ratio": 1.8}})
    monkeypatch.setattr(pm.zt_pool, "normalize_rows", lambda rows: [{"name": "乙", "boards": 1}])
    res = pm._prior_result({"date": "2026-12-18"}, "2026-12-18")
    st = res["items"][0]["stock_today"][0]
    # 不在涨停池：不按 member_ups 推断涨停
    assert st["limit_up"] is False
    assert st["boards"] is None
    assert st["pct"] == 10.0
    assert st["amount_wan"] == 12345.0 and st["vol_ratio"] == 1.8


def test_prior_result_marks_quote_failure(monkeypatch, capsys):
    prev = _prev_ledger([])
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda d: prev)
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"兆威机电": "002786"})
    monkeypatch.setattr(pm, "_batch_pct", lambda codes, day: {})
    monkeypatch.setattr(pm, "_batch_quote_extras", lambda codes, day: {})
    monkeypatch.setattr(pm.zt_pool, "normalize_rows", lambda rows: [{"name": "兆威机电", "boards": 3}])
    res = pm._prior_result({"date": "2026-12-18"}, "2026-12-18")
    st = res["items"][0]["stock_today"][0]
    assert st["limit_up"] is True and st["boards"] == 3
    assert st["pct_note"] == "取数失败（已重试）"
    assert "个股行情取数失败（已重试）" in capsys.readouterr().err


def test_style_boards_extended_to_five_classes():
    for nm in ("高股息100", "高股息精选", "央企50", "破净股", "融资融券", "昨日涨停", "预盈预增", "QFII重仓"):
        assert le.board_flow_is_style(nm), nm
    assert not le.board_flow_is_style("机器人概念")
    assert pm._ACCOUNT_TAG_RE.match("高股息100") and pm._ACCOUNT_TAG_RE.match("央企50")
    assert pm._ACCOUNT_TAG_RE.match("破净股") and not pm._ACCOUNT_TAG_RE.match("半导体")
