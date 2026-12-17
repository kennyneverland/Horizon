# -*- coding: utf-8 -*-
"""资金流向领涨股涨幅：同花顺批量行情补充。"""

from __future__ import annotations

import sys

import pytest

from src.processing import ths_quotes
import scripts.post_market as pm


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("sz300472", "USZA300472"),
        ("sh688210", "USHA688210"),
        ("sh600673", "USHA600673"),
        ("bj920876", "USTM920876"),
        ("600673", "USHA600673"),
        ("300472", "USZA300472"),
        ("920876", "USTM920876"),
        ("USZA300472", "USZA300472"),
        ("sz1", ""),
        ("", ""),
    ],
)
def test_ths_code_maps_market_prefix(raw, expected):
    assert ths_quotes.ths_code(raw) == expected


def test_fetch_leader_pct_batches_and_returns_six_digit_map(monkeypatch):
    calls = []

    class Row:
        def __init__(self, code, pct):
            self.code = code
            self.change_percent = pct

    class FakeThsdk:
        @staticmethod
        def auth():
            calls.append("auth")

        @staticmethod
        def a_share_quotes_by_code(codes, timeout=20.0):
            calls.append(tuple(codes))
            return [Row("300472", 19.9161), Row("603728", 10.0)]

    monkeypatch.setitem(sys.modules, "thsdk", FakeThsdk)
    out = ths_quotes.fetch_leader_pct(["sz300472", "sh603728", "sz300472"])
    assert out == {"300472": 19.92, "603728": 10.0}
    assert calls == ["auth", ("USZA300472", "USHA603728")]


def test_attach_leader_pct_fills_rows_and_is_idempotent(monkeypatch):
    bf = {
        "industry": [
            {"name": "机械设备", "leader": "ST新元", "leader_code": "sz300472"},
        ],
        "concept": [
            {"name": "机器人概念", "leader": "鸣志电器", "leader_code": "sh603728"},
        ],
    }
    monkeypatch.setattr(
        ths_quotes,
        "fetch_leader_pct",
        lambda codes, timeout=20.0: {"300472": 19.92, "603728": 10.0},
    )
    ths_quotes.attach_leader_pct(bf)
    assert bf["industry"][0]["leader_pct"] == 19.92
    assert bf["concept"][0]["leader_pct"] == 10.0
    assert bf["leader_pct_source"] == "ths"
    assert bf["leader_pct_matched"] == 2
    assert bf["leader_pct_requested"] == 2
    # 幂等：已带 source 的表不再请求
    monkeypatch.setattr(
        ths_quotes,
        "fetch_leader_pct",
        lambda *a, **k: pytest.fail("不应重复请求"),
    )
    ths_quotes.attach_leader_pct(bf)


def test_attach_leader_pct_degrades_without_blocking(monkeypatch):
    bf = {"industry": [{"name": "机械设备", "leader": "ST新元", "leader_code": "sz300472"}]}

    def boom(*args, **kwargs):
        raise RuntimeError("ths down")

    monkeypatch.setattr(ths_quotes, "fetch_leader_pct", boom)
    ths_quotes.attach_leader_pct(bf)
    assert bf["industry"][0]["leader_pct"] is None
    assert bf["leader_pct_source"] == ""
    assert "ths down" in bf["leader_pct_error"]


def test_attach_board_flow_enriches_leader_pct(monkeypatch):
    bf = {
        "source": "lianban",
        "date": "2026-12-18",
        "status": "closed",
        "industry": [
            {"name": "机械设备", "leader": "ST新元", "leader_code": "sz300472"},
        ],
        "concept": [],
        "missing_fields": [],
    }
    monkeypatch.setattr(pm, "fetch_board_flow", lambda: bf)
    monkeypatch.setattr(
        pm.ths_quotes,
        "fetch_leader_pct",
        lambda codes, timeout=20.0: {"300472": 19.92},
    )
    payload = {}
    pm._attach_board_flow(payload, "2026-12-18")
    row = payload["extra"]["board_flow"]["industry"][0]
    assert row["leader_pct"] == 19.92
    assert payload["extra"]["board_flow"]["leader_pct_source"] == "ths"
