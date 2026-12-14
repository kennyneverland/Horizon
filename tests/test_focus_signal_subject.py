"""signal 剔名后缺主语，要用本条票池第一只票名补回（2026-12-14）。

12-14 主线「机器人概念」原句「华新精科若无法晋级5板，则需警惕板块退潮风险。」
经 ``_prune_focus_signal_names`` 剔掉票池外的「华新精科」后成了
「若无法晋级5板，则需警惕板块退潮风险。」——剔名是对的，但句子断了主语。
12-11 已有 4 处同类。补主语只动 signal、不碰 stocks，并与剔名一起落盘留痕。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_focus_signal_subject", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _payload(day="2026-12-14", lhb_names=()):
    return {
        "kpi": {"date": day},
        "lhb": {"items": [{"name": n} for n in lhb_names]},
    }


def _read(signal, stocks, theme="机器人概念", bucket="主线"):
    return {
        "focus": {
            bucket: [
                {
                    "theme": theme,
                    "signal": signal,
                    "stocks": [{"name": n} for n in stocks],
                }
            ]
        }
    }


def _signal(read, bucket="主线"):
    return read["focus"][bucket][0]["signal"]


def test_pruned_signal_gets_first_stock_as_subject(post_market, tmp_path, monkeypatch):
    """12-14 原样样本：华新精科被剔名后，用本条第一只票华翔股份补回主语。"""
    monkeypatch.chdir(tmp_path)
    payload = _payload(lhb_names=["华新精科"])
    read = _read(
        "华新精科若无法晋级5板，则需警惕板块退潮风险。",
        ["华翔股份", "艾芬达", "景业智能"],
    )
    post_market._prune_focus_signal_names(payload, read)
    assert _signal(read) == "华翔股份若无法晋级5板，则需警惕板块退潮风险。"
    disk = json.loads(
        (tmp_path / "data" / "focus_prune" / "2026-12-14.json").read_text(encoding="utf-8")
    )
    assert disk["dropped"][0]["names"] == ["华新精科"]
    assert disk["dropped"][0]["signal_after"] == "若无法晋级5板，则需警惕板块退潮风险。"
    assert disk["subject_filled"][0]["subject"] == "华翔股份"
    assert disk["subject_filled"][0]["signal_before"] == "若无法晋级5板，则需警惕板块退潮风险。"
    assert disk["subject_filled"][0]["signal_after"] == "华翔股份若无法晋级5板，则需警惕板块退潮风险。"


def test_model_omitted_subject_also_filled(post_market, tmp_path, monkeypatch):
    """没有可剔的名字、模型自己漏写主语时，同样补本条第一只票名。"""
    monkeypatch.chdir(tmp_path)
    read = _read("若无法晋级5板，则需警惕板块退潮风险。", ["华翔股份", "艾芬达"])
    post_market._prune_focus_signal_names(_payload(), read)
    assert _signal(read) == "华翔股份若无法晋级5板，则需警惕板块退潮风险。"


def test_signal_with_own_stock_untouched(post_market, tmp_path, monkeypatch):
    """句子里仍有本条票池的票名时视为已有主语，一个字不改。"""
    monkeypatch.chdir(tmp_path)
    read = _read("断板后看峨眉山A能否接力", ["西安饮食", "峨眉山A"], theme="旅游")
    post_market._prune_focus_signal_names(_payload(), read)
    assert _signal(read) == "断板后看峨眉山A能否接力"


def test_signal_already_subject_untouched(post_market, tmp_path, monkeypatch):
    """已带主语的不补、不写留痕文件。"""
    monkeypatch.chdir(tmp_path)
    read = _read("望变电气若维持强势且板块内新增涨停超过2家，则确认为新支线。", ["望变电气"])
    post_market._prune_focus_signal_names(_payload(), read)
    assert _signal(read) == "望变电气若维持强势且板块内新增涨停超过2家，则确认为新支线。"
    assert not (tmp_path / "data" / "focus_prune" / "2026-12-14.json").exists()


def test_no_own_stocks_no_fill(post_market, tmp_path, monkeypatch):
    """本条票池为空时不补主语，也不凭空造名字。"""
    monkeypatch.chdir(tmp_path)
    read = _read("若无法晋级5板，则需警惕板块退潮风险。", [])
    post_market._prune_focus_signal_names(_payload(), read)
    assert _signal(read) == "若无法晋级5板，则需警惕板块退潮风险。"
