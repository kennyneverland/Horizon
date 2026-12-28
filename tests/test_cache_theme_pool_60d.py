# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cache_theme_pool_60d as mod  # noqa: E402


def _bars(n: int = 60):
    return [[f"2026-01-{i:02d}", 1.0, 1.1, 0.9, 1.05, 100.0] for i in range(n)]


def _pool(tmp_path: Path, codes):
    pool = {
        "themes": {
            "t": {
                "members": [{"code": c, "name": f"N{c}"} for c in codes]
            }
        }
    }
    path = tmp_path / "pool.json"
    path.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
    return path


def _setup(tmp_path, monkeypatch, codes, key="test-key"):
    monkeypatch.setattr(mod, "POOL_PATH", _pool(tmp_path, codes))
    monkeypatch.setattr(mod, "CACHE_PATH", tmp_path / "members_60d.json")
    monkeypatch.setattr(
        mod, "_denominator", lambda codes, names: {
            "theme_pool_members": len(codes), "stock_concepts": len(codes), "diff": []
        }
    )
    monkeypatch.setattr(mod, "_fetch_tencent", lambda code: [])
    monkeypatch.setattr(mod, "time", type("T", (), {"sleep": staticmethod(lambda s: None), "monotonic": staticmethod(lambda: 0.0)}))
    if key is None:
        monkeypatch.delenv("HITHINK_FINANCE_API_KEY", raising=False)
    else:
        monkeypatch.setenv("HITHINK_FINANCE_API_KEY", key)


def test_thscode_exchange_suffix():
    assert mod._thscode("600519") == "600519.SH"
    assert mod._thscode("000001") == "000001.SZ"
    assert mod._thscode("830799") == "830799.BJ"
    assert mod._thscode("920001") == "920001.BJ"


def test_bars_from_ths_parses_and_truncates():
    rows = [
        {
            "date_ms": 1766678400000 + i * 86400000,
            "open_price": 1.0,
            "high_price": 1.1,
            "low_price": 0.9,
            "close_price": 1.05,
            "volume": 100.0,
        }
        for i in range(70)
    ]
    bars = mod._bars_from_ths(rows)
    assert len(bars) == 60
    assert bars[0][1:] == [1.0, 1.1, 0.9, 1.05, 100.0]
    assert bars[-1][0] > bars[0][0]


def test_missing_key_fails_without_writing(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["600519"], key=None)
    assert mod.main(["--limit", "1"]) == 1
    assert not (tmp_path / "members_60d.json").exists()


def test_batch_success_then_resume_skips_covered(tmp_path, monkeypatch):
    codes = [f"0000{i:02d}" for i in range(1, 13)]
    _setup(tmp_path, monkeypatch, codes)
    calls = []

    def fake_batch(batch, key, start, end):
        calls.append(list(batch))
        return {c: _bars() for c in batch}

    monkeypatch.setattr(mod, "_fetch_ths_batch", fake_batch)
    assert mod.main(["--batch", "5"]) == 2
    assert len(calls) == 1
    assert json.loads((tmp_path / "members_60d.json").read_text(encoding="utf-8"))["covered"] == 5

    assert mod.main(["--batch", "5"]) == 2
    assert json.loads((tmp_path / "members_60d.json").read_text(encoding="utf-8"))["covered"] == 10

    assert mod.main(["--batch", "5"]) == 0
    doc = json.loads((tmp_path / "members_60d.json").read_text(encoding="utf-8"))
    assert doc["covered"] == 12
    assert all(v == "ths_financial" for v in doc["sources"].values())

    before = len(calls)
    assert mod.main(["--batch", "5"]) == 0
    assert len(calls) == before


def test_batch_failure_falls_back_to_tencent(tmp_path, monkeypatch):
    codes = ["600519", "000001"]
    _setup(tmp_path, monkeypatch, codes)

    def fail_batch(batch, key, start, end):
        raise mod.ThsBatchError("upstream 500")

    monkeypatch.setattr(mod, "_fetch_ths_batch", fail_batch)
    monkeypatch.setattr(mod, "_fetch_tencent", lambda code: _bars())
    assert mod.main(["--batch", "10"]) == 0
    doc = json.loads((tmp_path / "members_60d.json").read_text(encoding="utf-8"))
    assert doc["covered"] == 2
    assert set(doc["sources"].values()) == {"tencent_qfq"}
    assert doc["stats"]["tencent_fallback"] == 2


def test_three_429_stops_and_writes_partial(tmp_path, monkeypatch):
    codes = ["600519", "000001"]
    _setup(tmp_path, monkeypatch, codes)

    def rate_limited(batch, key, start, end):
        raise mod.ThsRateLimit("HTTP 429")

    monkeypatch.setattr(mod, "_fetch_ths_batch", rate_limited)
    assert mod.main(["--batch", "10"]) == 2
    doc = json.loads((tmp_path / "members_60d.json").read_text(encoding="utf-8"))
    assert doc["stopped_reason"] == "429"
    assert doc["stats"]["rate_limited_429"] == 3


def test_invalid_key_2001_stops_without_writing(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["600519"])

    def invalid(batch, key, start, end):
        raise mod.ThsKeyError("code=2001")

    monkeypatch.setattr(mod, "_fetch_ths_batch", invalid)
    assert mod.main(["--batch", "10"]) == 1
    assert not (tmp_path / "members_60d.json").exists()


def test_same_day_resume_refreshes_codes_not_yet_refreshed_today(tmp_path, monkeypatch):
    """2026-12-28 回归：当天首趟只刷了前 5 只（built_at 已写成今天），
    第二趟不能因为 built_at 是今天就把昨日已有 60 根线、今天还没刷过的票跳过。"""
    from datetime import datetime, timedelta, timezone

    # 2026-12-29：同一天续跑用例依赖「今天」，日期写死会在次日失效，改为动态取北京今天。
    today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    codes = [f"0000{i:02d}" for i in range(1, 13)]
    _setup(tmp_path, monkeypatch, codes)
    cache = tmp_path / "members_60d.json"
    cache.write_text(
        json.dumps(
            {
                "schema": 2,
                "built_at": f"{today}T09:00:00+08:00",
                "refreshed_date": today,
                "attempted_date": today,
                "bars": {c: _bars() for c in codes},
                "sources": {c: "tencent_qfq" for c in codes},
                "refreshed": codes[:5],
                "attempted": codes[:5],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    calls = []

    def fake_batch(batch, key, start, end):
        calls.append(list(batch))
        return {c: _bars() for c in batch}

    monkeypatch.setattr(mod, "_fetch_ths_batch", fake_batch)
    assert mod.main(["--batch", "5"]) == 2
    assert calls == [codes[5:10]]
    doc = json.loads(cache.read_text(encoding="utf-8"))
    assert all(doc["sources"][c] == "ths_financial" for c in codes[5:10])
    assert all(doc["sources"][c] == "tencent_qfq" for c in codes[10:])
