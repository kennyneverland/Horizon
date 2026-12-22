# -*- coding: utf-8 -*-
"""2026-12-22 审计 P1-3：成交额方向词与量差同号——提示词约束 + 代码只报不改。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import post_market as pm  # noqa: E402


def test_prompt_rule_present():
    src = (ROOT / "scripts" / "post_market.py").read_text(encoding="utf-8")
    assert "成交额方向词只能用符号定" in src
    assert "为正只能写「放量」、为负只能写「缩量」" in src
    assert "缩量分化" in src


def test_guard_warns_on_contradiction(monkeypatch, capsys):
    monkeypatch.setattr(
        pm, "build_model_input", lambda payload: {"breadth": {"turnover_change": "较前日 +741亿"}}
    )
    read = {"sections": [{"h": "盘面总结", "p": "资金面呈现缩量分化，涨跌比跌破 50%"}]}
    pm._check_turnover_wording({}, read)
    err = capsys.readouterr().err
    assert "正文却写「缩量」" in err


def test_guard_silent_when_consistent(monkeypatch, capsys):
    monkeypatch.setattr(
        pm, "build_model_input", lambda payload: {"breadth": {"turnover_change": "较前日 +741亿"}}
    )
    read = {"sections": [{"h": "盘面总结", "p": "放量下跌，资金分化"}]}
    pm._check_turnover_wording({}, read)
    assert capsys.readouterr().err == ""
