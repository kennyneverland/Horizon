# -*- coding: utf-8 -*-
"""12-19 复核整改：边界/漏判/失败口径/断言/工作流首趟（12-19）。"""
from __future__ import annotations

from pathlib import Path

import scripts.lianban_extra as le
import scripts.post_market as pm
from src.processing import prior_review


def test_high_position_minus_0_05_is_new_high():
    assert le.high_position("-0.05%") == "创 60 日新高"
    assert le.high_position("-0.05%", long=False) == "创 60 日新高"
    assert le.high_position("-0.06%") == "距高点 -0.06%"


def test_direction_conflict_catches_bare_done_words():
    item = {"theme": "机器人概念"}
    allowed = prior_review._number_set(item)
    base = {"theme": "机器人概念", "condition_status": "triggered", "conclusion_status": "not_occurred"}
    # 判 not_occurred，却写「兑现」「出现」→ 拒
    ok, why = prior_review._validate(item, {**base, "review": "偏空结论今日兑现，板块走强"}, allowed)
    assert ok is None and "已兑现" in why
    ok, why = prior_review._validate(item, {**base, "review": "偏空风险今日出现"}, allowed)
    assert ok is None and "已兑现" in why
    # 带否定的「未兑现」「未出现」→ 收
    ok, _ = prior_review._validate(item, {**base, "review": "偏空结论今日未兑现，板块走强"}, allowed)
    assert ok
    ok, _ = prior_review._validate(item, {**base, "review": "偏空风险今日未出现"}, allowed)
    assert ok


def test_prior_result_limit_up_null_when_zt_pool_missing(monkeypatch, capsys):
    prev = {
        "date": "2026-12-17", "rule_version": 1, "model": {},
        "verify": {"checked_on": "2026-12-18", "verdicts": [
            {"theme": "机器人概念", "bucket": "主线", "status": "hit", "hit": True,
             "signal": "兆威机电（2连板）若无法晋级3板，则需警惕板块退潮风险。",
             "stocks": [{"name": "兆威机电", "role": "主攻"}], "member_ups": ["兆威机电"],
             "why": "进主线追踪（12 家涨停）"}
        ]},
    }
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda d: prev)
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {"兆威机电": "002786"})
    monkeypatch.setattr(pm, "_batch_pct", lambda codes, day: {"002786": 10.0})
    monkeypatch.setattr(pm, "_batch_quote_extras", lambda codes, day: {})
    monkeypatch.setattr(pm.zt_pool, "normalize_rows", lambda rows: [])
    res = pm._prior_result({"date": "2026-12-18"}, "2026-12-18")
    st = res["items"][0]["stock_today"][0]
    assert st["limit_up"] is None and st["boards"] is None
    assert st["extras_note"] == "成交额/量比取数失败（已重试）"
    err = capsys.readouterr().err
    assert "涨停池为空或未取到" in err


def test_prior_result_missing_code_note(monkeypatch):
    prev = {
        "date": "2026-12-17", "rule_version": 1, "model": {},
        "verify": {"checked_on": "2026-12-18", "verdicts": [
            {"theme": "机器人概念", "bucket": "主线", "status": "hit", "hit": True,
             "signal": "某票若无法晋级3板，则需警惕板块退潮风险。",
             "stocks": [{"name": "某票", "role": "主攻"}], "member_ups": [],
             "why": "进主线追踪（12 家涨停）"}
        ]},
    }
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda d: prev)
    monkeypatch.setattr(pm, "_name_code_map", lambda payload: {})
    monkeypatch.setattr(pm, "_batch_pct", lambda codes, day: {})
    monkeypatch.setattr(pm, "_batch_quote_extras", lambda codes, day: {})
    monkeypatch.setattr(pm.zt_pool, "normalize_rows", lambda rows: [{"name": "乙", "boards": 1}])
    res = pm._prior_result({"date": "2026-12-18"}, "2026-12-18")
    st = res["items"][0]["stock_today"][0]
    assert st["pct_note"] == "代码缺失，未取行情"


def test_theme_pool_workflow_keywords_only_sunday_first_trip():
    t = Path(".github/workflows/theme-pool.yml").read_text(encoding="utf-8")
    assert 'DOW=$(TZ=Asia/Shanghai date +%u)' in t
    assert 'data_as_of' in t
    assert 'TODAY=$(TZ=Asia/Shanghai date +%Y-%m-%d)' in t
    assert 'if [ "$DONE" = "$TODAY" ]; then' in t
    assert 'HOUR' not in t.split("Mine theme keywords")[1].split("Commit pool")[0]
    assert "theme_keywords 周日重算" in t
    assert "git diff --cached --quiet -- data/theme_keywords.json" in t


def test_overflow_post_check_catches_residual():
    # 剔除前快照里有、剔除后仍在 → 报错
    try:
        pm._assert_no_overflow_overlap(["海能达"], [], [{"theme": "通信", "stocks": [{"name": "海能达"}]}])
    except RuntimeError as e:
        assert "海能达" in str(e)
    else:
        raise AssertionError("应报错")
    # 记入剔除但快照里的票未记 → 报错
    try:
        pm._assert_no_overflow_overlap(["海能达"], [], [])
    except RuntimeError:
        pass
    else:
        raise AssertionError("应报错")
    # 已剔除且不在最终外溢表 → 通过
    pm._assert_no_overflow_overlap(["海能达"], ["海能达"], [{"theme": "通信", "stocks": [{"name": "中际旭创"}]}])
    # 快照为空 → 通过
    pm._assert_no_overflow_overlap([], [], [{"theme": "通信", "stocks": [{"name": "中际旭创"}]}])


def test_theme_pool_crons_three_and_step_uses_day_marker():
    t = Path(".github/workflows/theme-pool.yml").read_text(encoding="utf-8")
    crons = [l.split("cron:", 1)[1].strip().strip('"') for l in t.splitlines() if "- cron:" in l]
    assert crons == ["0 14 * * *", "55 14 * * *", "50 15 * * *"]
    step = t.split("Mine theme keywords")[1].split("Commit pool")[0]
    # 三趟 cron 里 22:00 与 22:55 同属 22 点，不能按小时判断；必须按当日是否已重算判断
    assert "HOUR" not in step and "date +%H" not in step
    assert "data_as_of" in step and 'if [ "$DONE" = "$TODAY" ]' in step
