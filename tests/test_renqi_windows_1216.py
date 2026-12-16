# -*- coding: utf-8 -*-
"""2026-12-16 人气榜：历史不足 30 日/1 年时，不把短样本标成近30日/近1年。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _payload(start: str, date: str = "2026-12-16", history_days: int = 14):
    return {
        "renqi": {
            "date": date,
            "history_start": start,
            "history_days": history_days,
            "rows": [
                {
                    "rank": 1,
                    "name": "常山北明",
                    "pct": "-10.02%",
                    "code": "000158",
                    "concepts": ["华为昇腾"],
                    "ths": 1,
                    "em": 1,
                    "streak": 14,
                    "d30": 14,
                    "d365": 14,
                }
            ],
        }
    }


def test_page_hides_30d_and_1y_when_history_too_short():
    import post_market_page

    html = post_market_page._renqi_html(_payload("2026-11-27"))
    assert "连续上榜 <b>14</b> 天" in html
    assert "近30日" not in html
    assert "近1年" not in html
    assert "历史记录不足 30 日 / 1 年时，不显示对应区间次数" in html


def test_page_shows_30d_only_after_30_day_span():
    import post_market_page

    html = post_market_page._renqi_html(_payload("2026-11-01", history_days=45))
    assert "近30日 <b>14</b> 次" in html
    assert "近1年" not in html


def test_page_shows_both_after_one_year_span():
    import post_market_page

    html = post_market_page._renqi_html(_payload("2025-12-01", history_days=380))
    assert "近30日 <b>14</b> 次" in html
    assert "近1年 <b>14</b> 次" in html


def test_push_lines_follow_same_windows():
    import renqi

    short = renqi.push_lines(_payload("2026-11-27")["renqi"])
    assert "连续14天" in short[1]
    assert "30日" not in short[1]
    assert "1年" not in short[1]

    full = renqi.push_lines(_payload("2025-12-01", history_days=380)["renqi"])
    assert "30日14次" in full[1]
    assert "1年14次" in full[1]
