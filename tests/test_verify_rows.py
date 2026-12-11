# -*- coding: utf-8 -*-
"""六字段回填口径：行情与业绩对每只推荐票都有，龙虎榜专属字段只给上榜票。

2026-12-11 验收偏差 2：``_save_verify_rows`` 原先把四个字段一律从龙虎榜条目取
（``ref = lhb.get(code)``），12 只推荐票里 7 只全空；``vol_vs_ma20``、席位类型／
占比、营收净利同比与毛利率在落盘文件里根本没有字段。

现在的口径：
  · 换手率、量比、今日量/20 日均量、营收同比、净利同比、毛利率 —— 按代码取，
    每只推荐票都回填，与是否上龙虎榜无关；
  · 净额、净买/流通市值、席位类型、席位买入占比 —— 只有上榜票有，未上榜写
    ``null`` 并标 ``lhb_listed=false``，不写空字符串；
  · 取不到就写 ``null``，不填 0，也不拿别的票的值顶替。
"""

from __future__ import annotations

import json
import sys
import types

import pytest

import scripts.post_market as pm

DATE = "2026-12-11"


def _payload():
    return {
        "date": DATE,
        "lhb": {
            "items": [
                {
                    "code": "000001",
                    "name": "甲",
                    "net": "+1.20亿",
                    "net_pct_fmcap": "+0.50%",
                    "seat_kind": "机构",
                    "seat_buy_pct": "12.30%",
                }
            ]
        },
    }


def _read():
    return {
        "focus": {
            "主线": [
                {
                    "theme": "芯片",
                    "stocks": [
                        {"name": "甲", "code": "000001", "theme_flag": ""},
                        {"name": "乙", "code": "000002", "theme_flag": "外溢自 芯片"},
                    ],
                }
            ]
        }
    }


QUOTES = {
    "000001": {"turnover": 3.21, "vol_ratio": 1.55, "vol_hand": 200000.0,
               "fmcap_yi": 100.0, "date": DATE},
    "000002": {"turnover": 0.88, "vol_ratio": 0.76, "vol_hand": 50000.0,
               "fmcap_yi": 30.0, "date": DATE},
}

BOOKS = {
    "000001": {"report": "2026-09-30", "ystz": 12.3, "sjltz": -5.6, "xsmll": 31.2},
    "000002": {"report": "2026-09-30", "ystz": -3.1, "sjltz": -18.4, "xsmll": 15.0},
}


def _run(tmp_path, monkeypatch, *, quotes=QUOTES, books=BOOKS, ma=100000.0):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pm, "_quote_extras", lambda codes: quotes)
    monkeypatch.setattr(pm, "_vol_ma20", lambda code, date: ma)
    monkeypatch.setitem(
        sys.modules, "fundamentals", types.SimpleNamespace(load_or_fetch=lambda: books)
    )
    pm._save_verify_rows(_payload(), _read())
    path = tmp_path / "data" / "verify" / f"{DATE}.json"
    return json.loads(path.read_text(encoding="utf-8"))["rows"]


def test_quote_and_book_fields_cover_every_pick(tmp_path, monkeypatch):
    rows = _run(tmp_path, monkeypatch)
    assert len(rows) == 2
    by_code = {r["code"]: r for r in rows}
    for code in ("000001", "000002"):
        r = by_code[code]
        assert r["turnover"] == ("3.21%" if code == "000001" else "0.88%")
        assert r["vol_ratio"] == ("1.55" if code == "000001" else "0.76")
        # 200000 / 100000 = 2.00，50000 / 100000 = 0.50
        assert r["vol_vs_ma20"] == ("2.00" if code == "000001" else "0.50")
        assert r["rev_yoy"] is not None
        assert r["profit_yoy"] is not None
        assert r["gross_margin"] is not None
        assert r["report"] == "2026-09-30"


def test_lhb_fields_only_for_listed_picks(tmp_path, monkeypatch):
    rows = _run(tmp_path, monkeypatch)
    by_code = {r["code"]: r for r in rows}
    listed = by_code["000001"]
    assert listed["lhb_listed"] is True
    assert listed["net"] == "+1.20亿"
    assert listed["net_pct_fmcap"] == "+0.50%"
    assert listed["seat_kind"] == "机构"
    assert listed["seat_buy_pct"] == "12.30%"

    other = by_code["000002"]
    assert other["lhb_listed"] is False
    # null 而不是空字符串：读者要能分清「没有这个数」与「数是 0」。
    for key in ("net", "net_pct_fmcap", "seat_kind", "seat_buy_pct"):
        assert other[key] is None, key


def test_missing_quote_writes_null_not_zero(tmp_path, monkeypatch):
    """行情接口没给这只票时，字段是 null，不是 0 或空串。"""
    rows = _run(tmp_path, monkeypatch, quotes={})
    for r in rows:
        assert r["turnover"] is None
        assert r["vol_ratio"] is None
        assert r["vol_vs_ma20"] is None
        assert r["turnover"] != ""


def test_no_focus_rows_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pm._save_verify_rows({"date": DATE}, {"focus": {}})
    assert not (tmp_path / "data" / "verify" / f"{DATE}.json").exists()
