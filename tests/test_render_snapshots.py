"""题材坐标的渲染快照：三个分组、补涨标注、潜伏说明、竖线转义。

2026-11-29 之前这一块只有渲染、没有守卫。改一个标点、删掉「潜伏池，非今日热点候选」
那句、或者让补涨票退回普通名字，都不会有测试变红——只有读者会发现。这里把一份固定的
cross 结果钉成逐字快照，再加几条结构性断言，覆盖快照本身读不出来的意图。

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
            "stocks": ["旋极信息", "捷众科技", "克来机电"],
            "roles": ["主攻", "主攻", "补涨"],
            "matched": ["半导体设备", "AI算力"],
            "stories": 2,
        },
        {
            "bucket": "主线",
            "theme": "算力",
            "badge": "",
            "stocks": ["中际旭创"],
            "roles": [],
            "matched": [],
            "stories": 0,
        },
        {
            "bucket": "活跃",
            "theme": "液冷服务器",
            "badge": "",
            "stocks": ["华升股份", "真视通"],
            "roles": ["补涨"],
            "matched": ["液冷"],
            "stories": 1,
        },
        {
            "bucket": "潜伏",
            "theme": "固态电池",
            "badge": "",
            "stocks": ["当升科技"],
            "roles": [],
            "matched": [],
            "stories": 0,
        },
    ],
}

EXPECTED = """### 今日建议关注题材

*据 11-27 晚报，〔〕内为今日新闻的回验*

**主线：**
- **芯片（116 家涨停）** · （半导体设备/AI算力） · 旋极信息、捷众科技、克来机电（补涨）
- **算力** · 中际旭创

**活跃：**
- **液冷服务器** · （液冷） · 华升股份（补涨）、真视通

**潜伏：**（潜伏池，非今日热点候选）
- **固态电池** · 当升科技
"""


def test_matrix_matches_the_snapshot():
    """逐字快照：多一个空格、少一个换行都算改版，必须显式改这里。"""
    assert next_day.render_matrix(RESULT) == EXPECTED


def test_buckets_keep_the_fixed_order():
    """主线 → 活跃 → 潜伏。顺序反了，读者会先看到最不确定的那一档。"""
    out = next_day.render_matrix(RESULT)
    assert out.index("**主线：**") < out.index("**活跃：**") < out.index("**潜伏：**")


def test_dormant_bucket_is_labelled_not_a_candidate():
    """潜伏不是次日热点候选，这一行必须写明，否则会被读成明天的题材。"""
    out = next_day.render_matrix(RESULT)
    assert "**潜伏：**（潜伏池，非今日热点候选）" in out
    assert "**主线：**（潜伏池" not in out
    assert "**活跃：**（潜伏池" not in out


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
    assert "- **液冷** · 甲（补涨）、乙、丙" in out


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


def test_source_date_is_shortened_to_month_day():
    """「据 11-27 晚报」是读者判断这行数字属于哪一天的唯一线索。"""
    result = dict(RESULT, source_date="2026-12-01")
    assert "*据 12-01 晚报，〔〕内为今日新闻的回验*" in next_day.render_matrix(result)
    # 没有日期就不编一行出来
    result = {k: v for k, v in RESULT.items() if k != "source_date"}
    assert "晚报，〔〕内为今日新闻的回验" not in next_day.render_matrix(result)


def test_empty_rows_render_nothing():
    """一条判断都没有时整块不出现，不能留一个只有标题的空壳。"""
    assert next_day.render_matrix({"rows": []}) == ""
    assert next_day.render_matrix({}) == ""
