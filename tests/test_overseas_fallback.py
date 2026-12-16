# -*- coding: utf-8 -*-
"""外盘参考：实时出报路上东财断连时的三级兜底（2026-12-16）。"""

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


def _boom(*args, **kwargs):
    raise OSError("Server disconnected without sending a response.")


def test_live_kline_fallback_fills_all(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "_overseas_get", _boom)
    monkeypatch.setattr(mod, "_twse_asia", lambda: {"name": "台湾加权", "pct": "+2.12%", "up": True})
    monkeypatch.setattr(
        mod,
        "_asia_kline_live",
        lambda missing: [
            {"name": "恒指", "pct": "-0.77%", "up": False},
            {"name": "恒科", "pct": "-1.10%", "up": False},
            {"name": "日经", "pct": "-0.28%", "up": False},
            {"name": "韩国", "pct": "+0.59%", "up": True},
        ],
    )

    def no_sina(missing):
        raise AssertionError("K 线已补齐，不该再走新浪")

    def no_yahoo(missing):
        raise AssertionError("K 线已补齐，不该再走雅虎")

    monkeypatch.setattr(mod, "_asia_sina", no_sina)
    monkeypatch.setattr(mod, "_asia_yahoo", no_yahoo)
    monkeypatch.setattr(mod, "_us_overseas", lambda date="": [])
    group = mod.fetch_overseas("")[0]
    names = [x["name"] for x in group["items"]]
    assert names == ["恒指", "恒科", "日经", "韩国", "台湾加权"]


def test_live_sina_then_yahoo_fallback(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "_overseas_get", _boom)
    monkeypatch.setattr(mod, "_twse_asia", lambda: {"name": "台湾加权", "pct": "+2.12%", "up": True})
    monkeypatch.setattr(mod, "_asia_kline_live", lambda missing: [])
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


def test_live_asia_no_fallback_when_eastmoney_ok(monkeypatch):
    mod = _load()
    raw = '{"data":{"diff":[{"f12":"HSI","f3":-77},{"f12":"HSTECH","f3":-110},{"f12":"N225","f3":-28},{"f12":"KS11","f3":59}]}}'
    monkeypatch.setattr(mod, "_overseas_get", lambda *a, **k: raw)
    monkeypatch.setattr(mod, "_twse_asia", lambda: {"name": "台湾加权", "pct": "+2.12%", "up": True})

    def fail(*args):
        raise AssertionError("东财正常时不该走兜底")

    monkeypatch.setattr(mod, "_asia_kline_live", fail)
    monkeypatch.setattr(mod, "_asia_sina", fail)
    monkeypatch.setattr(mod, "_asia_yahoo", fail)
    monkeypatch.setattr(mod, "_us_overseas", lambda date="": [])
    group = mod.fetch_overseas("")[0]
    names = [x["name"] for x in group["items"]]
    assert names == ["恒指", "恒科", "日经", "韩国", "台湾加权"]
