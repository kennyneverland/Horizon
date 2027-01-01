# -*- coding: utf-8 -*-
"""2027-01-01：休市日档案不进推荐票回验宽表（宽表只收交易日档案）。

01-01 元旦按计划出版了早报，留下 data/morning_history/2027-01-01.json 与当日
影子记录；该日没有 K 线，进宽表只会是一批全空涨跌的行。判据与早报命中率回填
共用 market_calendar.is_session，三类来源（晚报明日关注、早报、影子记录）都过滤。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import backfill as bf  # noqa: E402
from src.processing import market_calendar  # noqa: E402


def _morning(path, day, code="300324"):
    d = path / "data" / "morning_history"
    d.mkdir(parents=True, exist_ok=True)
    doc = {"date": day, "items": [{"themes": [{"name": "测试题材", "members": [f"旋极信息({code})"]}]}]}
    (d / f"{day}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _shadow(path, rows):
    d = path / "log"
    d.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    (d / "gate_shadow.jsonl").write_text(body, encoding="utf-8")


def test_is_session_shared_rule():
    assert market_calendar.is_session("2026-12-31") is True
    assert market_calendar.is_session("2027-01-01") is False  # 元旦，周五
    assert market_calendar.is_session("2027-01-02") is False  # 周六
    assert market_calendar.is_session("2027-01-04") is True


def test_backfill_skips_holiday_archives(tmp_path, monkeypatch):
    monkeypatch.setattr(bf, "ROOT", tmp_path)
    _morning(tmp_path, "2026-12-31")
    _morning(tmp_path, "2027-01-01")
    _shadow(tmp_path, [
        {"date": "2026-12-31", "code": "300324", "tier": "主线", "theme": "测试题材"},
        {"date": "2027-01-01", "code": "300324", "tier": "主线", "theme": "测试题材"},
    ])
    rows = bf._collect("2026-12-31", "2027-01-04")
    dates = sorted({r["date"] for r in rows})
    assert dates == ["2026-12-31"]
    assert {r["source"] for r in rows} == {"早报", "影子记录"}
