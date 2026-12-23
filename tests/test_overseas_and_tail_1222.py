# -*- coding: utf-8 -*-
"""2026-12-22 审计 P1-5（外盘方向词分开说美股/亚太）与 P2-2（尾盘Δ 缺值标「—」）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_overseas_verdict_separates_us_and_asia():
    src = (ROOT / "scripts" / "post_market_page.py").read_text(encoding="utf-8")
    assert "外盘{us_desc}" not in src
    assert 'parts.append(f"美股{us_desc}")' in src
    assert 'parts.append(f"亚太{ap_desc}")' in src
    assert 'A股与{name}' in src


def test_tail_delta_always_printed_with_dash():
    src = (ROOT / "scripts" / "post_market.py").read_text(encoding="utf-8")
    assert 'if isinstance(r.get("tail_delta"), (int, float)):' not in src
    assert "else '—'}" in src
    page = (ROOT / "scripts" / "lianban_extra.py").read_text(encoding="utf-8")
    assert 'if isinstance(r.get("tail_delta"), (int, float)):' not in page
    assert 'bits.append("尾盘Δ " + _yi(r.get("tail_delta")))' in page


def test_turnover_guard_ignores_conditional_stock_phrase(monkeypatch, capsys):
    import scripts.post_market as pm

    monkeypatch.setattr(
        pm, "build_model_input", lambda payload: {"breadth": {"turnover_change": "-1230亿"}}
    )
    pm._check_turnover_wording({}, {"t": "全场缩量；天味食品若放量站上均线密集区，则启动；否则继续横盘。"})
    assert "正文却写" not in capsys.readouterr().err
    pm._check_turnover_wording({}, {"t": "今日放量下跌"})
    assert "正文却写" in capsys.readouterr().err
