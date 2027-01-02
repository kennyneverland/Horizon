# -*- coding: utf-8 -*-
"""2027-01-01 休市日档案在三个消费端的收口：共振新闻窗口、隔日回验、闸门指标样本。

01-01 早报留下的 data/news_pool/2027-01-01.json（643 条）、data/analysis/20270101.jsonl
（1 个被拦题材）、log/gate_shadow.jsonl（527 行），分别会被三处按「最近 N 个文件 /
最近一份早报 / 全部日期」读到；判据统一为 market_calendar.is_session。
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.processing import market_calendar, resonance  # noqa: E402


def test_is_session_holiday_boundary():
    assert market_calendar.is_session("2026-12-12") is False  # 周六
    assert market_calendar.is_session("2026-12-31") is True
    assert market_calendar.is_session("2027-01-01") is False  # 元旦，周五
    assert market_calendar.is_session("2027-01-04") is True


def _news(path, day, titles):
    d = path / "data" / "news_pool"
    d.mkdir(parents=True, exist_ok=True)
    doc = {"date": day, "items": [{"title": t, "excerpt": "", "url": "", "source": "测试"} for t in titles]}
    (d / f"{day}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def test_resonance_pool_skips_holiday_file(tmp_path):
    days = [
        "2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29",
        "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-04",
    ]
    for d in days:
        _news(tmp_path, d, [f"{d} 新闻"])
    rows = resonance.load_pool(tmp_path / "data" / "news_pool", days=7)
    got = sorted({r["date"] for r in rows})
    assert "2027-01-01" not in got
    # 窗口按交易日算：7 个交易日，12-24 不再被 01-01 挤出
    assert got == [
        "2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29",
        "2026-12-30", "2026-12-31", "2027-01-04",
    ]


def _post_market():
    import scripts.post_market as _pm  # noqa: F401 - 先把 scripts/ 加进 sys.path
    spec = importlib.util.spec_from_file_location("_post_market_holiday_0101", ROOT / "scripts" / "post_market.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_prev_analysis_day_skips_holiday(tmp_path, monkeypatch):
    d = tmp_path / "data" / "analysis"
    d.mkdir(parents=True)
    for k in ("20261212", "20261231", "20270101"):
        (d / f"{k}.jsonl").write_text(
            json.dumps({"id": "a", "gated": True, "themes": ["橡胶"]}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    monkeypatch.chdir(tmp_path)
    pm = _post_market()
    # 01-04 应回到 12-31，不取 01-01 元旦那份
    assert pm._prev_analysis_day("2027-01-04") == "20261231"
    # 01-01 当天同样跳过 01-01 自己
    assert pm._prev_analysis_day("2027-01-01") == "20261231"
    # 12-14 之前只有 12-12（周六）一份，跳过它就没有可用埋点
    assert pm._prev_analysis_day("2026-12-14") == ""


def _cgm():
    spec = importlib.util.spec_from_file_location("_compute_gate_metrics_holiday_0101", ROOT / "scripts" / "compute_gate_metrics.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gate_metrics_shadow_sample_skips_non_session(tmp_path):
    log = tmp_path / "gate_shadow.jsonl"
    rows = [
        {"date": "2026-12-12", "theme": "甲", "code": "000001", "tier": "carrier"},
        {"date": "2026-12-31", "theme": "甲", "code": "000001", "tier": "carrier"},
        {"date": "2027-01-01", "theme": "乙", "code": "000002", "tier": "carrier"},
        {"date": "2027-01-04", "theme": "乙", "code": "000002", "tier": "carrier"},
    ]
    log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    cgm = _cgm()
    by_date, skipped = cgm.load_shadow_rows(str(log), "2027-01-04")
    assert sorted(by_date) == ["2026-12-31", "2027-01-04"]
    assert skipped == ["2026-12-12", "2027-01-01"]
    # 截止日当天：01-04 之前的行不进样本
    by_date, skipped = cgm.load_shadow_rows(str(log), "2026-12-31")
    assert sorted(by_date) == ["2026-12-31"]
    assert skipped == ["2026-12-12"]
