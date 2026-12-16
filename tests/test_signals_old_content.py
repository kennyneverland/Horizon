# -*- coding: utf-8 -*-
"""最新大盘信号：旧内容重新组合不算更新，整块不出（2026-12-16）。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "_post_market_signal_old", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod

ROW_A = {"chip": "🔴 大盘跌势延续 · 二次破位", "text": "创业板(12-04起) 二次破位形态成立。"}
ROW_B = {"chip": "❄️ 游资资金面防守提示", "text": "游资出手强度与涨停情绪同处历史低位区。"}
ROW_C = {"chip": "🔵 科创超跌观察 · 连续大跌形态", "text": "科创50(11-16起) 出现连续大跌形态。"}


def _write(tmp_path, mod, name, rows):
    doc = {
        "fingerprint": mod._signal_fingerprint(rows),
        "shown_on": name[:10],
        "recorded_at": name[:10] + "T18:33:00+08:00",
        "rows": rows,
    }
    (tmp_path / (name + ".json")).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def test_recombined_old_rows_are_hidden(tmp_path, monkeypatch):
    mod = _load()
    # 11-20 出过游资行；上一版 12-07 只有大盘行
    _write(tmp_path, mod, "2026-11-20_183304", [ROW_B])
    _write(tmp_path, mod, "2026-12-07_183304", [ROW_A])
    monkeypatch.setattr(mod, "SIGNAL_DIR", tmp_path)
    monkeypatch.setattr(mod, "_shanghai_today", lambda: "2026-12-17")
    # 今天页面给两行：与上一版指纹不同，但两行都出过 → 旧内容，整块不出、不记版本
    assert mod._select_signals([ROW_A, ROW_B], "2026-12-17") == []
    assert not list(tmp_path.glob("2026-12-17_*.json"))


def test_row_never_published_is_shown_and_recorded(tmp_path, monkeypatch):
    mod = _load()
    _write(tmp_path, mod, "2026-11-20_183304", [ROW_B])
    _write(tmp_path, mod, "2026-12-07_183304", [ROW_A])
    monkeypatch.setattr(mod, "SIGNAL_DIR", tmp_path)
    monkeypatch.setattr(mod, "_shanghai_today", lambda: "2026-12-17")
    assert mod._select_signals([ROW_A, ROW_C], "2026-12-17") == [ROW_A, ROW_C]
    assert list(tmp_path.glob("2026-12-17_*.json"))
