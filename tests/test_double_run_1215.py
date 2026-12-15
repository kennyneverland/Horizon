"""2026-12-15 晚报跑了两次（17:53 兜底 cron 延迟释放 + 18:30 准点 dispatch）后的修复。

- 监管异动名单上的票不再被「signal 点名补回票池」捞回来（华新精科）；
- 主线/活跃的主攻票必须是该题材当日成员，与页面同一张名单，落盘前就筛（新疆火炬）；
- 同一天重跑 verify 整份覆盖，不保留上一轮已不在名单里的票（我武生物）；
- post-market.yml 的 guard 设了 19-24 时间窗，19:00 前释放的 schedule 一律跳过。
"""
from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pm():
    spec = importlib.util.spec_from_file_location(
        "_post_market_double_run_1215", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _payload(day="2026-12-15"):
    return {
        "kpi": {"date": day},
        "regulatory": {"items": [{"name": "华新精科"}]},
        "theme_watch": [
            {
                "theme": "机器人概念",
                "members": [
                    {"name": "福莱新材", "board": "首板", "sub": "膜材料"},
                    {"name": "华新精科", "board": "", "sub": "人形机器人"},
                ],
            },
            {
                "theme": "天然气",
                "members": [{"name": "东方环宇", "board": "首板", "sub": "燃气"}],
            },
        ],
    }


def test_prune_does_not_refill_regulatory_name(pm, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "华新精科若无法晋级2板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "福莱新材", "role": "主攻", "tag": "首板 · 膜材料"}],
                }
            ]
        }
    }
    pm._prune_focus_signal_names(_payload(), read)
    item = read["focus"]["主线"][0]
    assert [s["name"] for s in item["stocks"]] == ["福莱新材"]
    assert "华新精科" not in item["signal"]
    assert item["signal"].startswith("福莱新材")


def test_drop_nonmember_focus_removes_nonmember_main_and_clears_signal(pm, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "天然气",
                    "signal": "新疆火炬（未在涨停池）若放量上攻，则确认能源线回暖。",
                    "stocks": [
                        {"name": "新疆火炬", "role": "主攻"},
                        {"name": "东方环宇", "role": "补涨"},
                    ],
                },
                {
                    "theme": "芯片",
                    "signal": "中旗新材若无法晋级，则需警惕板块退潮风险。",
                    "stocks": [{"name": "中旗新材", "role": "主攻"}],
                },
            ],
            "潜伏": [
                {
                    "theme": "特高压",
                    "signal": "长高电气若放量，则启动条件成立。",
                    "stocks": [{"name": "长高电气", "role": ""}],
                }
            ],
        }
    }
    pm._drop_nonmember_focus(_payload(), read)
    rows = {r["theme"]: r for r in read["focus"]["主线"]}
    # 天然气：新疆火炬不是成员被移出，只剩补涨 → 信号清空（页面不展示该主线块）
    assert [s["name"] for s in rows["天然气"]["stocks"]] == ["东方环宇"]
    assert rows["天然气"]["signal"] == ""
    # 芯片没有 theme_watch 卡片 → 不筛（fail-open）
    assert [s["name"] for s in rows["芯片"]["stocks"]] == ["中旗新材"]
    assert rows["芯片"]["signal"]
    # 潜伏不过滤
    assert read["focus"]["潜伏"][0]["stocks"][0]["name"] == "长高电气"


def test_drop_nonmember_focus_removes_empty_theme(pm, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "天然气",
                    "signal": "新疆火炬若放量上攻，则确认能源线回暖。",
                    "stocks": [{"name": "新疆火炬", "role": "主攻"}],
                }
            ]
        }
    }
    pm._drop_nonmember_focus(_payload(), read)
    assert read["focus"]["主线"] == []


def test_verify_rows_replace_on_same_day_rerun(pm, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    verify = tmp_path / "data" / "verify"
    verify.mkdir(parents=True)
    (verify / "2026-12-15.json").write_text(
        json.dumps({"rows": [{"date": "2026-12-15", "name": "我武生物", "code": "300357"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(pm, "_quote_extras", lambda codes: {})
    monkeypatch.setitem(sys.modules, "fundamentals", types.SimpleNamespace(load_or_fetch=lambda: {}))
    read = {
        "focus": {
            "潜伏": [
                {
                    "theme": "特高压",
                    "signal": "",
                    "stocks": [{"name": "长高电气", "code": "002452"}],
                }
            ]
        }
    }
    pm._save_verify_rows({"date": "2026-12-15"}, read)
    rows = json.loads((verify / "2026-12-15.json").read_text(encoding="utf-8"))["rows"]
    assert [r["name"] for r in rows] == ["长高电气"]


def test_post_market_guard_has_window():
    text = (ROOT / ".github" / "workflows" / "post-market.yml").read_text(encoding="utf-8")
    assert 'GUARD_WINDOW: "19-24"' in text


def test_next_day_cross_drops_blocked_stock_and_signal(tmp_path):
    """早报读到的 12-15 页面 JSON 块里，监管名单票（华新精科）与点它名的观察点都不再印。"""
    import src.processing.next_day as next_day

    doc = {
        "version": 1,
        "buckets": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "badge": "14 家涨停",
                    "signal": "华新精科（未在涨停池）若晋级首板，则确认主线强度维持。",
                    "stocks": [
                        {"name": "福莱新材", "tag": "首板 · 膜材料", "role": "主攻"},
                        {"name": "景业智能", "tag": "", "role": "补涨"},
                        {"name": "华新精科", "tag": "涨停（池未收录） · 人形机器人", "role": "主攻"},
                    ],
                },
                {
                    "theme": "芯片",
                    "badge": "8 家涨停",
                    "signal": "中旗新材（2连板）若无法晋级，则需警惕板块退潮风险。",
                    "stocks": [{"name": "华新精科", "role": "主攻"}],
                },
            ]
        },
        "leaders": [],
        "movers": [],
        "_source_date": "2026-12-15",
    }
    res = next_day.cross(
        doc,
        ["机器人概念", "芯片"],
        data_dir=str(tmp_path),
        today="2026-12-16",
        blocked={"华新精科"},
    )
    rows = {r["theme"]: r for r in res["rows"]}
    assert rows["机器人概念"]["stocks"] == ["福莱新材", "景业智能"]
    assert rows["机器人概念"]["roles"] == ["主攻", "补涨"]
    assert rows["机器人概念"]["signal"] == ""
    assert "芯片" not in rows
    out = next_day.render_matrix(res)
    assert "华新精科" not in out
    assert "福莱新材" in out


def test_recent_risk_names_reads_ledger(tmp_path, monkeypatch):
    import src.processing.focus_history as fh

    d = tmp_path / "ledger"
    d.mkdir()
    (d / "2026-12.jsonl").write_text(
        json.dumps(
            {"date": "2026-12-15", "risk": [{"name": "华新精科"}, {"name": "杭钢股份"}]},
            ensure_ascii=False,
        )
        + chr(10),
        encoding="utf-8",
    )
    monkeypatch.setenv("HORIZON_LEDGER_DIR", str(d))
    names = fh.recent_risk_names()
    assert "华新精科" in names
    assert "杭钢股份" in names


def test_signal_for_missing_pool_stock_does_not_write_board(pm, tmp_path, monkeypatch):
    """涨停（池未收录）的票没有涨停池板数，signal 点它名时不写板数。"""
    monkeypatch.chdir(tmp_path)
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "华新精科（未在涨停池）若晋级首板，则确认主线强度维持。",
                    "stocks": [
                        {
                            "name": "华新精科",
                            "role": "主攻",
                            "tag": "未在涨停池 · 人形机器人",
                        }
                    ],
                }
            ]
        }
    }
    pm._prune_focus_signal_names({"kpi": {"date": "2026-12-15"}}, read)
    sig = read["focus"]["主线"][0]["signal"]
    assert "首板" not in sig
    assert "连板" not in sig
    assert sig == "华新精科（未在涨停池）若晋级，则确认主线强度维持。"
    disk = json.loads(
        (tmp_path / "data" / "focus_prune" / "2026-12-15.json").read_text(encoding="utf-8")
    )
    assert disk["board_claims_removed"][0]["subject"] == "华新精科"
