"""题材坐标的渲染快照：三个分组、补涨档位、蓄势说明、观察点、竖线转义。

2026-11-29 之前这一块只有渲染、没有守卫。改一个标点、删掉「蓄势池，非今日热点候选」
那句、或者让补涨票退回普通名字，都不会有测试变红——只有读者会发现。这里把一份固定的
cross 结果钉成逐字快照，再加几条结构性断言，覆盖快照本身读不出来的意图。

2026-12-08 按读者反馈改了四处：个股行尾不再挂「今日无相关新闻」、补涨标签带档位
（主线／活跃／蓄势）、消息面集中到「观察点」段、分档叫法由「潜伏」改为「蓄势」
（内部 key 仍是「潜伏」，见 next_day.BUCKET_LABELS）。

不碰网络、不调模型：``render_matrix`` 是纯函数，输入输出都在本文件里。
"""

from __future__ import annotations

import src.processing.next_day as next_day

RESULT = {
    "source_date": "2026-11-27",
    "gap_days": 0,
    "fresh": ["消费电子"],
    "rows": [
        {
            "bucket": "主线",
            "theme": "芯片",
            "badge": "116 家涨停",
            "signal": "首板晋级率提升至20%以上且板块净流入",
            "stocks": ["旋极信息", "捷众科技", "克来机电"],
            "tags": ["首板 · 液冷服务器", "", ""],
            "early": "旋极信息 断板（昨首板）",
            "early_names": ["旋极信息"],
            "roles": ["主攻", "主攻", "补涨"],
            "matched": ["半导体设备", "AI算力"],
            "stories": 2,
        },
        {
            "bucket": "主线",
            "theme": "算力",
            "badge": "",
            "signal": "",
            "stocks": ["中际旭创"],
            "tags": [""],
            "early": "",
            "roles": [],
            "matched": [],
            "stories": 0,
        },
        {
            "bucket": "活跃",
            "theme": "液冷服务器",
            "badge": "",
            "signal": "板块内出现第二只涨停股形成合力",
            "stocks": ["华升股份", "真视通"],
            "tags": ["", ""],
            "early": "",
            "early_names": [],
            "roles": ["补涨"],
            "matched": ["液冷"],
            "stories": 1,
        },
        {
            "bucket": "潜伏",
            "theme": "固态电池",
            "badge": "",
            "signal": "放量站上20日线且板块净流入转正",
            "stocks": ["当升科技"],
            "tags": [""],
            "early": "",
            "early_names": [],
            "roles": [],
            "matched": [],
            "stories": 0,
        },
    ],
}

EXPECTED = """### 今日建议关注题材

*基于前一交易日 Kenny's Horizon 晚报盘面分析，成立与否以当日盘面为准*

**主线：**
- **芯片（116 家涨停）** · （半导体设备/AI算力）  
  重点观察：首板晋级率提升至20%以上且板块净流入  
  早盘动向：旋极信息 断板（昨首板）  
  另可关注：捷众科技、克来机电（主线补涨）
- **算力** · 中际旭创

**活跃：**
- **液冷服务器** · （液冷）  
  重点观察：板块内出现第二只涨停股形成合力  
  另可关注：华升股份（活跃补涨）、真视通

**蓄势：**（蓄势池，非今日热点候选）
- **固态电池**  
  重点观察：放量站上20日线且板块净流入转正  
  另可关注：当升科技
"""


def test_matrix_matches_the_snapshot():
    """逐字快照：多一个空格、少一个换行都算改版，必须显式改这里。"""
    assert next_day.render_matrix(RESULT) == EXPECTED


def test_buckets_keep_the_fixed_order():
    """主线 → 活跃 → 蓄势。顺序反了，读者会先看到最不确定的那一档。"""
    out = next_day.render_matrix(RESULT)
    assert out.index("**主线：**") < out.index("**活跃：**") < out.index("**蓄势：**")


def test_dormant_bucket_is_labelled_not_a_candidate():
    """蓄势不是次日热点候选，这一行必须写明，否则会被读成明天的题材。"""
    out = next_day.render_matrix(RESULT)
    assert "**蓄势：**（蓄势池，非今日热点候选）" in out
    assert "**主线：**（蓄势池" not in out
    assert "**活跃：**（蓄势池" not in out
    # 内部 key 仍是「潜伏」，但不许漏到读者面前
    assert "潜伏" not in out


def test_roles_carry_the_tier_they_belong_to():
    """补涨要说是哪一档的补涨：同样一只票，主线补涨和蓄势补涨不是一回事。"""
    out = next_day.render_matrix(RESULT)
    assert "克来机电（主线补涨）" in out
    assert "华升股份（活跃补涨）" in out
    # 裸「（补涨）」已废弃：读者无法判断是哪一档
    assert "（补涨）" not in out.replace("主线补涨", "").replace("活跃补涨", "")


def test_stock_rows_do_not_carry_verify_labels():
    """个股行尾不再挂核验标签，消息面统一进「观察点」。"""
    result = {
        "rows": [
            {
                "bucket": "主线",
                "theme": "机器人概念",
                "stocks": ["波长光电", "迈赫股份"],
                "roles": [],
                "matched": [],
                "stock_verify": {
                    "波长光电": {"state": "none", "label": "今日无相关新闻", "hits": [], "reason": ""},
                    "迈赫股份": {"state": "new", "label": "今日有利好新闻", "hits": ["t"], "reason": ""},
                },
            }
        ]
    }
    out = next_day.render_matrix(result)
    assert "今日无相关新闻" not in out
    assert "今日有利好新闻" not in out
    assert "〔" not in out
    assert "- **机器人概念** · 波长光电、迈赫股份" in out


def test_watch_note_groups_stocks_by_state():
    """观察点：按利好／利空分组列个股，末尾一句统计。"""
    result = {
        "rows": [
            {
                "bucket": "主线",
                "theme": "机器人概念",
                "stocks": ["波长光电", "迈赫股份"],
                "roles": [],
                "matched": [],
                "verify": {"state": "new", "label": "今日有利好新闻"},
            },
            {
                "bucket": "活跃",
                "theme": "通信",
                "stocks": ["电科网安"],
                "roles": [],
                "matched": [],
                "verify": {"state": "adverse", "label": "今日有利空新闻"},
            },
            {
                "bucket": "潜伏",
                "theme": "电网概念",
                "stocks": ["平高电气"],
                "roles": [],
                "matched": [],
                "verify": {"state": "none", "label": "今日新闻中性"},
            },
        ]
    }
    out = next_day.render_matrix(result)
    assert "**今日有利好新闻**：1 个题材（机器人概念）" in out
    assert "**今日有利空新闻**：1 个题材（通信）" in out
    assert "详细信息请下滑阅读新闻正文。" in out
    # 个股不进这一块：票名在正文各块里已经有，这里只讲哪条线有事
    tail = out.split("今日有利好新闻")[1]
    assert "波长光电" not in tail
    assert "电科网安" not in tail
    # 中性那条不出现
    assert "平高电气" not in tail


def test_watch_note_silent_when_nothing_moved():
    """全都中性时整句不出现：宁可不提，也不印一句「今日全部无消息」。"""
    result = {
        "rows": [
            {
                "bucket": "主线",
                "theme": "芯片",
                "stocks": ["甲"],
                "roles": [],
                "matched": [],
                "verify": {"state": "none", "label": "今日新闻中性"},
            }
        ]
    }
    assert "今日有利好新闻" not in next_day.render_matrix(result)
    # 旧调用方不给 articles，连 verify 字段都没有，也不能印
    assert "今日有利好新闻" not in next_day.render_matrix(RESULT)


def test_rows_without_news_are_kept_not_filtered():
    """晚报点了、今天没消息的行要留着——它才是「有判断但没催化剂」的那一格。"""
    out = next_day.render_matrix(RESULT)
    assert "- **算力** · 中际旭创" in out
    # 没有 matched 就不该出现空的一段：不能有连着两个分隔符，也不能有空括号
    assert "·  · " not in out
    assert "（）" not in out


def test_fresh_themes_do_not_become_a_fourth_group():
    """晚报没点名的题材只回给调用方判断，不进渲染：多一组会变成第二张目录。"""
    out = next_day.render_matrix(RESULT)
    assert "消费电子" not in out


def test_short_roles_do_not_shift_onto_other_stocks():
    """roles 比 stocks 短时，多出来的票按普通成员显示，不许错位成补涨。"""
    result = {
        "rows": [
            {
                "bucket": "主线",
                "theme": "液冷",
                "stocks": ["甲", "乙", "丙"],
                "roles": ["补涨"],
                "matched": [],
            }
        ]
    }
    out = next_day.render_matrix(result)
    assert "- **液冷** · 甲（主线补涨）、乙、丙" in out


def test_pipes_and_newlines_are_neutralized():
    """成员名里的竖线会被读成表格，换行会把一行拆成两行。"""
    result = {
        "rows": [
            {
                "bucket": "主线",
                "theme": "A|B",
                "stocks": ["C\nD"],
                "roles": [],
                "matched": ["E|F"],
            }
        ]
    }
    out = next_day.render_matrix(result)
    assert "A／B" in out
    assert "E／F" in out
    assert "C D" in out
    assert "A|B" not in out


def test_source_line_is_fixed_not_date_dependent():
    """来源句固定为「前一交易日」：不写具体日期，读者要知道的是「这不是今天的盘面」。"""
    out = next_day.render_matrix(dict(RESULT, source_date="2026-12-01"))
    assert "*基于前一交易日 Kenny's Horizon 晚报盘面分析，成立与否以当日盘面为准*" in out
    assert "12-01" not in out


def test_empty_rows_render_nothing():
    """一条判断都没有时整块不出现，不能留一个只有标题的空壳。"""
    assert next_day.render_matrix({"rows": []}) == ""
    assert next_day.render_matrix({}) == ""
