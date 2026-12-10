# -*- coding: utf-8 -*-
"""共振判定交给模型后，代码只剩召回与校验。

这些测试盯的是「代码不许偷偷替模型下判断」，以及模型乱输出时不许污染结论：
  · 召回从宽：括号名、别名、剥后缀核心词都要捞进来，捞漏了模型没得判；
  · 越界就丢：题材名不在名单、证据下标不属于该题材，整条剔除并记 rejected；
  · 数字与标题由代码回填：模型给的 title 一律不用；
  · resonance=true 但没有一条合法证据，按 false 处理；
  · 模型说 yes、但盘面侧判「涨停多而板块跑输」的线，仍不进共振。
"""

from __future__ import annotations

import json

from src.processing.resonance import build_resonance
from src.processing.resonance_judge import collect_candidates, parse_judge_output


def _item(title, day="2026-12-10", url="", source=""):
    return {"date": day, "title": title, "excerpt": "", "url": url, "source": source}


def _streak(name, days=3, up=6, share=10.0, rel=1.5):
    return {
        "key": name,
        "name": name,
        "days": days,
        "latest_limit_up": up,
        "latest_share_pct": share,
        "latest_board_pct": 2.0,
        "latest_board_pct_rel": rel,
        "flow_conflict_days": [],
    }


def _pool(tmp_path, titles):
    pool = tmp_path / "news_pool"
    pool.mkdir()
    (pool / "2026-12-10.json").write_text(
        json.dumps(
            {"date": "2026-12-10", "items": [_item(t) for t in titles]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return pool


# ── 召回 ──────────────────────────────────────────────────────
def test_recall_covers_alias_and_core_word():
    """「数字经济(量子科技)」的标题要能被括号名和核心词「量子」召回。"""
    streaks = [_streak("数字经济(量子科技)")]
    news = [
        _item("量子科技板块首只翻倍股出炉"),
        _item("数字经济顶层规划印发"),
        _item("某白酒企业提价"),
    ]
    built = collect_candidates(streaks, news)
    titles = [r["title"] for r in built["news"]["数字经济(量子科技)"]]
    assert "量子科技板块首只翻倍股出炉" in titles
    assert "数字经济顶层规划印发" in titles
    assert "某白酒企业提价" not in titles


def test_recall_is_per_theme_not_shared():
    """召回按题材分开，别的题材的标题不能进这一题的候选。"""
    streaks = [_streak("芯片"), _streak("旅游")]
    news = [_item("存储芯片合约价上涨"), _item("旅游订单同比大增")]
    built = collect_candidates(streaks, news)
    chip = [r["title"] for r in built["news"]["芯片"]]
    tour = [r["title"] for r in built["news"]["旅游"]]
    assert chip == ["存储芯片合约价上涨"]
    assert tour == ["旅游订单同比大增"]


# ── 校验 ──────────────────────────────────────────────────────
def _indexed(streaks, news):
    return collect_candidates(streaks, news)


def test_unknown_theme_is_rejected():
    streaks = [_streak("芯片")]
    built = _indexed(streaks, [_item("存储芯片合约价上涨")])
    out = parse_judge_output(
        json.dumps({"themes": [{"name": "白酒", "resonance": True, "evidence": []}]}),
        themes=built["themes"],
        index=built["index"],
        news=built["news"],
    )
    assert out["themes"] == []
    assert out["rejected"][0]["reason"].startswith("题材不在输入名单")


def test_cross_theme_evidence_is_rejected():
    """芯片的结论不能拿旅游的新闻下标当证据。"""
    streaks = [_streak("芯片"), _streak("旅游")]
    built = _indexed(streaks, [_item("存储芯片合约价上涨"), _item("旅游订单同比大增")])
    tour_idx = built["news"]["旅游"][0]["idx"]
    out = parse_judge_output(
        json.dumps(
            {
                "themes": [
                    {
                        "name": "芯片",
                        "resonance": True,
                        "direction": "up",
                        "evidence": [{"idx": tour_idx, "why": "乱给的"}],
                    }
                ]
            }
        ),
        themes=built["themes"],
        index=built["index"],
        news=built["news"],
    )
    row = out["themes"][0]
    assert row["evidence"] == []
    # 没有合法证据，resonance 必须降为 false，不能凭模型一句话算共振
    assert row["resonance"] is False


def test_title_is_filled_back_by_code():
    """模型给的标题文本一律不用，回填候选池原文。"""
    streaks = [_streak("芯片")]
    built = _indexed(streaks, [_item("存储芯片合约价上涨", url="https://x/1")])
    idx = built["news"]["芯片"][0]["idx"]
    out = parse_judge_output(
        json.dumps(
            {
                "themes": [
                    {
                        "name": "芯片",
                        "resonance": True,
                        "direction": "up",
                        "evidence": [
                            {"idx": idx, "why": "涨价", "title": "模型自己编的标题"}
                        ],
                    }
                ]
            }
        ),
        themes=built["themes"],
        index=built["index"],
        news=built["news"],
    )
    ev = out["themes"][0]["evidence"][0]
    assert ev["title"] == "存储芯片合约价上涨"
    assert ev["url"] == "https://x/1"


def test_code_fence_is_tolerated():
    streaks = [_streak("芯片")]
    built = _indexed(streaks, [_item("存储芯片合约价上涨")])
    idx = built["news"]["芯片"][0]["idx"]
    text = "```json\n" + json.dumps(
        {
            "themes": [
                {
                    "name": "芯片",
                    "resonance": True,
                    "direction": "up",
                    "evidence": [{"idx": idx, "why": "涨价"}],
                }
            ]
        }
    ) + "\n```"
    out = parse_judge_output(
        text, themes=built["themes"], index=built["index"], news=built["news"]
    )
    assert out["themes"][0]["resonance"] is True


# ── 合成 ──────────────────────────────────────────────────────
def _judge(name, resonance, direction, evidence=None, reason=""):
    return {
        "themes": [
            {
                "name": name,
                "resonance": resonance,
                "direction": direction,
                "evidence": evidence or [],
                "reason": reason,
            }
        ]
    }


def test_judge_yes_goes_to_resonated(tmp_path):
    pool = _pool(tmp_path, ["存储芯片合约价上涨"])
    streaks = {"date": "2026-12-10", "streaks": [_streak("芯片")]}
    judge = _judge(
        "芯片",
        True,
        "up",
        [{"idx": 0, "title": "存储芯片合约价上涨", "date": "2026-12-10", "url": ""}],
        "涨价",
    )
    res = build_resonance(streaks, pool, judge=judge)
    assert res["judged_by"] == "model"
    assert [r["name"] for r in res["resonated"]] == ["芯片"]
    assert res["resonated"][0]["news_count"] == 1
    # 数字来自盘面，不是模型
    assert res["resonated"][0]["latest_share_pct"] == 10.0


def test_judge_no_goes_to_strong_only(tmp_path):
    pool = _pool(tmp_path, ["存储芯片合约价上涨"])
    streaks = {"date": "2026-12-10", "streaks": [_streak("芯片")]}
    judge = _judge("芯片", False, "flat", [], "只有复述涨跌的报道")
    res = build_resonance(streaks, pool, judge=judge)
    assert res["resonated"] == []
    assert [r["name"] for r in res["strong_only"]] == ["芯片"]
    assert res["strong_only"][0]["judge_reason"] == "只有复述涨跌的报道"


def test_flow_blocked_theme_stays_out_even_if_model_says_yes(tmp_path):
    """板块跑输中位数的线不进共振——这是盘面条件，模型说 yes 也不改。"""
    pool = _pool(tmp_path, ["存储芯片合约价上涨"])
    streaks = {"date": "2026-12-10", "streaks": [_streak("芯片", rel=-2.0)]}
    judge = _judge(
        "芯片", True, "up", [{"idx": 0, "title": "存储芯片合约价上涨", "date": "2026-12-10"}]
    )
    res = build_resonance(streaks, pool, judge=judge)
    assert res["resonated"] == []
    assert res["strong_only"] == []
    assert [r["name"] for r in res["dropped_by_flow"]] == ["芯片"]


def test_without_judge_falls_back_to_rules(tmp_path):
    pool = _pool(tmp_path, ["存储芯片合约价上涨"])
    streaks = {"date": "2026-12-10", "streaks": [_streak("芯片")]}
    res = build_resonance(streaks, pool)
    assert res["judged_by"] == "rules"
    assert [r["name"] for r in res["resonated"]] == ["芯片"]


def test_shadow_records_divergence(tmp_path):
    """两套判定的分歧要落进 shadow，供回验；页面不读它。"""
    pool = _pool(tmp_path, ["存储芯片合约价上涨"])
    streaks = {"date": "2026-12-10", "streaks": [_streak("芯片")]}
    judge = _judge("芯片", False, "flat", [], "不算")
    res = build_resonance(streaks, pool, judge=judge)
    assert res["shadow"]["legacy_resonated"] == ["芯片"]
    assert res["shadow"]["model_resonated"] == []
