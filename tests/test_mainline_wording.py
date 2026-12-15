"""主线追踪与今日断档主线的展示措辞。"""

from __future__ import annotations

import scripts.post_market  # noqa: F401 - 先把 scripts/ 加进 sys.path
from scripts.post_market import _matrix_lines
from scripts.post_market_page import render_html


PAYLOAD = {
    "date": "2026-12-15",
    "kpi": {"date": "2026-12-15"},
    "matrix": {
        "dates": ["2026-12-15"],
        "day": {},
        "lines": [
            {
                "line": "食品饮料",
                "today": 1,
                "prev": 4,
                "delta1": -3,
                "delta3": -1,
                "streak": 3,
                "state": "退潮",
            },
            {
                "line": "数字经济(量子科技)",
                "today": 0,
                "prev": 3,
                "delta1": -3,
                "delta3": -3,
                "streak": 0,
                "state": "",
            },
        ],
    },
}


def test_page_mainline_rows_use_new_wording():
    html = render_html(PAYLOAD, {}, "")
    assert "连续3天进入主线" in html
    assert "连续 3 天</div>" not in html


def test_page_faded_block_uses_new_wording():
    html = render_html(PAYLOAD, {}, "")
    assert "<h2>今日断档主线</h2>" in html
    assert "今天断档的线" not in html
    assert "今日断档</div>" in html
    assert "连续 0 天" not in html


def test_matrix_lines_use_new_wording():
    text = "\n".join(_matrix_lines(PAYLOAD))
    assert "连续3天进入主线" in text
    assert "今日断档）" in text
    assert "连续 0 天" not in text
