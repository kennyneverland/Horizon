"""P0-7 第 3、4 条：晚报要回检自己前一日的判断，早报的开盘异动也要进来。

2026-12-10 之前整条链路没有「回检」：晚报写完观察点就不再回头看，早报的
开盘异动只停在事实呈现。这里守四件事：

1. 前一日的观察点读得到，早盘与收盘分两个键，口径不混；
2. 前一日没有结构化 watch 时整段不印——不是「今天没有回检」；
3. 三态之外的说法不进页面；
4. 拿不到早盘快照时，morning 留空，不拿收盘数顶替。
"""

from __future__ import annotations

import scripts.post_market as pm
from scripts.post_market_page import _prior_result_html, _recap_html
from src.processing import focus_ledger


def test_no_prior_brief_means_no_recap(monkeypatch):
    monkeypatch.setattr(pm.next_day, "load", lambda day: None)
    assert pm._prior_watch_input({"kpi": {}}, "2026-12-10") == {}


def test_prior_brief_without_watch_is_skipped(monkeypatch):
    """老页面只有正文段落，没有结构化观察点：没有可回检的，不是没回检。"""
    monkeypatch.setattr(
        pm.next_day, "load", lambda day: {"buckets": {}, "watch": []}
    )
    assert pm._prior_watch_input({"kpi": {}}, "2026-12-10") == {}


def test_prior_watch_carries_both_windows(monkeypatch):
    monkeypatch.setattr(
        pm.next_day,
        "load",
        lambda day: {
            "_source_date": "2026-12-09",
            "watch": [
                {"if": "成交额低于3000亿", "then": "缩量阴跌", "metric": "成交额"}
            ],
        },
    )
    monkeypatch.setattr(
        pm.next_day,
        "opening_snapshot",
        lambda day: {
            "window": "09:45",
            "today": {
                "sealed_open": 23,
                "broken_open": 5,
                "max_board": 4,
                "top_boards": [{"name": "西安饮食", "lbc": 4}],
            },
        },
    )
    out = pm._prior_watch_input(
        {"kpi": {"limit_up": 53, "max_board": 5}}, "2026-12-10"
    )
    assert out["source_date"] == "2026-12-09"
    assert out["watch"][0]["if"] == "成交额低于3000亿"
    assert out["morning"]["sealed"] == 23
    assert out["morning"]["top_boards"][0]["name"] == "西安饮食"
    assert out["close"]["limit_up"] == 53


def test_missing_snapshot_leaves_morning_empty(monkeypatch):
    """早报当天没落快照时，不能拿收盘数冒充早盘。"""
    monkeypatch.setattr(
        pm.next_day, "load", lambda day: {"watch": [{"if": "x", "then": "y"}]}
    )
    monkeypatch.setattr(pm.next_day, "opening_snapshot", lambda day: None)
    out = pm._prior_watch_input({"kpi": {}}, "2026-12-10")
    assert out["morning"] == {}
    assert "close" in out


def test_recap_renders_the_three_verdicts():
    html = _recap_html(
        {
            "review": [
                {"if": "A", "then": "B", "verdict": "成立", "evidence": "早盘 23 只"},
                {"if": "C", "then": "D", "verdict": "未成立", "evidence": "收盘 53 只"},
                {"if": "E", "then": "F", "verdict": "无法判定", "evidence": ""},
            ]
        }
    )
    assert "昨日观点回检" in html
    assert "成立" in html and "未成立" in html and "无法判定" in html


def test_recap_drops_entries_without_a_verdict():
    """verdict 不在三态里的，宁可不印，也不印一条读者没法用的判断。"""
    html = _recap_html(
        {
            "review": [
                {"if": "A", "then": "B", "verdict": "", "evidence": "x"},
                {"if": "C", "then": "D", "verdict": "也许", "evidence": "y"},
            ]
        }
    )
    assert html == ""


def test_recap_is_empty_without_review():
    assert _recap_html({}) == ""
    assert _recap_html({"review": []}) == ""


# --- 昨日推荐兑现（P0-5 A 期）：三类判断的结论，次日晚报印出来 -------------


def _ledger_entry(checked_on="2026-12-10", legacy=False):
    verdicts = [
        {"bucket": "主线", "theme": "机器人概念", "hit": True, "why": "进主线追踪（14 家涨停）"},
        {"bucket": "主线", "theme": "芯片", "hit": True, "why": "进主线追踪（8 家涨停）"},
        {"bucket": "活跃", "theme": "信创", "hit": False, "why": ""},
        {"bucket": "活跃", "theme": "龙虎榜净买入", "hit": False, "why": ""},
        {"bucket": "潜伏", "theme": "医药生物", "hit": True, "why": "题材内涨停 片仔癀"},
    ]
    if not legacy:
        for v in verdicts:
            v["status"] = "hit" if v["hit"] else "miss"
            v["signal"] = f"{v['theme']}的信号"
            v["stocks"] = [{"name": f"{v['theme']}龙头", "role": ""}]
    return {
        "date": "2026-12-09",
        "rule_version": 1,
        "model": {
            "主线": [
                {"theme": "机器人概念", "signal": "首板晋级率提升", "stocks": [{"name": "同星科技"}]},
                {"theme": "芯片", "signal": "存储子线新首板", "stocks": [{"name": "奥普光电"}]},
            ],
            "活跃": [
                {"theme": "信创", "signal": "前排股不出现大幅低开", "stocks": [{"name": "吉大正元"}]},
                {"theme": "龙虎榜净买入", "signal": "次日开盘溢价超过3%", "stocks": [{"name": "福建水泥"}]},
            ],
            "潜伏": [
                {"theme": "医药生物", "signal": "放量站上20日线", "stocks": [{"name": "片仔癀"}]},
            ],
        },
        "verify": {"checked_on": checked_on, "verdicts": verdicts},
    }


def test_theme_hit_requires_two_limit_ups():
    """主线追踪是「当日 ≥2 家」那张表：0 家涨停的线不能记命中。"""
    lines = [{"line": "医药生物", "today": 0}, {"line": "芯片", "today": 2}]
    assert focus_ledger._theme_hit("医药生物", lines, set(), []) == ""
    assert "2 家" in focus_ledger._theme_hit("芯片", lines, set(), [])


def test_theme_seen_separates_no_sample_from_miss():
    """有痕迹但没走出来是未成立；连痕迹都没有是无样本。"""
    lines = [{"line": "医药生物", "today": 0}]
    assert focus_ledger._theme_seen("医药生物", lines, []) is True
    assert focus_ledger._theme_seen("低空经济", lines, []) is False


def test_prior_result_counts_buckets(monkeypatch):
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda day: _ledger_entry())
    out = pm._prior_result({}, "2026-12-10")
    assert out["source_date"] == "2026-12-09"
    assert out["buckets"]["主线"] == {"hit": 2, "total": 2}
    assert out["buckets"]["活跃"] == {"hit": 0, "total": 2}
    assert (out["hit"], out["total"]) == (3, 5)
    assert len(out["miss"]) == 2
    assert out["miss"][0]["signal"] == "信创的信号"
    # 兑现条目也要带上今日条件核对，页面才能把今日观察写到昨日判断那件事上。
    for v in out["items"]:
        if v.get("status") == "hit":
            assert isinstance(v.get("signal_eval"), dict)


def test_prior_result_skips_when_not_checked_today(monkeypatch):
    """回填日期不是今天的，说明这不是今天该印的那一份。"""
    monkeypatch.setattr(
        pm.focus_ledger, "latest_before", lambda day: _ledger_entry(checked_on="2026-12-09")
    )
    assert pm._prior_result({}, "2026-12-10") == {}


def test_prior_result_skips_without_ledger(monkeypatch):
    monkeypatch.setattr(pm.focus_ledger, "latest_before", lambda day: None)
    assert pm._prior_result({}, "2026-12-10") == {}


def test_prior_result_reads_legacy_verdicts(monkeypatch):
    """12-11 之前回填的老记录只有 hit／why，缺 status 与 signal，仍要能印。"""
    monkeypatch.setattr(
        pm.focus_ledger, "latest_before", lambda day: _ledger_entry(legacy=True)
    )
    out = pm._prior_result({}, "2026-12-10")
    assert (out["hit"], out["total"]) == (3, 5)
    assert out["miss"][0]["status"] == "miss"
    assert out["miss"][0]["signal"] == "前排股不出现大幅低开"


def test_prior_result_html_renders_numbers():
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-09",
                "checked_on": "2026-12-10",
                "buckets": {"主线": {"hit": 3, "total": 3}, "活跃": {"hit": 1, "total": 3}},
                "hit": 4,
                "total": 6,
                "items": [
                    {"theme": "芯片", "status": "hit", "why": "进主线追踪（2 家涨停）"},
                ],
                "miss": [
                    {
                        "theme": "信创",
                        "signal": "前排股不出现大幅低开",
                        "stock_pct": [],
                        "signal_eval": {
                            "subject": "信创",
                            "subject_pct": None,
                            "checks": [{"kind": "other", "text": "前排股今日低开2.1%，与昨日判断不一致", "met": False}],
                            "condition_met": False,
                        },
                    }
                ],
                "no_sample": [{"theme": "龙虎榜净买入"}],
            }
        }
    )
    assert "昨日推荐今日是否兑现" in html
    # 总数是前一晚推荐的全部（6 个看得出结果 + 1 个没出现），不是只算看得出结果的那 6 个。
    assert "推荐 7 个题材" in html
    assert "今天 6 个能看出结果" in html
    assert "4 个兑现" in html
    # 名单写在头条里，读者不用往下找；说法要给出「对读者意味着什么」。
    assert "另 1 个题材（龙虎榜净买入）今天未出现明显资金炒作迹象，题材成员无涨停" in html
    # 兑现的也要点名并给依据。
    assert "今日观察：进主线追踪（2 家涨停），已兑现" in html
    assert "信创" in html and "前排股不出现大幅低开" in html
    assert "没兑现 1 个" in html
    assert "昨日晚报判断「前排股不出现大幅低开」" in html
    assert "晚报说" not in html


def test_prior_result_html_hit_rows_use_same_style_as_miss():
    """兑现与未兑现同一句式；今日观察必须核对昨日判断里的那件事，不能拿题材命中顶替。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-15",
                "checked_on": "2026-12-16",
                "buckets": {"主线": {"hit": 3, "total": 3}},
                "hit": 3,
                "total": 3,
                "items": [
                    {
                        "theme": "机器人概念",
                        "status": "hit",
                        "signal": "福莱新材（首板）若在传感器领域持续走强，则引领板块加速。",
                        "why": "进主线追踪（9 家涨停）",
                        "signal_eval": {
                            "subject": "福莱新材",
                            "subject_pct": -4.16,
                            "checks": [
                                {"kind": "subject", "text": "福莱新材今日跌4.16%，未走强", "met": False}
                            ],
                            "condition_met": False,
                        },
                    },
                    {
                        "theme": "芯片",
                        "status": "hit",
                        "signal": "若放量突破，则板块转强。",
                        "why": "题材内涨停 兆易创新",
                        "signal_eval": {
                            "subject": "兆易创新",
                            "subject_pct": 2.35,
                            "checks": [
                                {"kind": "subject", "text": "兆易创新今日涨2.35%，已走强", "met": True}
                            ],
                            "condition_met": True,
                        },
                    },
                    {
                        "theme": "算力",
                        "status": "hit",
                        "signal": "浪潮信息若放量突破，则带动板块。",
                        "why": "进主线追踪（3 家涨停）",
                        "signal_eval": {
                            "subject": "浪潮信息",
                            "subject_pct": 1.2,
                            "checks": [],
                            "condition_met": None,
                        },
                    },
                ],
                "miss": [],
                "no_sample": [],
            }
        }
    )
    assert "兑现 3 个" in html
    # 条件不成立：先写福莱新材跌 4.16%，再说题材整体靠其他成员兑现，不能混成一句。
    assert (
        "<p><b>机器人概念</b>：昨日晚报判断「福莱新材（首板）若在传感器领域持续走强，则引领板块加速」；"
        "今日观察：福莱新材今日跌4.16%，未走强，昨日判断的条件未成立；"
        "不过机器人概念今日进主线追踪（9 家涨停），题材整体兑现。</p>"
    ) in html
    # 条件成立：今日观察写兆易创新本身，再写与昨日判断一致。
    assert (
        "<p><b>芯片</b>：昨日晚报判断「芯片板块内个股若放量突破，则板块转强」；"
        "今日观察：兆易创新今日涨2.35%，已走强，与昨日判断一致；"
        "芯片今日题材内涨停 兆易创新，已兑现。</p>"
    ) in html
    # 条件无法核对：仍写个股本身涨跌，不拿题材命中冒充条件成立。
    assert (
        "<p><b>算力</b>：昨日晚报判断「浪潮信息若放量突破，则带动板块」；"
        "今日观察：浪潮信息今日涨1.2%，昨日判断的条件暂无法核对；"
        "算力今日进主线追踪（3 家涨停），题材整体已兑现。</p>"
    ) in html
    # 三个题材各自一段，不能挤在同一段里。
    assert html.count("<p><b>机器人概念</b>：") == 1
    assert html.count("<p><b>芯片</b>：") == 1
    assert html.count("<p><b>算力</b>：") == 1
    assert "</p><p><b>芯片</b>：" in html


def test_prior_result_html_is_empty_without_data():
    assert _prior_result_html({}) == ""
    assert _prior_result_html({"prior_result": {}}) == ""
    assert _prior_result_html({"prior_result": {"total": 0}}) == ""


def test_prior_result_html_counts_whole_ledger():
    """9 个题材全列：4 个兑现（带依据）、5 个今天没出现炒作迹象（点名）。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-10",
                "buckets": {"主线": {"hit": 3, "total": 3}, "活跃": {"hit": 1, "total": 1}},
                "hit": 4,
                "total": 4,
                "items": [
                    {"theme": "芯片", "status": "hit", "why": "进主线追踪（2 家涨停）"},
                    {"theme": "旅游", "status": "hit", "why": "进主线追踪（4 家涨停）"},
                    {"theme": "数字经济(量子科技)", "status": "hit", "why": "进主线追踪（3 家涨停）"},
                    {"theme": "机器人概念", "status": "hit", "why": "进主线追踪（6 家涨停）"},
                ],
                "miss": [],
                "no_sample": [
                    {"theme": "酿酒"},
                    {"theme": "虚拟人"},
                    {"theme": "休闲食品"},
                    {"theme": "氢能源"},
                    {"theme": "一带一路"},
                ],
            }
        }
    )
    assert "推荐 9 个题材" in html
    assert "今天 4 个能看出结果" in html
    assert "全部兑现" in html
    # 5 个没出现炒作迹象的，名字直接写在头条里。
    assert "另 5 个题材（酿酒、虚拟人、休闲食品、氢能源、一带一路）今天未出现明显资金炒作迹象，题材成员无涨停" in html
    # 4 个兑现的都要点名，并带上依据。
    for theme in ("芯片", "旅游", "数字经济(量子科技)", "机器人概念"):
        assert theme in html, theme
    assert "今日观察：进主线追踪（6 家涨停），已兑现" in html
    # 段首写明条数，与头条的「4 个能看出结果」对上（12-12 加）。
    assert "兑现 4 个" in html
    # 第 5 条不能再被静默丢掉，也不许出现「另有」。
    assert "另有" not in html
    # 结论与依据都写在头条那一句里，末段不再解释（12-11 用户裁定删掉）。
    assert "记为没有兑现" not in html
    assert "可能" not in html
    # 读者看不懂的统计词与内部叫法都不许出现。
    for word in ("台账", "分母", "三类", "样本", "口径", "验证"):
        assert word not in html, word
    # 省略出处的「没出现」不许回来。
    assert "盘面上没出现" not in html


def test_prior_result_html_no_extra_hint_when_all_fit():
    """全部有样本时，不写「另有」，也不写无法验证那半句。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-10",
                "buckets": {"主线": {"hit": 1, "total": 1}},
                "hit": 1,
                "total": 1,
                "miss": [],
                "no_sample": [],
            }
        }
    )
    assert "另有" not in html
    assert "看不出结果" not in html
    assert "无法判断" not in html
    assert "未出现明显资金炒作迹象" not in html
    assert "全部兑现" in html


def test_name_aligned_maps_virtual_human_to_same_line():
    """虚拟人就是数字人这条线：库里没有这两个名字，映射到元宇宙/AIGC 就对得上。

    依赖 data/theme_pool/pool.json 的当期名单；名单改名时这条会红，属预期。
    """
    assert focus_ledger._name_aligned("虚拟人") is True
    assert focus_ledger._name_aligned("数字人") is True
    # 没有别名、库里也没有的名字，仍判对不上。
    assert focus_ledger._name_aligned("一带一路") is False


def test_prior_result_html_splits_unaligned_names():
    """名字在题材库里找不到对应物的，不并进「没炒」，单独写「尚需对齐」。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-10",
                "buckets": {"主线": {"hit": 1, "total": 1}},
                "hit": 1,
                "total": 1,
                "items": [
                    {"theme": "芯片", "status": "hit", "why": "进主线追踪（2 家涨停）"}
                ],
                "miss": [],
                "no_sample": [
                    {"theme": "酿酒", "name_aligned": True},
                    {"theme": "虚拟人", "name_aligned": False},
                    {"theme": "一带一路", "name_aligned": False},
                ],
            }
        }
    )
    assert "另 1 个题材（酿酒）今天未出现明显资金炒作迹象，题材成员无涨停" in html
    assert "虚拟人、一带一路因题材名与盘面分类尚需对齐，今日不做判断" in html
    # 对不上的两条不许并进「没炒」那句。
    quiet_part = html.split("今天未出现明显资金炒作迹象")[0]
    assert "（酿酒）" in quiet_part
    assert "虚拟人" not in quiet_part
    assert "另有" not in html
    for word in ("台账", "分母", "三类", "样本", "口径", "验证"):
        assert word not in html, word


def test_prior_result_html_falls_back_when_alignment_missing():
    """老台账没有对齐字段：走原来的说法，不擅自改口。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-10",
                "buckets": {"主线": {"hit": 1, "total": 1}},
                "hit": 1,
                "total": 1,
                "items": [
                    {"theme": "芯片", "status": "hit", "why": "进主线追踪（2 家涨停）"}
                ],
                "miss": [],
                "no_sample": [{"theme": "酿酒"}, {"theme": "虚拟人"}],
            }
        }
    )
    assert "另 2 个题材（酿酒、虚拟人）今天未出现明显资金炒作迹象，题材成员无涨停" in html
    assert "尚需对齐" not in html


def test_prior_result_html_miss_rows_are_readable():
    """没兑现逐条分行；缺主语的条件补主语；个股涨跌写成读者能懂的句子。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-14",
                "checked_on": "2026-12-15",
                "buckets": {"主线": {"hit": 1, "total": 3}},
                "hit": 1,
                "total": 3,
                "items": [{"theme": "机器人概念", "status": "hit", "why": "进主线追踪（13 家涨停）"}],
                "miss": [
                    {
                        "theme": "电力",
                        "signal": "若成功晋级3连板并带动板块新增涨停，则主线地位确立。",
                        "stock_pct": [{"name": "康力源", "pct": -4.68}],
                        "signal_eval": {
                            "subject": "康力源",
                            "subject_pct": -4.68,
                            "checks": [{"kind": "boards", "text": "康力源今日跌4.7%、未涨停，未晋级3连板", "met": False}],
                            "condition_met": False,
                        },
                    },
                    {
                        "theme": "人工智能",
                        "signal": "我武生物若随DeepSeek概念反弹且收复5日线，则视为短线活跃信号。",
                        "stock_pct": [{"name": "我武生物", "pct": 0.62}],
                        "signal_eval": {
                            "subject": "我武生物",
                            "subject_pct": 0.62,
                            "checks": [{"kind": "concept", "text": "DeepSeek概念今日跌1.18%，未反弹", "met": False}],
                            "condition_met": False,
                        },
                    },
                ],
                "no_sample": [],
            }
        }
    )
    assert "没兑现 2 个" in html
    assert "电力板块内个股若成功晋级3连板并带动板块新增涨停" in html
    assert "昨日晚报判断「我武生物若随DeepSeek概念反弹且收复5日线" in html
    assert "昨日晚报建议" not in html
    assert "康力源今日跌4.7%、未涨停，未晋级3连板，与昨日判断不一致，未兑现" in html
    assert "今日观察：我武生物今日涨0.6%；DeepSeek概念今日跌1.18%，未反弹，与昨日判断不一致，未兑现" in html
    assert "未进入主线追踪" not in html
    assert "概念股我武生物" not in html
    assert html.count("<p><b>电力</b>：") == 1
    assert html.count("<p><b>人工智能</b>：") == 1


def test_signal_eval_checks_subject_strength_not_sector():
    """「在传感器领域持续走强」说的是个股自己；板块小涨不能替它算走强。"""
    ev = pm._signal_eval(
        "福莱新材（首板）若在传感器领域持续走强，则引领板块加速。",
        [{"name": "福莱新材"}, {"name": "景业智能"}],
        [{"name": "福莱新材", "pct": -4.16}],
        {},
        {},
        [{"name": "传感器", "pct": 0.35}],
    )
    assert ev["subject"] == "福莱新材"
    assert ev["condition_met"] is False
    assert ev["checks"][0]["kind"] == "subject"
    assert "福莱新材今日跌4.16%，未走强" in ev["checks"][0]["text"]


def test_signal_eval_checks_board_and_concept():
    """昨日判断要落到可核对的子条件上：晋级 N 连板、跟随某概念反弹。"""
    ev = pm._signal_eval(
        "若成功晋级3连板并带动板块新增涨停，则主线地位确立。",
        [{"name": "浙大网新"}, {"name": "康力源"}],
        [{"name": "康力源", "pct": -4.68}],
        {"浙大网新": {"boards": 3}, "康力源": {"boards": 2}},
        {},
        [],
    )
    assert ev["subject"] == "康力源"
    assert ev["condition_met"] is False
    assert "康力源今日跌4.7%、未涨停，未晋级3连板" in ev["checks"][0]["text"]

    ev2 = pm._signal_eval(
        "我武生物若随DeepSeek概念反弹且收复5日线，则视为短线活跃信号。",
        [{"name": "我武生物"}],
        [{"name": "我武生物", "pct": 0.62}],
        {},
        {},
        [{"name": "DeepSeek概念", "pct": -1.18}],
    )
    assert ev2["subject"] == "我武生物"
    assert ev2["condition_met"] is False
    assert "DeepSeek概念今日跌1.18%，未反弹" in ev2["checks"][0]["text"]


def test_prior_result_html_pending_miss_not_counted_as_unfulfilled():
    """今日观察不出与昨日判断不一致时，不能写进未兑现。"""
    html = _prior_result_html(
        {
            "prior_result": {
                "source_date": "2026-12-14",
                "checked_on": "2026-12-15",
                "hit": 1,
                "total": 2,
                "items": [{"theme": "机器人概念", "status": "hit", "why": "进主线追踪（13 家涨停）"}],
                "miss": [
                    {
                        "theme": "电力",
                        "signal": "若成功晋级3连板并带动板块新增涨停，则主线地位确立。",
                        "stock_pct": [],
                        "signal_eval": {"subject": "康力源", "subject_pct": None, "checks": [], "condition_met": None},
                    }
                ],
                "no_sample": [],
            }
        }
    )
    assert "没兑现" not in html
    assert "不计为未兑现" in html
    assert "今日无法确认与昨日判断不一致，不计为未兑现" in html
