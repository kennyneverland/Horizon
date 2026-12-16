# -*- coding: utf-8 -*-
"""宽概念不走 C 口径，回落行业口径并标明原因。

C = m / N，而 C >= 10% 等价于 m >= 0.1N。N 一大这条线就够不到：
12-10 实测同花顺「人形机器人」N=502、m=6，C=1.19%；
「机器人概念」N=1245、m=12，C=0.96%。若硬套 C，这条唯一的共振结论会消失。

所以给 C 设上界 N_MAX_FOR_C：超过它就不走 C，继续用行业口径（占当日已归类涨停），
并在条目上留下概念名与规模，由页面把原因写出来。

盯三件事：
  · 宽概念不得产生 caliber=concept 条目，也不得把行业口径那条挤掉；
  · 窄概念照常走 C，行业口径照常让位（不能为了宽概念把正常路径改坏）；
  · 页面不在每只题材后写「规模过大」等口径细节；板块说明统一交代成分股过多、涨停率失真，结论行只给结果。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)


def _members(n: int, start: int = 1) -> dict:
    return {
        "member_count": n,
        "members": [{"code": f"{i:06d}.SZ", "name": f"票{i}", "strength": None} for i in range(start, start + n)],
    }


def _case(wide_n: int, narrow_n: int):
    """涨停 59 只：前 6 只在两个概念里都有；宽/窄概念各 6 家涨停。"""
    wide = _members(wide_n, 1)
    narrow = _members(narrow_n, 1)
    pool = {f"{i:06d}" for i in range(1, 7)} | {f"9{i:05d}" for i in range(1, 54)}
    docs = [
        {
            "date": "2026-12-10",
            "kpi": {
                "limit_up": 59,
                "_themes": [
                    {"name": "宽题材", "limit_up": 6},
                    {"name": "窄题材", "limit_up": 6},
                    {"name": "其余", "limit_up": 47},
                ],
            },
            "strength_all": [],
        }
    ]
    members_doc = {"concepts": {"宽概念": wide, "窄概念": narrow}}
    theme_map = {"宽题材": "宽概念", "窄题材": "窄概念"}
    return docs, members_doc, theme_map, {"2026-12-10": pool}


def test_wide_concept_falls_back_to_industry():
    from src.processing.theme_streak import compute_streaks

    docs, members_doc, theme_map, pools = _case(wide_n=500, narrow_n=100)
    res = compute_streaks(
        docs, members_doc=members_doc, theme_map=theme_map, limit_up_pools=pools
    )
    rows = res["streaks"]

    # 宽概念不出 C 条目
    assert "宽概念" not in [r["name"] for r in rows if r["caliber"] == "concept"]
    # 但行业口径那条还在，且带上了概念名与规模
    wide_row = [r for r in rows if r["name"] == "宽题材"][0]
    assert wide_row["caliber"] == "industry"
    assert wide_row["latest_wide_concept"] == "宽概念"
    assert wide_row["latest_wide_concept_members"] == 500
    assert wide_row["latest_limit_up"] == 6
    assert wide_row["latest_share_pct"] == 10.2

    # 窄概念照常走 C，行业口径让位（不出现重复的「窄题材」行业条目）
    narrow_row = [r for r in rows if r["name"] == "窄概念"][0]
    assert narrow_row["caliber"] == "concept"
    assert narrow_row["latest_in_concept_rate"] == 6.0
    assert narrow_row["latest_wide_concept"] is None
    assert "窄题材" not in [r["name"] for r in rows]


def test_narrow_concept_unchanged_below_bound():
    """N=117（量子科技）在上界内，仍按 C 判。"""
    from src.processing.theme_streak import compute_streaks

    docs, members_doc, theme_map, pools = _case(wide_n=117, narrow_n=117)
    res = compute_streaks(
        docs, members_doc=members_doc, theme_map=theme_map, limit_up_pools=pools
    )
    row = [r for r in res["streaks"] if r["name"] == "宽概念"][0]
    assert row["caliber"] == "concept"
    assert row["latest_wide_concept"] is None


def test_page_omits_wide_concept_caliber_note_from_row():
    import post_market_page

    row = {
        "name": "机器人概念",
        "caliber": "industry",
        "days": 4,
        "latest_limit_up": 6,
        "latest_share_pct": 10.2,
        "latest_share_comparable": True,
        "latest_wide_concept": "人形机器人",
        "latest_wide_concept_members": 502,
        "latest_in_concept_rate": None,
        "latest_board_pct_rel": 0.04,
        "news_count": 1,
        "news": [{"title": "某机器人公司中标", "url": "https://example.com/a"}],
    }
    html = post_market_page._resonance_html(
        {
            "resonance": {
                "news_available": True,
                "news_days": 7,
                "news_total": 100,
                "market_total": 59,
                "resonated": [row],
                "strong_only": [],
                "counts": {"streaks": 1, "resonated": 1, "strong_only": 0},
            }
        }
    )
    assert "人形机器人" not in html
    assert "502 只" not in html
    assert "规模过大" not in html
    assert "暂无成分表" not in html
    assert "行业口径" not in html
    assert "成分股过多" in html
    assert "占当日已归类涨停 10.2%" in html
