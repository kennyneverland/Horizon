"""开盘异动只有一个时点：09:45。

2026-12-11 验收发现口径劈成两半：orchestrator 按 09:40 抓，opening 的 CUT 与
标签却是 09:50（12-04 的 9b0464a 只改了后者）。结果 ``fbt <= 09:50`` 在 09:40
抓取时恒真、等于没过滤，标题却承诺了那十分钟。当天定口径为 09:45，这里锁住
三件事，少改一处就红。
"""

from __future__ import annotations

import ast
import asyncio
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture()
def opening():
    # opening.py 用相对导入，只能按包导入，不能按文件路径 exec
    from src.processing import opening as module

    return module


def test_cut_matches_its_label(opening):
    # 94500 必须就是 09:45:00，标签不许和截止口径各写一份
    hh, mm, ss = opening.CUT // 10000, opening.CUT // 100 % 100, opening.CUT % 100
    assert (hh, mm, ss) == (9, 45, 0)
    assert opening.CUT_LABEL == f"{hh:02d}:{mm:02d}"


def _fetch_opening_at_calls(path: pathlib.Path) -> list:
    """源码里每个 ``fetch_opening(...)`` 调用的 ``at=``：字面量元组或 opening.READ_AT。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name != "fetch_opening":
            continue
        for kw in node.keywords:
            if kw.arg != "at":
                continue
            if isinstance(kw.value, ast.Attribute) and kw.value.attr == "READ_AT":
                found.append("READ_AT")
                continue
            if not isinstance(kw.value, ast.Tuple):
                continue
            values = []
            for elt in kw.value.elts:
                if not (isinstance(elt, ast.Constant) and isinstance(elt.value, int)):
                    break
                values.append(elt.value)
            else:
                found.append((values[0], values[1]))
    return found


@pytest.mark.parametrize(
    "rel",
    ["src/orchestrator.py", "src/ai/summarizer.py"],
)
def test_every_fetch_opening_waits_until_0945(rel, opening):
    # 两个入口（正常路径与 snapshot 缺席的兜底路径）必须同一个取数时点：
    # 2026-12-21 起取数余量放到 09:50（READ_AT），描述口径仍是 09:45。
    assert opening.READ_AT == (9, 50)
    calls = _fetch_opening_at_calls(ROOT / rel)
    assert calls, f"{rel} 里找不到带 at= 的 fetch_opening 调用"
    resolved = [opening.READ_AT if c == "READ_AT" else c for c in calls]
    assert all(c == (9, 50) for c in resolved), calls


def test_prior_watch_defaults_to_the_same_label(monkeypatch):
    # 快照没带 window 时，晚报也不能自己写一个时点
    import scripts.post_market as pm

    monkeypatch.setattr(
        pm.next_day, "load", lambda day: {"watch": [{"if": "x", "then": "y"}]}
    )
    monkeypatch.setattr(
        pm.next_day,
        "opening_snapshot",
        lambda day: {"today": {"sealed_open": 1, "broken_open": 0}},
    )
    out = pm._prior_watch_input({"kpi": {}}, "2026-12-11")
    assert out["morning"]["window"] == pm.opening.CUT_LABEL


def test_late_opening_run_drops_block_and_does_not_save_snapshot(opening, tmp_path, monkeypatch):
    """延迟超过 15 分钟的重跑不能把盘中实时快照写成 09:45 存档。"""

    async def fake_wait(hour, minute):
        return float(opening.LATE_BOARDS_SECONDS + 1)

    async def fail_client(*args, **kwargs):
        raise AssertionError("late run should not open a network client")

    saved = []
    monkeypatch.setattr(opening, "_wait_until", fake_wait)
    monkeypatch.setattr(opening, "save_snapshot", lambda *args, **kwargs: saved.append(args))
    monkeypatch.setattr(opening.httpx, "AsyncClient", fail_client)

    result = asyncio.run(opening.fetch_opening("20261217", at=(9, 45), store=tmp_path))

    assert result is None
    assert saved == []
