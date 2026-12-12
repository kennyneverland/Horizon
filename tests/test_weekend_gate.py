"""周末不出报的主闸：放在 horizon 入口，生成与推送之前。

2026-12-12 周六 09:46 仍收到早报。查下来只有 workflow 收尾的 stamp_build_marker
判周日，而文字版推送在 ``uv run horizon`` 里就发出去了，收尾闸管不到。这里锁住
入口这道闸：周六、周日都不出报，回补与重跑用 ``--allow-weekend`` 放行。
"""

from __future__ import annotations

import datetime as dt
import sys

import pytest
from pathlib import Path

from src.main import _weekend_notice

CST = dt.timezone(dt.timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]


def test_weekday_passes():
    assert _weekend_notice(dt.datetime(2026, 12, 11, 9, 30, tzinfo=CST), allow_weekend=False) == ""


def test_saturday_and_sunday_are_blocked():
    sat = _weekend_notice(dt.datetime(2026, 12, 12, 9, 30, tzinfo=CST), allow_weekend=False)
    sun = _weekend_notice(dt.datetime(2026, 12, 13, 9, 30, tzinfo=CST), allow_weekend=False)
    assert "周六" in sat and "不出报" in sat
    assert "周日" in sun and "不出报" in sun


def test_allow_weekend_lets_a_backfill_through():
    """回补与重跑不能被自己挡住。"""
    assert (
        _weekend_notice(dt.datetime(2026, 12, 12, 9, 30, tzinfo=CST), allow_weekend=True) == ""
    )


# ---- 晚报：2026-12-13 补 ----------------------------------------------------
#
# 早报的闸 12-12 就位，晚报没有。晚报走的是休市闸：周日问不到东财当天的涨停池，
# 就判「休市」照推一份「休市提示」；东财答不上来时按开市处理，用周五的盘面写一份
# 周日的报。这里锁住入口：周日 18:30 准点触发也不取数、不出稿、不推送。

import importlib.util


def _load_post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_weekend", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_both_briefs_share_one_weekend_rule():
    """早报与晚报的判定是同一条，不各写一份。"""
    from src.main import _weekend_notice as morning
    from src.processing.weekend import weekend_notice

    sun = dt.datetime(2026, 12, 13, 18, 30, tzinfo=CST)
    assert morning(sun, allow_weekend=False) == weekend_notice(
        sun, allow_weekend=False, noun="报"
    )


def test_post_market_weekend_notice_names_the_evening_brief():
    post_market = _load_post_market()
    sun = dt.datetime(2026, 12, 13, 18, 30, tzinfo=CST)
    fri = dt.datetime(2026, 12, 11, 18, 30, tzinfo=CST)
    notice = post_market._weekend_notice(sun, allow_weekend=False)
    assert "周日" in notice and "不出晚报" in notice
    assert post_market._weekend_notice(fri, allow_weekend=False) == ""
    assert post_market._weekend_notice(sun, allow_weekend=True) == ""


def test_sunday_run_stops_before_collect(monkeypatch):
    """周日的报：不取数、不出稿、不推送。

    闸按「这份报的日期」判，所以用例直接指定日期，不依赖真实时钟。
    """
    post_market = _load_post_market()
    calls = []
    monkeypatch.setattr(post_market, "collect", lambda **kw: calls.append("collect"))
    monkeypatch.setattr(
        post_market, "_publish_closed", lambda *a, **k: calls.append("closed")
    )
    assert post_market.main(["--date", "2026-12-13", "--no-push"]) == 0
    assert calls == []


def test_allow_weekend_lets_an_evening_backfill_through(monkeypatch):
    """回补与重跑带 --allow-weekend：闸不挡，照常往下走。

    只验闸有没有放行：取数与休市判断都打桩，这条用例不触网、不写页面。
    """
    post_market = _load_post_market()
    # 收盘前的补发分支看的是真实墙钟，与周末闸无关；这里钉成「收盘后」，只验闸。
    monkeypatch.setattr(post_market, "_late_backfill_date", lambda *a, **k: None)
    monkeypatch.setattr(post_market, "_closed", lambda day: (False, ""))
    calls = []

    def _stop(**kw):
        calls.append("collect")
        raise SystemExit

    monkeypatch.setattr(post_market, "collect", _stop)
    with pytest.raises(SystemExit):
        post_market.main(["--date", "2026-12-13", "--allow-weekend", "--no-push"])
    assert calls == ["collect"]
