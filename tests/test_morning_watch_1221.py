# -*- coding: utf-8 -*-
"""2026-12-21 早报「早盘观察（承接昨日晚报）」：强度前 5、重点注意题材、条件检验与口径。"""

import asyncio
from types import SimpleNamespace

from src.processing import next_day, opening
from src.ai.summarizer import DailySummarizer


def _row(theme, bucket, signal, stocks, tags=None, marks=None):
    return {
        "theme": theme,
        "bucket": bucket,
        "signal": signal,
        "stocks": stocks,
        "roles": [""] * len(stocks),
        "tags": tags or [""] * len(stocks),
        "limit_up": marks or [0] * len(stocks),
        "positions": [{}] * len(stocks),
        "early": "",
        "early_names": [],
        "blocked_count": 0,
        "matched": [],
        "stories": 0,
    }


def _snapshot():
    return {
        "today": {"sealed_open": 1, "sealed_open_rows": [{"n": "海能达", "c": "002583", "lbc": 3}]},
        "concepts": {
            "window": "09:45",
            "boards": [
                {"n": "数字经济", "p": 3.02, "f": 123.13, "l": "海能达", "lc": "10.00%"},
                {"n": "绿色电力", "p": 0.85, "f": -2.10, "l": "", "lc": ""},
                {"n": "人工智能", "p": 3.1, "f": 271.79, "l": "", "lc": ""},
                {"n": "芯片概念", "p": 1.2, "f": 3.0, "l": "", "lc": ""},
                {"n": "算力租赁", "p": 2.0, "f": 5.0, "l": "", "lc": ""},
                {"n": "低空经济", "p": 0.2, "f": 1.0, "l": "", "lc": ""},
            ],
            "top": [
                {"n": "人工智能", "p": 3.1, "lu": 12, "lb": 3},
                {"n": "数字经济", "p": 3.02, "lu": 5, "lb": 2},
                {"n": "算力租赁", "p": 2.0, "lu": 3, "lb": 1},
            ],
        },
    }


def test_condition_check_three_states_and_wording():
    sealed = {"海能达": 3}
    marks = {"海能达": 2, "露笑科技": 1, "神农种业": 0}
    hit = next_day._condition_check(
        _row("数字经济", "主线", "海能达（2连板）若明日晋级三板，则打开量化交易空间", ["海能达"], ["量子科技"], [2]),
        sealed, marks,
    )
    assert hit["trigger"] is True
    assert "海能达 09:45 涨停（3 板）" in hit["states"]
    assert hit["condition"] == "海能达（2连板）若今日晋级三板，则打开量化交易空间"
    miss = next_day._condition_check(
        _row("芯片", "主线", "露笑科技（首板）若明日继续涨停，则验证碳化硅分支强度", ["露笑科技"], ["碳化硅"], [1]),
        sealed, marks,
    )
    assert miss["trigger"] is False
    assert "露笑科技 09:45 未封板（昨首板·碳化硅）" in miss["states"]
    # 需涨幅/量能的条件：快照没有字段，返回 None，不印
    unknown = next_day._condition_check(
        _row("农业", "活跃", "神农种业若明日溢价超过5%，则带动医药农业双主线", ["神农种业"], ["种业"], [0]),
        sealed, marks,
    )
    assert unknown["trigger"] is None


def test_strength_score_rule_and_top5():
    strong = next_day._watch_strength({"limit_up": 5, "lb": 2, "pct": 3.2, "net": 99.0, "main_force_net": 10.0})
    assert strong["score"] == 7 and strong["grade"] == "强"
    # 涨停数缺失最高只给「中」
    unknown_lu = next_day._watch_strength({"limit_up": None, "lb": None, "pct": 4.0, "net": 99.0, "main_force_net": 1.0})
    assert unknown_lu["score"] == 3 and unknown_lu["grade"] == "中"
    weak = next_day._watch_strength({"limit_up": 1, "lb": 0, "pct": -1.0, "net": 99.0, "main_force_net": -2.0})
    assert weak["grade"] == "弱"
    rows = [
        _row(f"题材{i}", "主线", "", [f"股{i}"], [""], [0]) for i in range(4)
    ]
    snapshot = {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [{"n": f"题材{i}", "p": 1.0, "f": 1.0, "main_force_net": 1.0} for i in range(4)]
            + [{"n": "人工智能", "p": 3.1, "f": 10.0, "main_force_net": 10.0}],
            "top": [{"n": "人工智能", "p": 3.1, "lu": 12, "lb": 3}],
        },
    }
    items = next_day.watch_strength_items({"rows": rows}, snapshot, limit=5)
    assert len(items) == 5 and items[0]["theme"] == "人工智能"
    assert len(next_day.watch_strength_items({"rows": rows}, snapshot, limit=3)) == 3


def test_render_morning_watch_sections_labels_and_skips_unevaluable():
    rows = [
        _row("数字经济", "主线", "海能达（2连板）若明日晋级三板，则打开量化交易空间", ["海能达"], ["量子科技"], [2]),
        _row("电力", "活跃", "梅雁吉祥（首板）若明日继续涨停，则确认绿电分支走强", ["梅雁吉祥"], ["绿色电力"], [1]),
        _row("农业", "活跃", "神农种业若明日溢价超过5%，则带动医药农业双主线", ["神农种业"], ["种业"], [0]),
    ]
    result = {"rows": rows, "omitted": [], "source_date": "2026-12-18"}
    focus = [{"theme": "数字经济", "why": "09:45 涨停 5 家、板块 +3.02%", "risk": "炸板率抬升"}]
    out = next_day.render_morning_watch(result, _snapshot(), focus=focus)
    assert "### 早盘观察（承接昨日晚报）" in out
    assert "不是早报新增推荐，推荐以晚报「明日关注」为准" in out
    assert "**一、早盘强度（09:50 读数（涨停按 09:45 封板截断）· 前 5）**" in out
    assert "**二、重点注意题材（模型综合判断）**" in out
    assert "**数字经济**：09:45 涨停 5 家、板块 +3.02%（风险：炸板率抬升）" in out
    assert "**三、昨日晚报条件逐条检验（来源：2026-12-18 晚报 · 检验时点：09:45）**" in out
    assert "（承接·主线｜来源：2026-12-18 晚报）" in out
    assert "（新晋｜09:50 读数）" in out
    assert "强度：强（" in out
    assert "条件触发 → 结论「打开量化交易空间」成立（以收盘为准）" in out
    assert "条件未触发 → 结论不适用（以收盘为准）" in out
    assert "不成立" not in out
    # 溢价类条件开盘不可判定：整条不出现
    assert "神农种业" not in out
    assert "农业" not in out.split("**三、")[1]
    assert "暂无法判定" not in out
    assert "本板块为早盘观察，非投资建议；推荐以晚报「明日关注」为准" in out


def test_watch_focus_validation_drops_unknown_theme():
    class FakeClient:
        async def complete(self, system, user):
            assert "09:45 早盘强度前 5" in user
            return '{"focus": [{"theme": "数字经济", "why": "涨停 5 家", "risk": "炸板"}, {"theme": "不在候选", "why": "x"}]}'

    summ = DailySummarizer(ai_client=FakeClient())
    items = [SimpleNamespace(title="海能达中标", processing=SimpleNamespace(analysis=SimpleNamespace(score=8, summary="摘要")), metadata={"ashare_themes": [{"name": "数字经济"}]})]
    result = {"rows": [], "source_date": "2026-12-18"}
    strength = [{"theme": "数字经济", "tag": "承接", "bucket": "主线", "score": 6, "grade": "强", "limit_up": 5, "pct": 3.02, "net": 10.0, "reasons": ["涨停 5 家"]}]
    out = asyncio.run(summ._watch_focus(items, result, _snapshot(), strength, "2026-12-21"))
    assert out == [{"theme": "数字经济", "why": "涨停 5 家", "risk": "炸板"}]


def test_early_sealed_reads_all_sealed_rows_including_first_board():
    snapshot = {"today": {"sealed_open_rows": [{"n": "露笑科技", "lbc": 1}, {"n": "海能达", "lbc": 3}]}}
    assert next_day._early_sealed(snapshot) == {"露笑科技": 1, "海能达": 3}


def test_parse_gnzjl_rows_reads_name_pct_leader_without_fund_net():
    """2026-12-28：gnzjl 只供涨跌幅与领涨股，不解析第 7 列资金净额。"""
    html = """<table><tr><td>1</td><td>MLOps概念</td><td>1020.45</td><td>7.35%</td><td>41.45</td><td>29.04</td><td>12.41</td><td>18</td><td>拓尔思</td><td>20.00%</td></tr></table>"""
    rows = opening._parse_gnzjl_rows(html)
    assert rows == [{"n": "MLOps概念", "p": 7.35, "l": "拓尔思", "lc": "20.00%"}]
    assert "f" not in rows[0]

def test_new_candidates_picked_by_score_not_raw_order():
    """2026-12-21 回验：新晋候选先评分再取前 3，不能被 block_top 原序截断。"""
    snapshot = {
        "today": {"sealed_open_rows": []},
        "concepts": {
            "boards": [
                {"n": "A", "p": 0.5, "f": -5.0},
                {"n": "B", "p": 1.0, "f": 5.0},
                {"n": "C", "p": 1.0, "f": 5.0},
                {"n": "D", "p": 4.0, "f": 50.0},
            ],
            "top": [
                {"n": "A", "p": 0.5, "lu": 10, "lb": 0},
                {"n": "B", "p": 1.0, "lu": 10, "lb": 0},
                {"n": "C", "p": 1.0, "lu": 10, "lb": 0},
                {"n": "D", "p": 4.0, "lu": 10, "lb": 0},
            ],
        },
    }
    items = next_day.watch_strength_items({"rows": []}, snapshot, limit=3)
    themes = [it["theme"] for it in items]
    assert themes == ["D", "B", "C"]
    assert "A" not in themes

def test_concept_flow_retries_short_page():
    """2026-12-21 回验：gnzjl 单页只回 7/50 行时重试一次，补齐热点板块净额。"""
    calls = {"p4": 0}

    def html(n, prefix):
        cells = "".join(
            f"<tr><td>1</td><td>{prefix}{i}</td><td>0</td><td>1.00%</td><td>0</td><td>0</td><td>1.00</td><td>0</td><td></td><td></td></tr>"
            for i in range(n)
        )
        return f"<table>{cells}</table>"

    class Resp:
        def __init__(self, text):
            self.content = text.encode("gbk")

        def raise_for_status(self):
            return None

    class Client:
        async def get(self, url, headers=None):
            page = int(url.split("/page/")[1].split("/")[0])
            if page == 4:
                calls["p4"] += 1
                return Resp(html(7, "p4_") if calls["p4"] == 1 else html(50, "p4_"))
            if page <= 7:
                return Resp(html(50, f"p{page}_"))
            if page == 8:
                return Resp(html(37, "p8_"))
            return Resp("<table></table>")

    rows = asyncio.run(opening._ths_concept_flow(Client()))
    assert calls["p4"] == 2
    assert len(rows) == 387

def test_opening_read_margin_0950_window_stays_0945():
    """2026-12-21：取数时间放宽到 09:50，描述窗口仍是 09:45（前 15 分钟）。"""
    assert opening.READ_AT == (9, 50)
    assert opening.CUT == 94500
    assert opening.CUT_LABEL == "09:45"


def test_net_only_does_not_score_main_force():
    it = next_day._watch_strength({"limit_up": 5, "lb": 2, "pct": 3.2, "net": 10.0, "main_force_net": None})
    assert it["score"] == 6 and it["factors"]["net"] is None
