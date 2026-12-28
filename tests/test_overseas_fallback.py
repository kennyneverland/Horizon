# -*- coding: utf-8 -*-
"""外盘参考：实时出报路 2026-12-28 去掉东财 push2，改新浪主路 + 雅虎兜底。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "_lianban_extra_overseas_fallback", ROOT / "scripts" / "lianban_extra.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_live_sina_fills_all_asia(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "_twse_asia", lambda: {"name": "台湾加权", "pct": "+2.12%", "up": True})
    monkeypatch.setattr(
        mod,
        "_asia_sina",
        lambda missing: [
            {"name": "恒指", "pct": "-0.77%", "up": False},
            {"name": "恒科", "pct": "-1.10%", "up": False},
            {"name": "日经", "pct": "-0.28%", "up": False},
            {"name": "韩国", "pct": "+0.59%", "up": True},
        ],
    )

    def no_yahoo(missing):
        raise AssertionError("新浪已补齐，不该再走雅虎")

    monkeypatch.setattr(mod, "_asia_yahoo", no_yahoo)
    monkeypatch.setattr(mod, "_us_overseas", lambda date="": [])
    group = mod.fetch_overseas("")[0]
    names = [x["name"] for x in group["items"]]
    assert names == ["恒指", "恒科", "日经", "韩国", "台湾加权"]


def test_live_sina_then_yahoo_fallback(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "_twse_asia", lambda: {"name": "台湾加权", "pct": "+2.12%", "up": True})
    monkeypatch.setattr(
        mod,
        "_asia_sina",
        lambda missing: [
            {"name": "恒指", "pct": "-0.77%", "up": False},
            {"name": "恒科", "pct": "-1.10%", "up": False},
        ],
    )
    yahoo_calls = []

    def fake_yahoo(missing):
        yahoo_calls.append(list(missing))
        return [
            {"name": "日经", "pct": "-0.28%", "up": False},
            {"name": "韩国", "pct": "+0.59%", "up": True},
        ]

    monkeypatch.setattr(mod, "_asia_yahoo", fake_yahoo)
    monkeypatch.setattr(mod, "_us_overseas", lambda date="": [])
    group = mod.fetch_overseas("")[0]
    names = [x["name"] for x in group["items"]]
    assert names == ["恒指", "恒科", "日经", "韩国", "台湾加权"]
    assert yahoo_calls == [["日经", "韩国"]]


def test_live_asia_never_calls_eastmoney_push2(monkeypatch):
    mod = _load()

    def fail(*args, **kwargs):
        raise AssertionError("实时亚太不该再调东财 push2")

    monkeypatch.setattr(mod, "_overseas_get", fail)
    monkeypatch.setattr(mod, "_twse_asia", lambda: {"name": "台湾加权", "pct": "+2.12%", "up": True})
    monkeypatch.setattr(
        mod,
        "_asia_sina",
        lambda missing: [
            {"name": "恒指", "pct": "-0.77%", "up": False},
            {"name": "恒科", "pct": "-1.10%", "up": False},
            {"name": "日经", "pct": "-0.28%", "up": False},
            {"name": "韩国", "pct": "+0.59%", "up": True},
        ],
    )
    monkeypatch.setattr(mod, "_us_overseas", lambda date="": [])
    group = mod.fetch_overseas("")[0]
    names = [x["name"] for x in group["items"]]
    assert names == ["恒指", "恒科", "日经", "韩国", "台湾加权"]
