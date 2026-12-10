"""晚报入口的两道闸：收盘前跑起来该补哪一天，以及把最终日期交回 workflow。

2026-12-10 10:44，被 GitHub 压了 14 小时的 schedule 跑到盘中，把 status=active 的
盘中数据当成收盘出了报、发了页、推了微信。直接原因不是延迟本身——延迟此前已经
发生过一次——而是 workflow 无条件传 ``--date``，把 ``if not args.date`` 那道闸绕过了。

这里锁两件事：
1. ``_late_backfill_date`` 的分支：盘中/盘前补上一个工作日，收盘后照常出今天的报，
   显式 ``--date`` 一律不补。
2. ``_export_target`` 把最终日期写进 GITHUB_ENV，后续步骤才不会按猜的 TARGET
   去取 market_history、写 commit message。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SH = timezone(timedelta(hours=8))


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_entry_gate", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _at(month, day, hour, minute=0):
    return datetime(2026, month, day, hour, minute, tzinfo=SH)


def test_intraday_run_backfills_the_previous_session(post_market):
    """10:44 那次：周四盘中跑起来，补周三，不出周四的报。"""
    assert post_market._late_backfill_date(_at(12, 10, 10, 44), None) == "2026-12-09"


def test_monday_premarket_run_backfills_friday(post_market):
    """周一早上没有「昨天」，要退到上一个工作日，不能退到周日。"""
    assert post_market._late_backfill_date(_at(12, 14, 9, 0), None) == "2026-12-11"


def test_lunch_break_is_still_before_the_close(post_market):
    """午休（12:00 前后）站点 status=lunch，同样不该出今天的报。"""
    assert post_market._late_backfill_date(_at(12, 10, 12, 30), None) == "2026-12-09"


def test_on_time_run_builds_todays_brief(post_market):
    """18:30 准点那次不受影响。"""
    assert post_market._late_backfill_date(_at(12, 10, 18, 30), None) is None


def test_the_boundary_is_five_past_three(post_market):
    """15:04 仍算没收盘；15:05 起放行。与 catalysts 的盘中窗口同一个边界。"""
    assert post_market._late_backfill_date(_at(12, 10, 15, 4), None) == "2026-12-09"
    assert post_market._late_backfill_date(_at(12, 10, 15, 5), None) is None


def test_explicit_date_is_never_backfilled(post_market):
    """--date 是人在指定历史日期，不是被延迟的定时任务，一律放行。"""
    assert post_market._late_backfill_date(_at(12, 10, 10, 44), "2026-12-01") is None


def test_export_target_writes_github_env(post_market, tmp_path, monkeypatch):
    env_file = tmp_path / "github_env"
    env_file.write_text("TARGET=2026-12-10\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_ENV", str(env_file))

    post_market._export_target("2026-12-09")

    lines = env_file.read_text(encoding="utf-8").splitlines()
    # 后写覆盖先写：workflow 先写了一个猜的 TARGET，脚本这一行必须在后面。
    assert lines[-1] == "TARGET=2026-12-09"


def test_export_target_is_a_noop_outside_actions(post_market, monkeypatch):
    monkeypatch.delenv("GITHUB_ENV", raising=False)
    post_market._export_target("2026-12-09")  # 不抛就是通过


class _FakeResp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_page_online_true_only_for_200(post_market, monkeypatch):
    """线上探测只认 200：404 与网络异常都必须当「没有」，否则该补的报会被跳过。"""
    import urllib.request

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, timeout=10: _FakeResp(200)
    )
    assert post_market._page_online("https://example.com/x.html") is True

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, timeout=10: _FakeResp(404)
    )
    assert post_market._page_online("https://example.com/x.html") is False


def test_page_online_swallows_network_errors(post_market, monkeypatch):
    """探测炸了不能把整个 run 带下去，只能当「没有」。"""
    import urllib.request

    def boom(req, timeout=10):
        raise OSError("network down")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert post_market._page_online("https://example.com/x.html") is False
