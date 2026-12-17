# -*- coding: utf-8 -*-
"""2026-12-17 第三方审计：回验、回检、首板标注、资金榜、主线强度、监管异动。"""
from __future__ import annotations

import json

import scripts.lianban_extra as le
import scripts.post_market as pm
from scripts.post_market_page import (
    _focus_html,
    _prior_result_html,
    _recap_html,
    _regulatory_html,
    _renqi_html,
)
from src.processing import focus_ledger


def _ledger_entry():
    return {
        "date": "2026-12-16",
        "rule_version": 1,
        "model": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "兆威机电", "role": "主攻"}],
                    "shown": True,
                }
            ],
            "活跃": [
                {
                    "theme": "Web3.0",
                    "signal": "二六三（首板）若高开秒板，则数字经济分支走强。",
                    "stocks": [{"name": "二六三", "role": ""}],
                    "shown": True,
                }
            ],
            "潜伏": [
                {
                    "theme": "减速器",
                    "signal": "旭升集团（未在涨停池）若放量站上20日线，则启动迹象明确。",
                    "stocks": [{"name": "旭升集团", "role": ""}],
                    "shown": True,
                }
            ],
        },
        "verify": None,
    }


def test_verify_uses_normalized_zt_pool_and_two_layers(monkeypatch, tmp_path):
    monkeypatch.setattr(focus_ledger, "_DIR", tmp_path)
    focus_ledger._upsert(_ledger_entry())
    payload = {
        "em_zt": [
            {"c": "002467", "n": "二六三", "lbc": 2},
            {"c": "603728", "n": "鸣志电器", "lbc": 2},
            {"c": "000678", "n": "襄阳轴承", "lbc": 1},
        ],
        "matrix": {"lines": [{"line": "机器人", "today": 12}]},
        "extra": {"theme_members": []},
        "concepts": {
            "002467": {"themes": ["Web3.0"]},
            "603728": {"themes": ["减速器"]},
            "000678": {"themes": ["减速器"]},
        },
    }
    focus_ledger.verify(payload, "2026-12-17")
    row = json.loads((tmp_path / "2026-12.jsonl").read_text(encoding="utf-8").splitlines()[0])
    verdicts = {v["theme"]: v for v in row["verify"]["verdicts"]}
    robot = verdicts["机器人概念"]
    assert robot["theme_hit"] is True and robot["stock_hit"] is False
    assert robot["theme_zt_count"] == 12
    assert robot["layer"] == "部分兑现（题材兑现，个股未兑现）"
    web = verdicts["Web3.0"]
    assert web["hit"] is True and web["stock_hit"] is True
    assert web["theme_zt_count"] == 1
    assert web["layer"] == "个股兑现"
    assert "二六三" in web["why"]
    red = verdicts["减速器"]
    assert red["hit"] is True and red["stock_hit"] is False
    assert red["theme_hit"] is True and red["theme_zt_count"] == 2
    assert set(red["theme_zt_names"]) == {"鸣志电器", "襄阳轴承"}
    assert red["layer"] == "部分兑现（题材兑现，个股未兑现）"


def test_prior_watch_reads_previous_body_not_stale_json(monkeypatch):
    monkeypatch.setattr(
        pm.next_day,
        "load",
        lambda day: {
            "_source_date": "2026-12-16",
            "watch": [{"if": "若明日成交额维持在1.6万亿以上且涨跌比高于50%", "then": "则确认增量资金入场"}],
        },
    )
    monkeypatch.setattr(pm.next_day, "opening_snapshot", lambda day: None)
    out = pm._prior_watch_input({"kpi": {}}, "2026-12-17")
    assert out["watch_source"] == "正文"
    assert any("1.5万亿" in w["if"] for w in out["watch"])
    assert any("1.6万亿" in w["if"] for w in out["watch"]) is False
    assert any("趋势展望" == c["section"] for c in out["conclusions"])
    assert any("修复力度可能有限" in c["text"] for c in out["conclusions"])


def test_reconcile_watch_keeps_json_and_body_same_source():
    sections = [
        {
            "h": "趋势展望",
            "p": "基准率偏空，但量能处低位。观察点一：若明日成交额回升至1.45万亿以上，则修复延续；若低于1.30万亿，则重回弱势震荡。",
        }
    ]
    stale = [{"kind": "观察点", "if": "若明日成交额维持在1.6万亿以上", "then": "则确认增量资金入场", "metric": "成交额"}]
    out = pm._reconcile_watch(sections, "", stale)
    assert [w["if"] for w in out] == ["若明日成交额回升至1.45万亿以上", "若低于1.30万亿"]
    assert out[0]["metric"] == "成交额"


def test_recap_renders_condition_and_conclusion_separately():
    html = _recap_html(
        {
            "review": [
                {
                    "if": "若明日成交额突破1.5万亿且涨跌比回升至40%以上",
                    "then": "则确认情绪触底反弹",
                    "triggered": "未触发",
                    "evidence": "收盘1.35万亿未达，涨跌比51.0%达标",
                    "conclusion": "同意冰点期次日转修复概率90.9%，但修复力度可能有限",
                    "conclusion_verdict": "成立",
                    "conclusion_evidence": "涨停32→48、跌停25→8",
                }
            ]
        }
    )
    assert "昨日条件" in html and "未触发" in html
    assert "昨日结论" in html and "成立" in html
    assert "未成立" not in html


def test_prior_result_html_layers_never_say_all_when_partial():
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-16",
                "checked_on": "2026-12-17",
                "total": 3,
                "hit": 3,
                "layers": {
                    "个股兑现": 1,
                    "部分兑现（题材兑现，个股未兑现）": 2,
                },
                "items": [
                    {
                        "theme": "机器人概念",
                        "status": "hit",
                        "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
                        "why": "题材当日 12 家涨停（鸣志电器、襄阳轴承）",
                        "layer": "部分兑现（题材兑现，个股未兑现）",
                        "member_ups": [],
                        "theme_zt_count": 12,
                        "stock_pct": [{"name": "兆威机电", "pct": -0.79}],
                        "signal_eval": {"subject": "兆威机电", "subject_pct": -0.79, "checks": [], "condition_met": False},
                    },
                    {
                        "theme": "Web3.0",
                        "status": "hit",
                        "signal": "二六三（首板）若高开秒板，则数字经济分支走强。",
                        "why": "推荐成员涨停：二六三",
                        "layer": "个股兑现",
                        "member_ups": ["二六三"],
                        "theme_zt_count": 1,
                        "stock_pct": [{"name": "二六三", "pct": 10.04}],
                        "signal_eval": {"subject": "二六三", "subject_pct": 10.04, "checks": [], "condition_met": None},
                    },
                ],
                "miss": [],
                "no_sample": [],
            }
        }
    )
    assert "全部兑现" not in html
    assert "部分兑现（题材兑现，个股未兑现）" in html
    assert "个股兑现" in html
    assert "二六三" in html


def test_normalize_board_tags_only_trusts_zt_pool():
    payload = {
        "em_zt": [
            {"c": "603032", "n": "百利电气", "lbc": 1},
            {"c": "300638", "n": "广和通", "lbc": 1},
            {"c": "002467", "n": "二六三", "lbc": 2},
        ]
    }
    read = {
        "focus": {
            "活跃": [
                {
                    "theme": "AI应用",
                    "signal": "诺禾致源（首板）若AI医疗板块放量走强，则基因测序方向跟随。",
                    "stocks": [
                        {"name": "诺禾致源", "tag": "首板 · 基因测序", "note": ""},
                        {"name": "广和通", "tag": "首板 · 机器视觉", "note": ""},
                    ],
                },
                {
                    "theme": "核电",
                    "signal": "百利电气（首板）（首板）若板块持续发酵，则关注核聚变设备。",
                    "stocks": [{"name": "百利电气", "tag": "首板 · 首板 · 核电", "note": ""}],
                },
            ],
            "外溢": [
                {
                    "theme": "数据安全",
                    "signal": "",
                    "stocks": [{"name": "盛邦安全", "tag": "首板 · 数据安全", "note": ""}],
                },
                {
                    "theme": "Web3.0",
                    "signal": "",
                    "stocks": [{"name": "二六三", "tag": "首板 · 虚拟数字人", "note": ""}],
                },
            ],
        },
        "sections": [{"h": "盘面总结", "p": "诺禾致源（首板）大涨，盛邦安全（首板）走强。"}],
    }
    pm._normalize_board_tags(payload, read)
    stocks = {
        st["name"]: st
        for rows in read["focus"].values()
        for item in rows
        for st in item["stocks"]
    }
    assert stocks["诺禾致源"]["tag"] == "基因测序"
    assert "首板" not in read["focus"]["活跃"][0]["signal"]
    assert stocks["盛邦安全"]["tag"] == "数据安全"
    assert stocks["百利电气"]["tag"] == "首板 · 核电"
    assert "（首板）（首板）" not in read["focus"]["活跃"][1]["signal"]
    assert stocks["二六三"]["tag"] == "2连板 · 虚拟数字人"
    assert stocks["广和通"]["tag"] == "首板 · 机器视觉"
    assert "诺禾致源（首板）" not in read["sections"][0]["p"]


def test_renqi_keeps_source_window_board_tag_and_definition():
    """P1-8：人气榜「N天M板」与涨停池当日连板数是两个口径，并存并写明定义。"""
    payload = {
        "em_zt": [{"c": "002268", "n": "电科网安", "lbc": 1}],
        "renqi": {
            "rows": [
                {
                    "rank": 1,
                    "name": "电科网安",
                    "pct": "+10.01%",
                    "code": "002268",
                    "ths": 1,
                    "em": 1,
                    "tag": "11天6板",
                    "streak": 1,
                }
            ]
        },
    }
    read = {
        "focus": {
            "外溢": [
                {
                    "theme": "数据安全",
                    "stocks": [{"name": "电科网安", "tag": "11天6板 · 数据安全", "note": ""}],
                }
            ]
        }
    }
    pm._normalize_board_tags(payload, read)
    assert read["focus"]["外溢"][0]["stocks"][0]["tag"] == "首板 · 数据安全"
    assert payload["renqi"]["rows"][0]["tag"] == "11天6板"
    html = _renqi_html(payload)
    assert "11天6板" in html
    assert "近 N 个交易日内涨停 M 次（非连续板数）" in html


def test_strength_shows_missing_line_and_regulatory_definition():
    payload = {
        "extra": {
            "strength_em": [{"name": "机器人", "pct": "+0.70%", "value": 0.7}],
            "strength_meta": {"src": "同花顺全量", "pool": 387, "total": 9, "hit": 8},
            "strength_missing": [{"name": "端侧AI", "pct": "—", "missing": True}],
        }
    }
    html = le._strength_html(payload)
    assert "端侧AI" in html
    assert "缺：端侧AI" in html
    assert "—" in html
    reg = _regulatory_html(
        {"regulatory": {"items": [{"name": "地铁设计", "code": "003013"}, {"name": "ST华谊", "code": "300027", "boards": 1}]}}
    )
    assert "地铁设计" in reg and "—" in reg
    assert "今年 X 板＝今年以来累计涨停次数" in reg


def _pane_row(rank, code, name, gain60, from_high60):
    return (
        f'<tr><td>{rank}</td>'
        f'<td><span data-stk="{code}" data-nm="{name}"></span>'
        f'<i class="bkt">减速器</i><i class="mlt">结构</i></td>'
        f'<td>x</td><td>+1%</td><td>+2%</td><td>+3%</td>'
        f'<td>{gain60}</td><td>{from_high60}</td><td>+1%</td><td>1.1</td></tr>'
    )


def test_prefilter_xushi_only_drops_gain60_above_30():
    rows = ''.join(
        [
            _pane_row(1, "603166", "福达股份", "+23.9%", "+0.0%"),
            _pane_row(2, "301279", "金道科技", "+13.2%", "+0.0%"),
            _pane_row(3, "002011", "盾安环境", "+0.9%", "-11.7%"),
            _pane_row(4, "000001", "边界五", "+10.0%", "-5.0%"),
            _pane_row(5, "000002", "差一点", "+10.0%", "-4.9%"),
            _pane_row(6, "000003", "涨幅过高", "+30.1%", "-20.0%"),
        ]
    )
    page = (
        '<div class="ppane" data-p="1" data-tpl="优选蓄势" data-total="6">'
        '<div class="pwhy">蓄势说明</div><table>' + rows + '</table></div>'
    )
    out = pm.parse_filter(page)
    names = [r["name"] for r in out["优选蓄势"]["rows"]]
    assert names == ["福达股份", "金道科技", "盾安环境", "边界五", "差一点"]


def test_pullback_does_not_filter_on_from_high(monkeypatch):
    pool = {"机器人": {"members": [
        {"code": "603166", "name": "福达股份"},
        {"code": "301279", "name": "金道科技"},
        {"code": "000003", "name": "涨幅过高"},
    ]}}
    kline = {
        "603166": {"from_high": "+0.0%", "gain60": "+23.9%", "today": "+1.0%"},
        "301279": {"from_high": "-4.9%", "gain60": "+13.2%", "today": "+2.0%"},
        "000003": {"from_high": "-20.0%", "gain60": "+30.1%", "today": "+1.0%"},
    }
    monkeypatch.setattr(pm, "_load_theme_pool", lambda: pool)
    monkeypatch.setattr(pm, "_kline_60_with_retry", lambda code: (kline[code], "ok"))
    payload = {"matrix": {"day": {"lines": [{"name": "机器人"}]}, "dates": []}, "em_zt": []}
    out = pm._pullback_candidates(payload)
    names = [r["name"] for r in out["机器人"]]
    assert names == ["福达股份", "金道科技"]


def test_prior_focus_input_reads_previous_xushi():
    out = pm._prior_focus_input("2026-12-17")
    assert out["source_date"] == "2026-12-16"
    assert "减速器" in out["xushi_themes"]
    assert "机器人概念" in out["mainline_pullback_themes"]
    assert "物理AI" in out["mainline_pullback_themes"]


def test_parse_read_preserves_focus_reason_and_page_renders_it():
    text = (
        '{"poem":"","poem_from":"","poem_year":"","poem_by":"",'
        '"headline":"","risk":"","sections":[{"h":"盘面总结","p":"x"}],'
        '"watch":[],"review":[],"watchlist":[],"dissent":{"checks":[],"summary":""},'
        '"focus":{"潜伏":[{"theme":"减速器",'
        '"signal":"福达股份（未在涨停池）若放量站上前期平台，则启动。",'
        '"reason":"较上期距高点从 -2.1% 扩大到 -8.5%，位置更低",'
        '"stocks":[{"name":"福达股份","tag":"未在涨停池","note":""}]}]}}'
    )
    read = pm._parse_read(text)
    item = read["focus"]["潜伏"][0]
    assert item["reason"] == "较上期距高点从 -2.1% 扩大到 -8.5%，位置更低"
    html = _focus_html(read["focus"], {}, {}, {})
    assert "连续入选理由" in html
    assert "位置更低" in html


def test_mainline_pullback_reason_parsed_and_rendered_in_pullback_block():
    text = (
        '{"poem":"","poem_from":"","poem_year":"","poem_by":"",'
        '"headline":"","risk":"","sections":[{"h":"盘面总结","p":"x"}],'
        '"watch":[],"review":[],"watchlist":[],"dissent":{"checks":[],"summary":""},'
        '"focus":{"主线":[{"theme":"机器人概念",'
        '"signal":"鸣志电器（2连板）若无法晋级3板，则需警惕板块退潮风险。",'
        '"reason":"较上期补涨票景业智能距高点从 -8.7% 收窄至 -7.5%",'
        '"stocks":[{"name":"鸣志电器","role":"主攻","tag":"2连板","note":""},'
        '{"name":"景业智能","role":"补涨","tag":"补涨","note":""}]}]}}'
    )
    read = pm._parse_read(text)
    item = read["focus"]["主线"][0]
    assert item["reason"] == "较上期补涨票景业智能距高点从 -8.7% 收窄至 -7.5%"
    html = _focus_html(read["focus"], {}, {}, {})
    # 理由只挂在主线低位补涨独立块，不重复出现在明日关注·主线。
    assert html.count("连续入选理由") == 1
    assert "主线低位补涨" in html and "收窄至 -7.5%" in html


def test_check_repeat_reasons_logs_missing_mainline_pullback(capsys):
    read = {"focus": {"主线": [{"theme": "机器人概念", "reason": "", "stocks": [{"name": "景业智能", "role": "补涨"}]}]}}
    pm._check_repeat_reasons("2026-12-17", read)
    err = capsys.readouterr().err
    assert "主线低位补涨连续入选但未写理由：机器人概念" in err


def test_prompt_enforces_signal_theme_and_mainline_tag_scope():
    """P1-7/P1-17：signal 不跨题材，主线票 tag 子题材须与主线相关。"""
    prompt = pm.SUMMARY_PROMPT
    assert "不得跨题材套用" in prompt
    assert "只能是本条 theme" in prompt
    assert "子题材必须与所属主线相关" in prompt
    assert "不写无关行业标签" in prompt
