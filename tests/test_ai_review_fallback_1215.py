# -*- coding: utf-8 -*-
"""2026-12-15：AI 复盘抓取改走 MCP 兜底，且 18:30 非 final 正文也收。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402


@pytest.fixture(scope="module")
def pm():
    spec = importlib.util.spec_from_file_location("_pm_review_fallback", ROOT / "scripts" / "post_market.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _body(status: str = "active") -> dict:
    return {
        "status": status,
        "kpi": {"date": "2026-12-15", "adv": 2145, "dec": 3261, "limit_down": 31},
        "page": "https://lianban.net/days/2026-12-15.html",
        "updated_at": "2026-12-15T18:30:10+08:00",
        "ai_review": "涨停40家、跌停31家，上涨2145家、下跌3261家。",
    }


def test_check_day_requires_final_by_default():
    import lianban_extra as le

    assert le._check_day(_body("active"), "2026-12-15")["ok"] is False
    assert le._check_day(_body("final"), "2026-12-15")["ok"] is True


def test_check_day_accepts_non_final_when_allowed():
    import lianban_extra as le

    out = le._check_day(_body("active"), "2026-12-15", require_final=False)
    assert out["ok"] is True
    assert out["status"] == "active"
    # 日期/计数仍要校验：换一天不收
    bad = le._check_day(_body("active"), "2026-12-14", require_final=False)
    assert bad["ok"] is False


def test_review_fallback_accepts_verified_mcp_review(pm, monkeypatch):
    called = {}

    def fake(date, timeout=45.0, require_final=True):
        called["date"] = date
        called["require_final"] = require_final
        return {
            "ai_review": "涨停40家、跌停31家。",
            "date_verified": True,
            "date_check": {"ok": True, "reasons": []},
        }

    monkeypatch.setattr(pm, "mcp_review", fake)
    out = pm._review_fallback("2026-12-15")
    assert out["ai_review"] == "涨停40家、跌停31家。"
    assert called == {"date": "2026-12-15", "require_final": False}


def test_review_fallback_rejects_unverified(pm, monkeypatch):
    monkeypatch.setattr(
        pm,
        "mcp_review",
        lambda date, timeout=45.0, require_final=True: {
            "ai_review": "",
            "date_verified": False,
            "date_check": {"ok": False, "reasons": ["status=active"]},
        },
    )
    assert pm._review_fallback("2026-12-15") == {}
