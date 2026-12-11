"""dispatch_guard 的时间窗：延迟的 schedule 跨过零点后必须自己挡住。

2026-12-11 00:56 的早报空跑：12-10 02:20 UTC 的兜底 cron 被压了 14h36m，
跨过北京零点后 guard 用「今天」探页面（次日当然 404）而放行。
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "dispatch_guard_under_test", ROOT / "scripts" / "dispatch_guard.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def guard(monkeypatch):
    module = _load()
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setenv("GITHUB_REPOSITORY", "kennyneverland/Horizon")
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setenv(
        "GUARD_PRODUCT_URL", "https://example.invalid/{ymd}/summary-zh.html"
    )
    for name in ("GUARD_WINDOW", "GUARD_ARTIFACT", "GITHUB_OUTPUT"):
        monkeypatch.delenv(name, raising=False)

    probes: list[str] = []
    monkeypatch.setattr(
        module, "_probe", lambda url, timeout=20: probes.append(url) or 404
    )
    monkeypatch.setattr(module, "_get", lambda url, token: {"workflow_runs": []})
    module.probes = probes
    return module


def _freeze(module, monkeypatch, hour, minute=0, day=11):
    moment = dt.datetime(2026, 12, day, hour, minute, tzinfo=module.SH)
    monkeypatch.setattr(module, "_now", lambda: moment)
    return moment


def _skip(capsys) -> bool:
    out = capsys.readouterr().out
    assert "skip=" in out, out
    return "skip=true" in out


def test_late_schedule_outside_window_is_skipped(guard, monkeypatch, capsys):
    monkeypatch.setenv("GUARD_WINDOW", "8-12")
    _freeze(guard, monkeypatch, 0, 56)  # 实测那次：北京 12-11 00:56
    assert guard.main() == 0
    assert _skip(capsys)
    assert guard.probes == []  # 窗口外连页面都不探


def test_schedule_inside_window_probes(guard, monkeypatch, capsys):
    monkeypatch.setenv("GUARD_WINDOW", "8-12")
    _freeze(guard, monkeypatch, 10, 20)  # 兜底 cron 的预期时刻
    assert guard.main() == 0
    assert not _skip(capsys)
    assert len(guard.probes) == 1


def test_dispatch_bypasses_window(guard, monkeypatch, capsys):
    monkeypatch.setenv("GUARD_WINDOW", "8-12")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    _freeze(guard, monkeypatch, 0, 56)
    assert guard.main() == 0
    assert not _skip(capsys)
    assert guard.probes == []


def test_unparsable_window_is_ignored(guard, monkeypatch, capsys):
    monkeypatch.setenv("GUARD_WINDOW", "oops")
    _freeze(guard, monkeypatch, 0, 56)
    assert guard.main() == 0
    assert not _skip(capsys)
    assert len(guard.probes) == 1


@pytest.mark.parametrize(
    "window,hour,expected",
    [
        ("8-12", 8, True),
        ("8-12", 11, True),
        ("8-12", 12, False),
        ("8-12", 7, False),
        ("22-2", 23, True),
        ("22-2", 1, True),
        ("22-2", 2, False),
    ],
)
def test_in_window_edges(guard, window, hour, expected):
    moment = dt.datetime(2026, 12, 11, hour, 0, tzinfo=guard.SH)
    assert guard._in_window(moment, window) is expected
