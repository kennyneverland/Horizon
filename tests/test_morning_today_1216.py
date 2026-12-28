# -*- coding: utf-8 -*-
"""2026-12-15 第三方评估：晚报承接当日早报（morning_today）。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import scripts.post_market_page as page  # noqa: E402


import pytest  # noqa: E402


@pytest.fixture(scope="module")
def pm():
    spec = importlib.util.spec_from_file_location("_pm_morning_1216", ROOT / "scripts" / "post_market.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _fixture(tmp_path: Path) -> Path:
    _write(
        tmp_path / "morning_history" / "2026-12-15.json",
        {
            "date": "2026-12-15",
            "items": [
                {"title": "赛力斯发布物理 AI 品牌 AIROB，首款消费级机器人 12 月 17 日亮相", "themes": []},
                {
                    "title": "芯片方向新闻",
                    "themes": [{"name": "芯片", "members": ["中旗新材(002201)"]}],
                },
            ],
        },
    )
    _write(
        tmp_path / "morning_overnight" / "2026-12-15.json",
        {
            "date": "2026-12-15",
            "close_date": "12-14",
            "indices": [{"name": "费城半导体", "pct": -3.07}],
            "macro_line": "费城半导体 -3.07% → 半导体、存储、设备承压",
            "macro_map": "",
            "event_note": "",
            "holiday": {},
        },
    )
    _write(
        tmp_path / "opening" / "20261215.json",
        {
            "date": "20261215",
            "today": {
                "sealed_open": 18,
                "broken_open": 13,
                "max_board": 3,
                "top_boards": [
                    {"name": "大连热电", "lbc": 3},
                    {"name": "赛力斯", "lbc": 1},
                ],
            },
        },
    )
    _write(
        tmp_path / "zt_pool" / "2026-12-15.json",
        {
            "date": "2026-12-15",
            "rows": [
                {"name": "赛力斯", "boards": 1, "sector": "汽车整车"},
                {"name": "中旗新材", "boards": 2, "sector": "芯片"},
            ],
        },
    )
    return tmp_path


def _payload():
    return {
        "kpi": {"limit_up": 60, "max_board": 4, "lianban": 8},
        "theme_watch": [
            {"theme": "机器人概念", "members": [{"name": "赛力斯", "board": "首板"}]},
            {"theme": "芯片", "members": [{"name": "中旗新材", "board": "2连板"}]},
        ],
        "extra": {
            "overseas": [
                {
                    "label": "亚太",
                    "items": [
                        {"name": "恒指", "pct": "-0.92%"},
                        {"name": "韩国", "pct": "-2.36%"},
                    ],
                },
                {
                    "label": "美股",
                    "items": [
                        {"name": "道指", "pct": "-1.01%"},
                        {"name": "标普", "pct": "-1.15%"},
                        {"name": "纳综", "pct": "-1.18%"},
                    ],
                },
            ],
            "indices": [
                {"name": "上证指数", "pct": "-0.55%"},
                {"name": "创业板指", "pct": "-1.77%"},
                {"name": "科创50", "pct": "+0.80%"},
                {"name": "上证50", "pct": "-0.63%"},
            ],
        },
    }


def test_morning_today_aligns_overnight_opening_and_hits(pm, tmp_path):
    data = _fixture(tmp_path)
    out = pm._morning_today(_payload(), "2026-12-15", data_dir=data)
    assert out["reported"] == 2
    assert out["overnight"]["macro_line"] == "费城半导体 -3.07% → 半导体、存储、设备承压"
    assert out["opening"]["sealed_open"] == 18
    assert out["opening"]["max_board"] == 3
    assert out["close"]["opening_kept"] == ["赛力斯"]
    hits = {h["name"]: h for h in out["hits"]}
    assert hits["赛力斯"]["theme"] == "机器人概念"
    assert hits["赛力斯"]["sector"] == "汽车整车"
    assert "赛力斯发布物理 AI 品牌" in hits["赛力斯"]["title"]
    assert hits["中旗新材"]["theme"] == "芯片"
    assert out["close"]["top_themes"][0]["name"] in ("机器人概念", "芯片")


def test_morning_today_empty_when_no_archives(pm, tmp_path):
    assert pm._morning_today(_payload(), "2026-12-15", data_dir=tmp_path) == {}


def test_overnight_transmission_renders_external_to_a_share(pm, tmp_path):
    data = pm._morning_today(_payload(), "2026-12-15", data_dir=_fixture(tmp_path))
    payload = {"morning_today": data, "extra": _payload()["extra"], "kpi": _payload()["kpi"]}
    html = page._overnight_transmission_html(payload)
    assert "隔夜外盘传导观察" in html
    # 2026-12-16 用户修订：不再重复外盘事实（隔夜指数/早报传导提示/今日亚太）
    assert "费城半导体" not in html
    assert "早报传导提示" not in html
    assert "今日亚太" not in html
    assert "A股主要指数分化（科创50 +0.80%、创业板指 -1.77%）" in html
    assert "涨停集中：机器人概念 1 家、芯片 1 家居前" in html
    assert "从涨跌方向看，美股普跌、亚太普跌，A股与美股未同向、A股与亚太未同向" in html
    assert "开盘封板" not in html
    assert page._overnight_transmission_html({}) == ""


def test_overnight_transmission_falls_back_to_evening_overseas(pm, tmp_path):
    data = pm._morning_today(_payload(), "2026-12-15", data_dir=tmp_path)
    payload = {"morning_today": data, "extra": _payload()["extra"], "kpi": _payload()["kpi"]}
    html = page._overnight_transmission_html(payload)
    assert "道指 -1.01%" not in html
    assert "早报传导提示" not in html
    assert "从涨跌方向看，美股普跌、亚太普跌，A股与美股未同向、A股与亚太未同向" in html


def test_morning_check_html_is_opening_close_only(pm, tmp_path):
    data = pm._morning_today(_payload(), "2026-12-15", data_dir=_fixture(tmp_path))
    html = page._morning_check_html({"morning_today": data})
    assert "开盘异动盘后对比" in html
    assert "早报 09:45 开盘封板 18 只、最高 3 板（大连热电 3 板、赛力斯 1 板）" in html
    assert "收盘涨停 60 家、最高 4 板" in html
    assert "上述开盘高标中 1 只收盘仍涨停（赛力斯 1 板）" in html
    assert "1 只收盘未涨停（开盘 3 板之后炸板的大连热电）" in html
    assert "隔夜外盘" not in html
    assert "今日涨停集中" not in html
    assert "早报点到" not in html
    assert page._morning_check_html({}) == ""


def test_morning_blocks_order_is_overnight_then_opening(pm, tmp_path):
    data = pm._morning_today(_payload(), "2026-12-15", data_dir=_fixture(tmp_path))
    payload = {"morning_today": data, "extra": _payload()["extra"], "kpi": _payload()["kpi"]}
    html = page._morning_blocks_html(payload)
    assert html.index("隔夜外盘传导观察") < html.index("开盘异动盘后对比")


def test_summary_prompt_mentions_morning_today(pm):
    assert "morning_today 是今日早报的落盘" in pm.SUMMARY_PROMPT
    assert "早报 09:11 提到 X，今日涨停" in pm.SUMMARY_PROMPT


def test_morning_workflow_commits_morning_history_and_overnight():
    text = (ROOT / ".github" / "workflows" / "daily-summary.yml").read_text(encoding="utf-8")
    # 2026-12-28：A2 把 data/ths_trading_days.json 加进同一提交清单，逐项断言。
    for path in (
        "data/morning_history",
        "data/morning_card",
        "data/morning_overnight",
        "data/ths_trading_days.json",
    ):
        assert path in text


def test_morning_member_name_strips_annotations(pm):
    assert pm._morning_member_name("美格智能(002881)（前一日已涨停）") == "美格智能"
    assert pm._morning_member_name("方正科技(600601)（近 10 日走弱）") == "方正科技"
    assert pm._morning_member_name("赛力斯(601127)") == "赛力斯"
    assert pm._morning_member_name("无代码") == "无代码"


def test_morning_today_hits_member_with_annotation(pm, tmp_path):
    _write(
        tmp_path / "morning_history" / "2026-12-17.json",
        {
            "date": "2026-12-17",
            "items": [
                {
                    "title": "STMicroelectronics signs second multi-bi",
                    "themes": [
                        {
                            "name": "光通信模块",
                            "members": ["美格智能(002881)（前一日已涨停）"],
                        }
                    ],
                }
            ],
        },
    )
    _write(
        tmp_path / "zt_pool" / "2026-12-17.json",
        {
            "date": "2026-12-17",
            "rows": [{"name": "美格智能", "boards": 2, "sector": "光通信"}],
        },
    )
    out = pm._morning_today(_payload(), "2026-12-17", data_dir=tmp_path)
    assert [h["name"] for h in out["hits"]] == ["美格智能"]
    assert out["hits"][0]["theme"] == "光通信模块"
    assert out["hits"][0]["sector"] == "光通信"
