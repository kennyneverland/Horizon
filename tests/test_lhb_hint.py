# -*- coding: utf-8 -*-
"""龙虎榜块的标题要与排序键一致。

2026-12-11 验收偏差 3：页面写「净买额前 15」，实际 ``_sort_lhb_by_ratio`` 按
``net_pct_fmcap``（净买/流通市值）降序，绝对净额只作展示。读者按标题理解次序，
冰山冷热与红太阳的先后就会被读反。

口径：样本是站点给的净买额前 15 只（那是抓取范围），排序键是比例。标题要写
排序键，同时交代样本口径，两件事不能混成一句「净买额前 15」。
"""

from __future__ import annotations

from pathlib import Path

import scripts.post_market as pm  # noqa: F401 - 它负责把 scripts/ 放进 sys.path
from scripts import post_market_page as page

ROOT = Path(__file__).resolve().parents[1]


def _payload():
    return {
        "lhb": {
            "items": [
                {"name": "甲", "code": "000001", "net": "+1.2亿", "chg": "+3.1%"},
                {"name": "乙", "code": "000002", "net": "+0.8亿", "chg": "-1.4%"},
            ]
        },
        "concepts": {},
    }


def test_hint_names_the_real_sort_key():
    html = page._lhb_html(_payload())
    assert "按净买 / 流通市值从高到低" in html
    assert "样本是站点给出的净买额前 15 只" in html
    # 旧写法不能再出现：它把抓取范围当成了排序键。
    assert "净买额前 15</p>" not in html


def test_prompt_tells_model_not_to_write_net_amount_order():
    src = (ROOT / "scripts" / "post_market.py").read_text(encoding="utf-8")
    assert "不要把它写成「净买额前 15」" in src
