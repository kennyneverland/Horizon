# -*- coding: utf-8 -*-
"""2026-12-21 早报「早盘观察（承接昨日晚报）」：结构、条件检验与口径。"""

from src.processing import next_day, opening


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


def test_condition_check_three_states_and_wording():
    sealed = {"海能达": 3}
    marks = {"海能达": 2, "露笑科技": 1, "神农种业": 0}
    # 触发：昨日 2 板今日 09:45 涨停 3 板
    hit = next_day._condition_check(
        _row("数字经济", "主线", "海能达（2连板）若明日晋级三板，则打开量化交易空间", ["海能达"], ["量子科技"], [2]),
        sealed, marks,
    )
    assert hit["trigger"] is True
    assert "海能达 09:45 涨停（3 板）" in hit["states"]
    assert hit["condition"] == "海能达（2连板）若今日晋级三板，则打开量化交易空间"
    # 未触发：首板未封板；不得写成「不成立」
    miss = next_day._condition_check(
        _row("芯片", "主线", "露笑科技（首板）若明日继续涨停，则验证碳化硅分支强度", ["露笑科技"], ["碳化硅"], [1]),
        sealed, marks,
    )
    assert miss["trigger"] is False
    assert "露笑科技 09:45 未封板（昨首板·碳化硅）" in miss["states"]
    # 需涨幅/量能的条件：快照没有字段，不判
    unknown = next_day._condition_check(
        _row("农业", "活跃", "神农种业若明日溢价超过5%，则带动医药农业双主线", ["神农种业"], ["种业"], [0]),
        sealed, marks,
    )
    assert unknown["trigger"] is None
    assert "溢价" not in unknown["condition"] or unknown["condition"].endswith("涨幅超过5%，则带动医药农业双主线")


def test_render_morning_watch_sections_and_labels():
    rows = [
        _row("数字经济", "主线", "海能达（2连板）若明日晋级三板，则打开量化交易空间", ["海能达"], ["量子科技"], [2]),
        _row("电力", "活跃", "梅雁吉祥（首板）若明日继续涨停，则确认绿电分支走强", ["梅雁吉祥"], ["绿色电力"], [1]),
    ]
    snapshot = {
        "today": {"sealed_open": 1, "sealed_open_rows": [{"n": "海能达", "c": "002583", "lbc": 3}]},
        "concepts": {
            "window": "09:45",
            "boards": [
                {"n": "数字经济", "p": 3.02, "f": 123.13},
                {"n": "绿色电力", "p": 0.85, "f": -2.10},
                {"n": "人工智能", "p": 3.1, "f": 271.79},
            ],
            "top": [
                {"n": "人工智能", "p": 3.1, "lu": 12, "lb": 3},
                {"n": "数字经济", "p": 3.02, "lu": 5, "lb": 2},
            ],
        },
    }
    result = {"rows": rows, "omitted": [], "source_date": "2026-12-18"}
    out = next_day.render_morning_watch(result, snapshot)
    assert "### 早盘观察（承接昨日晚报）" in out
    assert "不是早报新增推荐，推荐以晚报「明日关注」为准" in out
    assert "**一、早盘强度（09:45 同花顺概念板块）**" in out
    assert "**二、昨日晚报条件逐条检验（来源：2026-12-18 晚报 · 检验时点：09:45）**" in out
    assert "（承接·主线｜来源：2026-12-18 晚报）" in out
    assert "（新晋｜09:45）" in out
    assert "资金净额 +123.13 亿" in out
    assert "资金净额 —" in out
    assert "条件触发 → 结论「打开量化交易空间」成立（以收盘为准）" in out
    assert "条件未触发 → 结论不适用（以收盘为准）" in out
    assert "不成立" not in out
    # 承接里没有概念板块对应的电力标「—」，不省略
    assert "**电力**（承接·活跃" in out
    assert "本板块为早盘观察，非投资建议；推荐以晚报「明日关注」为准" in out
    # 新晋按涨停数排在最前
    assert out.index("人工智能**（新晋") < out.index("数字经济**（承接")


def test_early_sealed_reads_all_sealed_rows_including_first_board():
    snapshot = {"today": {"sealed_open_rows": [{"n": "露笑科技", "lbc": 1}, {"n": "海能达", "lbc": 3}]}}
    sealed = next_day._early_sealed(snapshot)
    assert sealed == {"露笑科技": 1, "海能达": 3}


def test_parse_gnzjl_rows_reads_name_pct_and_net():
    html = """<table><tr><td>1</td><td>MLOps概念</td><td>1020.45</td><td>7.35%</td><td>41.45</td><td>29.04</td><td>12.41</td><td>18</td></tr></table>"""
    rows = opening._parse_gnzjl_rows(html)
    assert rows == [{"n": "MLOps概念", "p": 7.35, "f": 12.41}]
