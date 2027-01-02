# -*- coding: utf-8 -*-
"""新闻噪声每日审计扩展（scripts/news_noise_audit.py）：日指标 day_metrics 与周汇总 --week 守卫测试。

覆盖：从已落盘文件算填充 / G/H/T 与退化 / rumor / tradability 缺失 / 去重与第二角度 / 旧规则对照；
文件缺失留 None 不补 0；run_day 落盘含 day_metrics；run_week 聚合、旧档案现算、缺项列 missing 不补 0；
last_sessions 跳过周末与休市日。
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _mod():
    spec = importlib.util.spec_from_file_location(
        "news_noise_audit_week_mod", ROOT / "scripts" / "news_noise_audit.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _wj(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def _mk_history(root, date, counts):
    items = []
    n = 0
    for prof, k in counts.items():
        for _ in range(k):
            n += 1
            items.append(
                {"id": "id%d" % n, "title": "标题%d" % n, "profile": prof, "score": 7.0, "themes": []}
            )
    _wj(root / "data" / "morning_history" / ("%s.json" % date), {"date": date, "items": items})


def _mk_analysis(root, date, rows):
    p = root / "data" / "analysis" / ("%s.jsonl" % date.replace("-", ""))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def _mk_dedup(root, date, passes):
    _wj(
        root / "data" / "dedup_trace" / ("%s.json" % date.replace("-", "")),
        {"date": date.replace("-", ""), "passes": passes},
    )


def _sample_rows():
    return [
        # 被闸门拦：原分 9.0、落题材 → G/H/T 各 1
        {"id": "r1", "profile": "china-market", "score": 9.0, "threshold": 5.7, "gated": True,
         "passed": False, "themes": ["A"], "tradability": 0, "evidence": "hard"},
        # 被闸门拦：5.0 < 5.7，无题材，tradability 缺失
        {"id": "r2", "profile": "china-market", "score": 5.0, "threshold": 5.7, "gated": True,
         "passed": False, "themes": [], "tradability": None, "evidence": "hard"},
        # 过线 rumor
        {"id": "r3", "profile": "china-market", "score": 6.5, "threshold": 5.7, "gated": False,
         "passed": True, "themes": [], "tradability": 1, "evidence": "rumor"},
        {"id": "r4", "profile": "china-market", "score": 6.0, "threshold": 5.7, "gated": False,
         "passed": True, "themes": [], "tradability": 1, "evidence": "hard"},
        # 未过线，tradability 缺失
        {"id": "r5", "profile": "china-market", "score": 4.0, "threshold": 5.7, "gated": False,
         "passed": False, "themes": [], "tradability": None, "evidence": "hard"},
        {"id": "r6", "profile": "finance-news", "score": 8.0, "threshold": 6.0, "gated": False,
         "passed": True, "themes": [], "evidence": "hard"},
        {"id": "r7", "profile": "finance-news", "score": 5.0, "threshold": 6.0, "gated": False,
         "passed": False, "themes": [], "evidence": "hard"},
        {"id": "r8", "profile": "tech-news", "score": 7.5, "threshold": 7.0, "gated": False,
         "passed": True, "themes": [], "evidence": "hard"},
        {"id": "r9", "profile": "tech-news", "score": 6.0, "threshold": 7.0, "gated": False,
         "passed": False, "themes": [], "evidence": "hard"},
    ]


def _sample_passes():
    return [
        {"stage": "topic_dedup", "cross_profile": False, "dropped_ids": ["a", "b", "c"],
         "parsed": {"duplicates": [[1, 2, 3]], "keep_extra": [2]}},
        {"stage": "topic_dedup", "cross_profile": True, "dropped_ids": ["d", "e"],
         "parsed": {"duplicates": [[4, 5]], "keep_extra": []}},
        {"stage": "event_collapse", "dropped_ids": ["f"], "parsed": {}},
    ]


def test_collect_day_metrics_from_disk(tmp_path):
    mod = _mod()
    date = "2027-01-04"
    _mk_history(tmp_path, date, {"finance-news": 8, "china-market": 10, "tech-news": 5, "ai-hardware": 5, "ai-app": 5})
    _mk_analysis(tmp_path, date, _sample_rows())
    _mk_dedup(tmp_path, date, _sample_passes())
    dm = mod.collect_day_metrics(tmp_path, date)
    assert dm["date"] == date
    assert dm["fill"]["reported"] == 33
    assert dm["fill"]["by_profile"]["finance-news"] == 8
    assert dm["fill"]["finance_meet_5_of_8"] is True
    g = dm["gate"]
    assert (g["rows"], g["G"], g["H"], g["T"]) == (9, 2, 1, 1)
    assert g["degenerate"] is None
    assert [x["id"] for x in g["h_items"]] == ["r1"]
    assert dm["rumor"] == {"passed": 4, "rumor": 1, "pct": 25.0, "over_5pct": True}
    tm = dm["tradability_missing"]
    assert (tm["rows"], tm["missing"], tm["pct"]) == (5, 2, 40.0)
    dd = dm["dedup"]
    assert (dd["topic_dedup_same"], dd["topic_dedup_cross"], dd["event_collapse_dropped"], dd["keep_extra_hits"]) == (3, 2, 1, 1)
    sc = dm["score_compare"]
    assert (sc["old_pass"], sc["now_pass"], sc["old_pass_but_gated"]) == (5, 4, 1)
    assert sc["old_pass_by_profile"]["china-market"] == 3
    assert sc["now_pass_by_profile"]["china-market"] == 2
    assert set(dm["sources"]) == {"morning_history", "analysis", "dedup_trace"}


def test_collect_day_metrics_missing_files_left_none(tmp_path):
    mod = _mod()
    dm = mod.collect_day_metrics(tmp_path, "2027-01-04")
    for k in ("fill", "gate", "rumor", "tradability_missing", "dedup", "score_compare"):
        assert dm[k] is None
    assert dm["sources"] == {}
    assert mod.format_day_metrics(dm) == ""


def test_gate_degenerate_flags(tmp_path):
    mod = _mod()
    rows = [
        {"id": "a", "profile": "china-market", "score": 6.0, "threshold": 5.7, "gated": True, "passed": False, "themes": [], "tradability": 0, "evidence": "hard"},
        {"id": "b", "profile": "china-market", "score": 6.0, "threshold": 5.7, "gated": True, "passed": False, "themes": [], "tradability": 0, "evidence": "hard"},
        {"id": "c", "profile": "china-market", "score": 6.0, "threshold": 5.7, "gated": True, "passed": False, "themes": [], "tradability": 0, "evidence": "hard"},
    ]
    _mk_analysis(tmp_path, "2027-01-05", rows)
    dm = mod.collect_day_metrics(tmp_path, "2027-01-05")
    assert dm["gate"]["G"] == 3 and dm["gate"]["T"] == 0
    assert dm["gate"]["degenerate"] == "T=0"
    rows2 = [dict(r, themes=["X"]) for r in rows]
    _mk_analysis(tmp_path, "2027-01-06", rows2)
    dm2 = mod.collect_day_metrics(tmp_path, "2027-01-06")
    assert dm2["gate"]["degenerate"] == "T=G"


def test_run_day_writes_day_metrics(tmp_path):
    mod = _mod()
    date = "2027-01-04"
    _mk_history(tmp_path, date, {"finance-news": 3, "china-market": 2})
    _mk_analysis(tmp_path, date, _sample_rows())
    _mk_dedup(tmp_path, date, _sample_passes())

    def call(system, user):
        if "归因助手" in system:
            return json.dumps({"categories": [], "suggestions": []}, ensure_ascii=False), "stop"
        rows = [{"i": it["i"], "verdict": "保留", "noise_category": "", "reason": "t"} for it in user["items"]]
        return json.dumps({"items": rows}, ensure_ascii=False), "stop"

    doc = mod.run_day(date, root=tmp_path, conf={"model": "m", "base_url": "http://x", "api_key_env": "K"}, call_fn=call, log=lambda s: None)
    assert doc is not None
    assert doc["day_metrics"]["date"] == date
    assert doc["day_metrics"]["fill"]["reported"] == 5
    assert doc["day_metrics"]["gate"]["G"] == 2
    assert doc["day_metrics"]["dedup"]["keep_extra_hits"] == 1
    saved = json.loads((tmp_path / "data" / "news_audit" / ("%s.json" % date)).read_text(encoding="utf-8"))
    assert saved["day_metrics"]["rumor"]["passed"] == 4


def test_run_week_aggregates_and_marks_missing(tmp_path):
    mod = _mod()
    audit_dir = tmp_path / "data" / "news_audit"
    d1, d2 = "2027-01-04", "2027-01-05"
    # d1：档案自带 day_metrics
    _mk_history(tmp_path, d1, {"finance-news": 8, "china-market": 10})
    _mk_analysis(tmp_path, d1, _sample_rows())
    _mk_dedup(tmp_path, d1, _sample_passes())
    dm1 = mod.collect_day_metrics(tmp_path, d1)
    _wj(audit_dir / ("%s.json" % d1), {
        "date": d1, "counts": {"保留": 30, "可留": 2, "噪声": 1, "未判": 0},
        "noise_rate_pct": 3.03, "alert": {"level": "normal"},
        "attribution": {"counts_by_category": {"评论/观点": 1}},
        "day_metrics": dm1,
    })
    # d2：旧档案/人工底稿无 day_metrics → 从原始落盘文件现算
    _mk_history(tmp_path, d2, {"finance-news": 4, "china-market": 10})
    _mk_analysis(tmp_path, d2, _sample_rows())
    _mk_dedup(tmp_path, d2, _sample_passes())
    _wj(audit_dir / ("%s.json" % d2), {
        "date": d2, "counts": {"保留": 28, "可留": 3, "噪声": 2, "未判": 0},
        "noise_rate_pct": 6.06, "alert": {"level": "red"},
        "attribution": {"counts_by_category": {"评论/观点": 1, "海外招聘": 1}},
    })
    _wj(tmp_path / "data" / "theme_next_day" / ("%s.json" % d2),
        {"themes": 2, "distribution": {"amplified": 1, "flat": 1, "absent": 0}})

    doc = mod.run_week(d2, root=tmp_path, dates=[d1, d2], log=lambda s: None)
    assert doc is not None
    assert (tmp_path / "data" / "news_audit" / "weekly_2027-01-05.json").is_file()
    assert [x["date"] for x in doc["days"]] == [d1, d2]
    assert doc["days"][0]["day_metrics_source"] == "audit_file"
    assert doc["days"][1]["day_metrics_source"] == "recomputed"
    s = doc["summary"]
    assert s["noise"]["judged_total"] == 66 and s["noise"]["noise_total"] == 3
    assert s["noise"]["rate_pct"] == 4.55
    assert s["noise"]["red_days"] == [d2]
    assert s["noise"]["counts_by_category"] == {"评论/观点": 2, "海外招聘": 1}
    assert s["fill"]["days_with_fill"] == 2
    assert s["fill"]["finance_meet_5_of_8_days"] == 1
    assert s["fill"]["finance_by_day"] == {d1: 8, d2: 4}
    assert (s["gate"]["G_total"], s["gate"]["H_total"], s["gate"]["T_total"]) == (4, 2, 2)
    assert (s["rumor"]["rumor_total"], s["rumor"]["passed_total"], s["rumor"]["pct"]) == (2, 8, 25.0)
    assert (s["tradability_missing"]["rows_total"], s["tradability_missing"]["missing_total"]) == (10, 4)
    assert s["dedup"]["topic_dedup_same_total"] == 6
    assert s["dedup"]["keep_extra_hits_total"] == 2
    assert (s["score_compare"]["old_pass_total"], s["score_compare"]["now_pass_total"]) == (10, 8)
    assert s["theme_next_day"]["days_with_file"] == 1
    assert s["theme_next_day"]["distribution_total"] == {"amplified": 1, "flat": 1, "absent": 0}
    miss = {m["date"]: m["missing"] for m in doc["missing"]}
    assert miss == {d1: ["theme_next_day"]}


def test_last_sessions_skips_weekend_and_holiday():
    mod = _mod()
    # 2027-01-01 元旦休市、01-02/03 周末 → 往前两个交易日为 12-30、12-31
    assert mod.last_sessions("2027-01-03", 2) == ["2026-12-30", "2026-12-31"]
    assert mod.last_sessions("2027-01-10", 5) == ["2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08"]
