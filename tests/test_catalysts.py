# -*- coding: utf-8 -*-
"""今日催化：对台政治表态过滤、境外主体锚点、上下午分段选条（2026-12-16）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import catalysts  # noqa: E402


def test_strait_politics_is_not_catalyst():
    text = (
        "【中央经济工作会议举行引发台湾各界高度关注 国台办回应】国务院台办举行例行新闻发布会。"
        "有记者问：中央经济工作会议12月9日至10日在北京举行，岛内舆论、台湾各界高度关注。"
    )
    assert catalysts._keep(text) is False
    text2 = "【国台办：支持包括两岸城市交流在内各领域交流合作】12月16日，国务院台办举行例行新闻发布会。"
    assert catalysts._keep(text2) is False


def test_foreign_subject_in_brackets_is_filtered():
    text = "【韩国政府将加强 AI、半导体监测 财政政策作用有望提升】韩国政府召集了宏观经济座谈会。"
    assert catalysts._keep(text) is False


def test_select_covers_morning_and_afternoon():
    items = []
    for i in range(9):
        items.append(
            {
                "time": f"10:{10 + i:02d}",
                "text": f"【部委发布第{i}项行动方案】国务院某部印发实施方案。",
                "boards": [],
                "official": True,
            }
        )
    for t in ("13:15", "14:56", "15:03"):
        items.append(
            {
                "time": t,
                "text": "【地方发布十五五规划】四川省发布新型能源体系规划。",
                "boards": [],
                "official": False,
            }
        )
    picked = catalysts._select(items)
    assert len(picked) == catalysts.MAX_ITEMS
    afternoon = [x for x in picked if x["time"] >= "11:30"]
    assert len(afternoon) >= 3, [x["time"] for x in picked]
    times = [x["time"] for x in picked]
    assert times == sorted(times)
