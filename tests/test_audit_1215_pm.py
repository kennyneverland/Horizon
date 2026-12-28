# -*- coding: utf-8 -*-
"""2026-12-15 晚报内容质量审计（第三方）回归测试。

覆盖 P0-1（台账只记页面展示的推荐）、P0-2（标题与宽度同向）、
P1-3（昨日值取上期冻结数）、P1-4（池未收录涨停只作附注）、
P1-5/P1-6（已涨停票的板数与 note 时点）、P1-7/P2-12（隔日回验早报名单与漏报）、
P1-8（补涨不进兑现分母）、P2-11（共振计数自洽）。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import scripts.post_market_page as page  # noqa: E402
from scripts.post_market_page import (  # noqa: E402
    _focus_html,
    _prior_result_html,
    _resonance_html,
    _theme_meta,
)


@pytest.fixture(scope="module")
def pm():
    spec = importlib.util.spec_from_file_location("_pm_audit_1215", ROOT / "scripts" / "post_market.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()

def ledger(tmp_path, monkeypatch):
    import src.processing.focus_ledger as fl

    monkeypatch.setattr(fl, "_DIR", tmp_path)
    return fl


# ------------------------------------------------------------ P1-4 家数


def test_theme_meta_bonus_is_separate_from_count():
    payload = {
        "matrix": {"day": {"lines": [{"name": "机器人概念", "count": 13, "leader": "甲"}]}},
        "focus_limit_bonus": {"机器人概念": 1},
    }
    meta = _theme_meta(payload)
    assert meta["机器人概念"]["count"] == 13
    assert meta["机器人概念"]["bonus"] == 1


def test_focus_chip_prints_bonus_as_extra_tag():
    focus = {
        "主线": [
            {
                "theme": "机器人概念",
                "signal": "",
                "stocks": [{"name": "甲", "role": "主攻", "tag": "4连板"}],
            }
        ]
    }
    meta = {"机器人概念": {"count": 13, "bonus": 1, "leader": "甲"}}
    html = _focus_html(focus, meta, {}, {}, {})
    assert "13 家涨停" in html
    assert "另有 1 只涨停（池未收录）" in html
    assert "14 家涨停" not in html


# ------------------------------------------------------------ P2-11 共振计数


def _res_row(**kw):
    base = {
        "name": "题材",
        "caliber": "industry",
        "days": 3,
        "latest_limit_up": 5,
        "latest_share_pct": 10.0,
        "latest_share_comparable": True,
        "latest_board_pct_rel": 0.02,
        "news_count": 1,
        "news": [{"title": "标题", "url": "https://example.com/a"}],
    }
    base.update(kw)
    return base


def test_resonance_breakdown_sums_within_streak_total():
    payload = {
        "resonance": {
            "news_available": True,
            "news_days": 7,
            "news_total": 100,
            "market_total": 88,
            "resonated": [_res_row(name="共振一")],
            "strong_only": [
                {"name": "反向", "news_conflict": True, "latest_limit_up": 3},
                {"name": "无新闻", "latest_limit_up": 3},
                {"name": "有报道", "news_related": [{"title": "相关"}], "latest_limit_up": 3},
            ],
            "counts": {"streaks": 5, "resonated": 1, "strong_only": 3, "dropped_by_flow": 1},
        }
    }
    html = _resonance_html(payload)
    assert (
        "今日捕捉到 1 个题材与新闻共振的迹象：共振一。"
        "仅盘面有反应、未找到新闻内容支撑的有 1 个：无新闻。"
        "盘面走强、但新闻内容反向的有 1 个：反向。"
        "另有 1 个题材有相关报道，但报道不足以解释上涨、未形成共振：有报道。"
    ) in html
    assert "class='resonance-verdict'" in html
    assert "资金" not in html
    assert "未判定" not in html


def test_resonance_breakdown_marks_unjudged_remainder():
    payload = {
        "resonance": {
            "news_available": True,
            "news_days": 7,
            "news_total": 100,
            "market_total": 88,
            "resonated": [_res_row(name="共振一")],
            "strong_only": [{"name": "无新闻", "latest_limit_up": 3}],
            "counts": {"streaks": 6, "resonated": 1, "strong_only": 1},
        }
    }
    html = _resonance_html(payload)
    assert "今日捕捉到 1 个题材与新闻共振的迹象：共振一。" in html
    assert "仅盘面有反应、未找到新闻内容支撑的有 1 个：无新闻。" in html
    assert "盘面走强、但新闻内容反向的：无。" in html
    assert "未判定" not in html


def test_resonance_hides_missing_median_and_labels_news():
    payload = {
        "resonance": {
            "news_available": True,
            "news_days": 7,
            "news_total": 10,
            "market_total": 40,
            "resonated": [],
            "strong_only": [
                {
                    "name": "燃气", "caliber": "concept", "level": "watch", "days": 1,
                    "concept_members": 27, "latest_limit_up": 2, "latest_in_concept_rate": 7.41,
                    "gap_to_resonance": 2.59, "latest_share_pct": 5.0,
                    "latest_board_pct_rel": None, "news_count": 1,
                    "news_related": [{"title": "贵州燃气：签署管道燃气特许经营补充协议"}],
                },
                {
                    "name": "小家电", "caliber": "concept", "level": "watch", "days": 1,
                    "concept_members": 26, "latest_limit_up": 2, "latest_in_concept_rate": 7.69,
                    "gap_to_resonance": 2.31, "latest_share_pct": 5.0,
                    "latest_board_pct_rel": None, "news_related": [],
                },
            ],
            "counts": {"streaks": 2, "resonated": 0, "strong_only": 2},
        }
    }
    html = _resonance_html(payload)
    assert "比全市场板块中位数" not in html
    assert "相关新闻：贵州燃气：签署管道燃气特许经营补充协议" in html
    assert "相关新闻：近期未找到相关报道" in html
    assert "未捕捉到题材与新闻共振的迹象" in html
    assert "仅盘面有反应、未找到新闻内容支撑的有 1 个：小家电。" in html
    assert "另有 1 个题材有相关报道，但报道不足以解释上涨、未形成共振：燃气。" in html


# ------------------------------------------------------------ P1-7 / P2-12 隔日回验


def test_theme_next_day_section_removed_from_page():
    source = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    assert "_theme_next_day_html" not in source
    assert "昨日早报未选题材回顾" not in source


# ------------------------------------------------------------ P1-8 补涨不进兑现分母


def test_prior_result_html_lists_pullback_only_separately():
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-14",
                "checked_on": "2026-12-15",
                "buckets": {"主线": {"hit": 1, "total": 2}},
                "hit": 1,
                "total": 2,
                "items": [{"theme": "芯片", "status": "hit", "why": "进主线追踪（2 家涨停）"}],
                "miss": [{"theme": "信创", "signal": "", "stock_pct": []}],
                "no_sample": [],
                "pullback_only": ["电力"],
            }
        }
    )
    # 2026-12-28：现行文案已去掉「另有」，改为「主线低位补涨 N 个题材（…），属主线内的低位候选」
    assert "主线低位补涨 1 个题材（电力）" in html
    assert "不纳入上方兑现统计" in html
    assert "推荐 2 个题材" in html


def test_prior_result_reads_pullback_only_from_ledger(pm, monkeypatch):
    entry = {
        "date": "2026-12-14",
        "model": {
            "主线": [
                {"theme": "芯片", "signal": "s", "stocks": [{"name": "甲"}], "shown": True},
                {"theme": "电力", "signal": "", "stocks": [{"name": "乙", "role": "补涨"}], "shown": False},
            ]
        },
        "verify": {
            "checked_on": "2026-12-15",
            "verdicts": [
                {"bucket": "主线", "theme": "芯片", "status": "hit", "hit": True, "why": "x", "signal": "s", "stocks": [{"name": "甲"}]}
            ],
        },
    }
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda day: entry)
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {})
    monkeypatch.setattr(pm, "_batch_pct", lambda codes, day: {})
    out = pm._prior_result({}, "2026-12-15")
    assert out["pullback_only"] == ["电力"]
    assert out["total"] == 1


# ------------------------------------------------------------ P0-1 台账只记页面展示的推荐


def test_ledger_record_filters_members_and_marks_shown(ledger):
    payload = {
        "theme_watch": [
            {"theme": "机器人概念", "members": [{"name": "甲"}]},
            {"theme": "芯片", "members": [{"name": "乙"}]},
        ],
        "filter": {},
    }
    read = {
        "focus": {
            "主线": [
                {"theme": "机器人概念", "signal": "看甲", "stocks": [{"name": "甲", "role": "主攻"}, {"name": "丙", "role": "主攻"}]},
                {"theme": "电力", "signal": "看丁", "stocks": [{"name": "丁", "role": "补涨"}]},
            ],
            "活跃": [
                {"theme": "机器人概念", "signal": "看戊", "stocks": [{"name": "戊", "role": "主攻"}]}
            ],
            "潜伏": [
                {"theme": "特高压", "signal": "看己", "stocks": [{"name": "己", "role": ""}]}
            ],
        }
    }
    ledger.record(payload, "2026-12-15", read)
    row = [r for r in ledger._read_month("2026-12") if r["date"] == "2026-12-15"][0]
    main = {x["theme"]: x for x in row["model"]["主线"]}
    assert [s["name"] for s in main["机器人概念"]["stocks"]] == ["甲"]
    assert main["机器人概念"]["shown"] is True
    assert main["机器人概念"]["signal"] == "看甲"
    assert main["电力"]["shown"] is False
    assert main["电力"]["signal"] == ""
    active = row["model"]["活跃"][0]
    assert active["stocks"] == []
    assert active["shown"] is False
    assert active["signal"] == ""
    latent = row["model"]["潜伏"][0]
    assert latent["shown"] is True
    assert latent["signal"] == "看己"


def test_ledger_verify_skips_unshown_rows(ledger):
    payload = {"theme_watch": [], "filter": {}}
    read = {
        "focus": {
            "主线": [
                {"theme": "芯片", "signal": "看甲", "stocks": [{"name": "甲", "role": "主攻"}]},
                {"theme": "电力", "signal": "", "stocks": [{"name": "丁", "role": "补涨"}]},
            ]
        }
    }
    ledger.record(payload, "2026-12-14", read)
    ledger.verify({"matrix": {"lines": []}, "em_zt": [], "extra": {}}, "2026-12-15")
    row = [r for r in ledger._read_month("2026-12") if r["date"] == "2026-12-14"][0]
    verdicts = row["verify"]["verdicts"]
    assert [v["theme"] for v in verdicts] == ["芯片"]
    assert verdicts[0]["signal"] == "看甲"


# ------------------------------------------------------------ P0-2 标题与宽度同向


def test_validate_headline_rewrites_repair_when_breadth_fell(pm):
    payload = {
        "breadth_history": {
            "today": {"up_ratio_pct": 39.7},
            "recent5": [{"up_ratio_pct": 69.1}, {"up_ratio_pct": 69.1}],
        }
    }
    read = {"headline": "冰点期宽度修复，等待新主线"}
    pm._validate_headline(payload, read)
    assert read["headline"] == "冰点期宽度走弱，等待新主线"


def test_validate_headline_keeps_wording_when_breadth_rose(pm):
    payload = {
        "breadth_history": {
            "today": {"up_ratio_pct": 70.0},
            "recent5": [{"up_ratio_pct": 39.7}, {"up_ratio_pct": 39.7}],
        }
    }
    read = {"headline": "宽度修复"}
    pm._validate_headline(payload, read)
    assert read["headline"] == "宽度修复"


def test_validate_headline_replaces_rebound_word(pm):
    payload = {
        "breadth_history": {
            "today": {"up_ratio_pct": 30.0},
            "recent5": [{"up_ratio_pct": 50.0}, {"up_ratio_pct": 50.0}],
        }
    }
    read = {"headline": "指数反弹"}
    pm._validate_headline(payload, read)
    assert read["headline"] == "指数走弱"


# ------------------------------------------------------------ P1-5 signal 板数


def test_prune_fixes_board_wording_for_limit_up_stock(pm, monkeypatch):
    saved = {}
    monkeypatch.setattr(pm, "_zt_board_map", lambda payload: {"华新精科": 4})
    monkeypatch.setattr(
        pm, "_save_focus_prune", lambda payload, dropped, filled, cleaned, fixed: saved.update(fixed=fixed)
    )
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "华新精科（首板）若无法晋级首板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "华新精科", "role": "主攻", "tag": "4连板"}],
                }
            ]
        }
    }
    pm._prune_focus_signal_names({}, read)
    sig = read["focus"]["主线"][0]["signal"]
    assert "华新精科（4连板）" in sig
    assert "晋级首板" not in sig
    assert "继续晋级" in sig
    assert saved["fixed"][0]["theme"] == "机器人概念"


# ------------------------------------------------------------ P1-6 note 时点


def test_sanitize_focus_notes_removes_yesterday_claim_and_today_wording(pm):
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "stocks": [
                        {"name": "福莱新材", "tag": "首板", "note": "昨日已封板，今日看溢价与承接"},
                        {"name": "另一只", "tag": "2连板", "note": "昨日已封板，今日看承接"},
                    ],
                }
            ]
        }
    }
    pm._sanitize_focus_notes({}, read)
    stocks = read["focus"]["主线"][0]["stocks"]
    assert stocks[0]["note"] == "明日看溢价与承接"
    assert stocks[1]["note"] == "昨日已封板，明日看承接"


# ------------------------------------------------------------ P1-3 昨日值取上期冻结数


def test_frozen_kpi_reads_history_snapshot(pm, monkeypatch, tmp_path):
    history = tmp_path / "market_history"
    history.mkdir()
    (history / "2026-12-14.json").write_text(
        json.dumps({"kpi": {"limit_up": 60, "lianban": 15, "adv": 1000}}), encoding="utf-8"
    )
    monkeypatch.setattr(pm, "HISTORY_DIR", history)
    kpi = pm._frozen_kpi("2026-12-14")
    assert kpi == {"limit_up": 60, "lianban": 15, "adv": 1000}
    assert pm._frozen_kpi("2026-12-13") == {}

def test_validate_headline_reads_breadth_history_from_model_input(pm):
    # 2026-12-16 红项：payload 顶层无 breadth_history，要从模型输入回退读。
    payload = {}
    mi = {
        "breadth_history": {
            "today": {"up_ratio_pct": 27.7},
            "recent5": [{"up_ratio_pct": 39.7}, {"up_ratio_pct": 27.7}],
        }
    }
    read = {"headline": "冰点期延续，结构分化中孕育修复"}
    pm._validate_headline(payload, read, mi)
    assert "修复" not in read["headline"]
    assert "走弱" in read["headline"]
