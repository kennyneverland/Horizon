# -*- coding: utf-8 -*-
"""行业板块按数字 id 直取：不给 --block-id 才走名称解析。

2026-12-12 实测：resolve_block 对行业板块名（URFI881xxx）一律 query_failed，
概念（URFI885/886）正常。行业块因此只能按内部数字 id 取，这里锁住这条分支。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from build_ths_members import fetch  # noqa: E402


class _Sec:
    def __init__(self, full_code: str, name: str):
        self.full_code = full_code
        self.name = name


class _Res:
    def __init__(self, rows, total):
        self.securities = rows
        self.total_count = total


class _FakeSDK:
    """记录调用参数的假 SDK。"""

    def __init__(self, pages, total):
        self.pages = pages
        self.total = total
        self.calls = []
        self.resolve_calls = []

    def resolve_block(self, name):
        self.resolve_calls.append(name)
        raise AssertionError("给了 block_id 就不该再走名称解析")

    def block_constituents(self, block, start=0, count=100):
        self.calls.append((block, start, count))
        return _Res(self.pages[start:start + count], self.total)


def test_block_id_skips_resolve():
    sdk = _FakeSDK([_Sec("USHA600519", "贵州茅台"), _Sec("USZA000858", "五 粮 液")], 2)
    members = fetch(sdk, "白酒", 48259)
    assert sdk.resolve_calls == []
    assert sdk.calls[0][0] == 48259
    assert [m["code"] for m in members] == ["600519.SH", "000858.SZ"]


def test_no_block_id_still_resolves():
    class _SDK(_FakeSDK):
        def resolve_block(self, name):
            self.resolve_calls.append(name)
            return {"id": 51111, "name": name}

    sdk = _SDK([_Sec("USHA600519", "贵州茅台")], 1)
    members = fetch(sdk, "猪肉")
    assert sdk.resolve_calls == ["猪肉"]
    assert sdk.calls[0][0] == 51111
    assert members[0]["code"] == "600519.SH"


def test_non_a_share_rows_dropped():
    sdk = _FakeSDK(
        [
            _Sec("USHA600519", "贵州茅台"),
            _Sec("USHK00700", "腾讯控股"),
            _Sec("USZA000858", "五 粮 液"),
            _Sec("USTM920640", "北交所样本"),
        ],
        4,
    )
    members = fetch(sdk, "白酒", 48259)
    assert [m["code"] for m in members] == ["600519.SH", "000858.SZ", "920640.BJ"]


def test_pagination_follows_total():
    rows = [_Sec(f"USHA60{i:04d}", f"票{i}") for i in range(250)]
    sdk = _FakeSDK(rows, 250)
    members = fetch(sdk, "某概念", 12345)
    assert len(members) == 250
    assert [c[1] for c in sdk.calls] == [0, 100, 200]
