# -*- coding: utf-8 -*-
"""C1 对拍补修：_bars_ths_sdk 必须用 USHA/USZA/USTM 完整代码调 thsdk.klines。"""
import sys
import types


def test_bars_ths_sdk_uses_full_ths_code(monkeypatch):
    from src.processing import price_stage as ps

    calls = []

    class FakeRow:
        def __init__(self, d):
            self.d = d

        def to_dict(self):
            return self.d

    fake = types.SimpleNamespace(
        klines=lambda full, count, adjust, interval: calls.append((full, adjust)) or [
            FakeRow({"time": "2026-12-29", "close": 104.0})
        ]
    )
    monkeypatch.setitem(sys.modules, "thsdk", fake)
    dates, closes, reason = ps._bars_ths_sdk("000596")
    assert calls == [("USZA000596", "forward")]
    assert dates == ["20261229"] and closes == [104.0] and reason == "ok"
