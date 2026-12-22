# -*- coding: utf-8 -*-
"""2026-12-22 审计 P1-1：炸板率全页只认一个口径——炸板 ÷ (涨停 + 炸板)。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import post_market as pm  # noqa: E402


def test_rate_from_components():
    # 12-22 卡面：涨停 32、炸板 28 → 28 ÷ 60 = 46.7%
    assert pm._zhaban_rate_pct(32, 28) == 46.7
    assert round(46.7 - 26.5, 1) == 20.2


def test_rate_missing_returns_none():
    assert pm._zhaban_rate_pct(None, 28) is None
    assert pm._zhaban_rate_pct(0, 0) is None
    assert pm._zhaban_rate_pct("", "") is None


def test_third_party_self_reported_rate_not_fed_to_model():
    src = (ROOT / "scripts" / "post_market.py").read_text(encoding="utf-8")
    assert 'float(zb_rate.group(1))' not in src
    assert '"zhaban_rate_pct": zb_today' in src
    assert '不得自己另算，也不得引用第三方复盘里的炸板率' in src
