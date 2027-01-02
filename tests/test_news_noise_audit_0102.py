# -*- coding: utf-8 -*-
"""新闻噪声每日审计（scripts/news_noise_audit.py）守卫测试。

覆盖：样本采集与分批、三档解析与噪声类别、截断对半拆批、网络异常不拆批、漏条补调、
落盘与告警（单日 ≥5 条 / 5 日滚动 >12.6%）、休市日不进滚动窗口、不覆盖人工底稿、
模型不可用留空不补 0、归因草稿、两份人工底稿解析与校准比较。
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _mod():
    spec = importlib.util.spec_from_file_location(
        "news_noise_audit_mod", ROOT / "scripts" / "news_noise_audit.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_history(root, date, titles):
    d = root / "data" / "morning_history"
    d.mkdir(parents=True, exist_ok=True)
    items = []
    for n, t in enumerate(titles, 1):
        items.append(
            {
                "id": "id%d" % n,
                "title": t,
                "profile": "finance-news" if n % 2 else "china-market",
                "score": 7.0,
                "themes": [{"name": "测试题材"}] if n % 3 == 0 else [],
            }
        )
    (d / ("%s.json" % date)).write_text(
        json.dumps({"date": date, "items": items}, ensure_ascii=False), encoding="utf-8"
    )


def _fake_call(gold, calls=None):
    """按 gold(i->verdict) 返回；归因提示词另给固定草稿；calls 记录调用次数。"""

    def call(system, user):
        if calls is not None:
            calls.append(user)
        if "归因助手" in system:
            ids = [it["i"] for it in user["items"]]
            return (
                json.dumps(
                    {
                        "categories": [{"name": "评论/观点", "items": ids}],
                        "suggestions": ["finance-news/analysis.md 补评论稿示例"],
                    },
                    ensure_ascii=False,
                ),
                "stop",
            )
        rows = []
        for it in user["items"]:
            v = gold.get(it["i"], "保留")
            rows.append(
                {
                    "i": it["i"],
                    "verdict": v,
                    "noise_category": "评论/观点" if v == "噪声" else "",
                    "reason": "测试",
                }
            )
        return json.dumps({"items": rows}, ensure_ascii=False), "stop"

    return call


def test_collect_sample_sections_and_batches():
    mod = _mod()
    hist = {
        "items": [
            {"id": "a", "title": "甲", "profile": "finance-news", "score": 7.0, "themes": [{"name": "T1"}]},
            {"id": "b", "title": "乙", "profile": "china-market", "score": 6.0, "themes": []},
            {"id": "c", "title": "", "profile": "ai-app", "score": 6.0},
        ]
    }
    rows = mod.collect_sample(hist, ({"a": "摘要甲"}, {}))
    assert [r["i"] for r in rows] == [1, 2]
    assert rows[0]["section"] == "财经要闻" and rows[1]["section"] == "中国股市"
    assert rows[0]["excerpt"] == "摘要甲" and rows[0]["themes"] == ["T1"]
    assert [len(c) for c in mod._chunks(list(range(25)), 12)] == [12, 12, 1]


def test_parse_batch_json_rules():
    mod = _mod()
    text = (
        "```json\n"
        '{"items":[{"i":1,"verdict":"噪声","noise_category":"","reason":"r"},'
        '{"i":2,"verdict":"乱写","reason":"x"},'
        '{"i":3,"verdict":"保留","noise_category":"不该有","reason":"ok"}]}\n```'
    )
    rows = mod.parse_batch_json(text)
    assert [r["i"] for r in rows] == [1, 3]
    assert rows[0]["noise_category"] == "未分类"
    assert rows[1]["noise_category"] == ""
    assert mod.parse_batch_json('{"no":"items"}') is None
    assert mod.parse_batch_json('{"items":[{"i":1,"verdict":"保留"') is None


def test_judge_batch_splits_on_truncation():
    mod = _mod()
    sample = [{"i": n, "section": "财经要闻", "score": 7.0, "title": "t%d" % n, "themes": [], "excerpt": ""} for n in range(1, 5)]
    calls = []

    def call(system, user):
        calls.append(len(user["items"]))
        if len(user["items"]) > 1:
            return '{"items":[{"i":1,"verdict":"保留"', "length"
        it = user["items"][0]
        return json.dumps({"items": [{"i": it["i"], "verdict": "保留", "noise_category": "", "reason": "ok"}]}), "stop"

    results, errors = mod.judge_sample(sample, call)
    assert sorted(results) == [1, 2, 3, 4]
    assert not errors
    assert calls[0] == 4 and max(calls) == 4


def test_judge_batch_network_error_does_not_split():
    mod = _mod()
    sample = [{"i": n, "section": "财经要闻", "score": 7.0, "title": "t%d" % n, "themes": [], "excerpt": ""} for n in range(1, 4)]
    calls = []

    def call(system, user):
        calls.append(1)
        raise mod.ModelCallError("HTTP 500")

    results, errors = mod.judge_sample(sample, call)
    assert results == {}
    assert len(calls) == 1
    assert set(errors) == {1, 2, 3}


def test_judge_batch_missing_item_retried():
    mod = _mod()
    sample = [{"i": n, "section": "财经要闻", "score": 7.0, "title": "t%d" % n, "themes": [], "excerpt": ""} for n in range(1, 4)]
    seen = []

    def call(system, user):
        ids = [it["i"] for it in user["items"]]
        seen.append(ids)
        rows = [{"i": i, "verdict": "保留", "noise_category": "", "reason": "ok"} for i in ids if i != 2 or len(ids) == 1]
        return json.dumps({"items": rows}), "stop"

    results, errors = mod.judge_sample(sample, call)
    assert sorted(results) == [1, 2, 3]
    assert not errors
    assert seen[0] == [1, 2, 3] and any(s == [2] for s in seen)


def test_run_day_writes_doc_and_normal_alert(tmp_path):
    mod = _mod()
    date = "2027-01-04"
    _write_history(tmp_path, date, ["新闻%d" % n for n in range(1, 34)])
    gold = {5: "噪声", 9: "噪声", 17: "噪声"}
    logs = []
    doc = mod.run_day(
        date,
        root=tmp_path,
        audit_dir=tmp_path / "data" / "news_audit",
        conf={"model": "qwen-test", "base_url": "http://x", "api_key_env": "NO_SUCH_KEY"},
        call_fn=_fake_call(gold),
        log=logs.append,
    )
    assert doc["counts"] == {"保留": 30, "可留": 0, "噪声": 3, "未判": 0}
    assert doc["noise_rate_pct"] == 9.09
    assert doc["alert"]["level"] == "normal"
    assert doc["attribution"]["generated_by"] == "model"
    assert doc["judged_by"] == "model:qwen-test"
    saved = json.loads((tmp_path / "data" / "news_audit" / ("%s.json" % date)).read_text(encoding="utf-8"))
    assert saved["sample"] == {"reported": 33, "judged": 33}
    assert any("噪声率 9.09%" in line for line in logs)


def test_alert_rolling_skips_holiday_and_single_threshold(tmp_path):
    mod = _mod()
    audit_dir = tmp_path / "data" / "news_audit"
    audit_dir.mkdir(parents=True)
    for d in ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"):
        (audit_dir / ("%s.json" % d)).write_text(
            json.dumps({"date": d, "noise_rate_pct": 20.0}), encoding="utf-8"
        )
    # 01-01 元旦休市：即使有档案也不进 5 日窗口
    (audit_dir / "2027-01-01.json").write_text(
        json.dumps({"date": "2027-01-01", "noise_rate_pct": 0.0}), encoding="utf-8"
    )
    rate, n, window = mod.rolling_noise_rate(audit_dir, "2027-01-04", 5.0)
    assert window == ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04"]
    assert n == 5 and abs(rate - 17.0) < 1e-9

    date = "2027-01-04"
    _write_history(tmp_path, date, ["新闻%d" % n for n in range(1, 34)])
    doc = mod.run_day(
        date,
        root=tmp_path,
        audit_dir=audit_dir,
        conf={"model": "qwen-test"},
        call_fn=_fake_call({1: "噪声", 2: "噪声", 3: "噪声", 4: "噪声", 5: "噪声"}),
        log=lambda _s: None,
    )
    assert doc["alert"]["level"] == "red"
    assert any("单日噪声 5 条" in r for r in doc["alert"]["reasons"])
    assert any("5 日滚动均值" in r for r in doc["alert"]["reasons"])
    assert "2027-01-01" not in doc["alert"]["rolling5_days"]


def test_manual_draft_not_overwritten(tmp_path):
    mod = _mod()
    date = "2026-12-31"
    _write_history(tmp_path, date, ["新闻%d" % n for n in range(1, 4)])
    audit_dir = tmp_path / "data" / "news_audit"
    audit_dir.mkdir(parents=True)
    target = audit_dir / ("%s.json" % date)
    old = {"date": date, "judged_by": "assistant_manual_rubric_2026-12-18（人工）", "noise_rate_pct": 9.09}
    target.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")

    def call(system, user):
        raise AssertionError("有人工底稿时不应调用模型")

    out = mod.run_day(date, root=tmp_path, audit_dir=audit_dir, conf={"model": "m"}, call_fn=call, log=lambda _s: None)
    assert out["judged_by"].startswith("assistant_manual")
    assert json.loads(target.read_text(encoding="utf-8"))["judged_by"].startswith("assistant_manual")


def test_model_unavailable_left_empty(tmp_path):
    mod = _mod()
    date = "2027-01-04"
    _write_history(tmp_path, date, ["新闻%d" % n for n in range(1, 5)])

    def call(system, user):
        raise mod.ModelCallError("缺少环境变量 DASHSCOPE_API_KEY")

    doc = mod.run_day(
        date,
        root=tmp_path,
        audit_dir=tmp_path / "data" / "news_audit",
        conf={"model": "qwen-test"},
        call_fn=call,
        log=lambda _s: None,
    )
    assert doc["counts"] == {"保留": 0, "可留": 0, "噪声": 0, "未判": 4}
    assert doc["noise_rate_pct"] is None
    assert doc["alert"]["level"] == "unknown"
    assert doc["judged_by"].startswith("model_unavailable")
    assert all(it["verdict"] == "" for it in doc["items"])
    assert doc["attribution"]["generated_by"] != "model"
    assert doc["attribution"]["suggestions"] == []


def test_parse_audit_1218_md_real_doc():
    mod = _mod()
    text = (ROOT / "docs" / "AUDIT_2026-12-18_news_filter_content.md").read_text(encoding="utf-8")
    rows = mod.parse_audit_1218_md(text)
    assert len(rows) == 33
    counts = {"保留": 0, "可留": 0, "噪声": 0}
    for r in rows:
        counts[r["gold"]] += 1
    assert counts == {"保留": 21, "可留": 6, "噪声": 6}
    assert rows[0]["i"] == 1 and rows[-1]["i"] == 33


def test_load_calibration_cases_real_repo():
    mod = _mod()
    cases = mod.load_calibration_cases(ROOT)
    by_src = {}
    for c in cases:
        by_src.setdefault(c["source"], []).append(c)
    assert len(by_src["1221_1224"]) == 95
    assert len(by_src["1218"]) == 33
    g = {"保留": 0, "可留": 0, "噪声": 0}
    for c in by_src["1221_1224"]:
        g[c["gold"]] += 1
    assert g == {"保留": 76, "可留": 7, "噪声": 12}


def test_run_calibration_with_fake_model(tmp_path):
    mod = _mod()
    rev = tmp_path / "data" / "review"
    rev.mkdir(parents=True)
    items = [
        {"date": "2026-12-21", "id": "a", "profile": "finance-news", "score": 7.0, "title": "t1", "themes": [], "verdict": "保留"},
        {"date": "2026-12-21", "id": "b", "profile": "finance-news", "score": 7.0, "title": "t2", "themes": [], "verdict": "可留"},
        {"date": "2026-12-21", "id": "c", "profile": "finance-news", "score": 7.0, "title": "t3", "themes": [], "verdict": "噪声"},
        {"date": "2026-12-21", "id": "d", "profile": "finance-news", "score": 7.0, "title": "t4", "themes": [], "verdict": "噪声"},
    ]
    (rev / "news_content_audit_1221_1224.json").write_text(
        json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8"
    )
    out = tmp_path / "data" / "news_audit" / "calibration.json"
    gold = {1: "保留", 2: "可留", 3: "噪声", 4: "噪声"}
    doc = mod.run_calibration(
        tmp_path,
        conf={"model": "qwen-test"},
        call_fn=_fake_call(gold),
        out_path=out,
        log=lambda _s: None,
    )
    s = doc["sources"][0]
    assert s["source"] == "1221_1224" and s["n"] == 4 and s["judged"] == 4
    assert s["agreement3_pct"] == 100.0 and s["agreement_noise_pct"] == 100.0
    assert s["noise_recall_pct"] == 100.0 and s["mismatches"] == []
    assert out.is_file()

    # 模型全判「保留」：三档一致 50%，噪声召回 0%，失配逐条落盘
    doc2 = mod.run_calibration(
        tmp_path,
        conf={"model": "qwen-test"},
        call_fn=_fake_call({}),
        out_path=out,
        log=lambda _s: None,
    )
    s2 = doc2["sources"][0]
    assert s2["agreement3_pct"] == 25.0
    assert s2["noise_recall_pct"] == 0.0
    assert len(s2["mismatches"]) == 3
