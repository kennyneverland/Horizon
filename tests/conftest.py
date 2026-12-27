from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


_WATCHED = (
    "data/analysis",
    "data/morning_history",
    "data/news_pool",
    "docs/_posts",
    "data/member_profiles",
    "data/dedup_trace",
)
_WATCHED_FILES = (
    "data/mainline_snapshot.json",
    "log/mainline_unresolved.json",
)


def _data_snapshot() -> set:
    snapshot = set()
    for name in _WATCHED:
        directory = ROOT / name
        if directory.is_dir():
            snapshot |= {
                name + "/" + entry.name for entry in directory.iterdir() if entry.is_file()
            }
    for rel in _WATCHED_FILES:
        path = ROOT / rel
        if path.is_file():
            stat = path.stat()
            snapshot.add(rel + " " + str(stat.st_size) + " " + str(stat.st_mtime_ns))
        else:
            snapshot.add(rel + " absent")
    return snapshot


@pytest.fixture(autouse=True)
def guard_repo_data_dir():
    # 护栏：测试不许在仓库 data/ 下留新文件。
    # data 三处埋点与 docs/_posts 都曾写死 _REPO_ROOT， 三处埋点一度直接写 _REPO_ROOT，
    # 跑一次测试就在真实仓库留下当天的档案。路径必须可注入，
    # 测试传临时目录才隔离得住。
    before = _data_snapshot()
    yield
    leaked = sorted(_data_snapshot() - before)
    assert not leaked, (
        "测试新建或覆盖了仓库里的运行产物，说明写入路径没走可注入的目录："
        + ", ".join(leaked)
    )


@pytest.fixture
def offline_focus_stage(monkeypatch):
    # focus stage 是 enrich_batch 的第一件事，走线程池去拉一百多只票的 K 线
    # （腾讯 501 退新浪），单次几秒到几十秒。测配额和批次逻辑的用例不该被
    # 真实行情拖住：本地网络快慢会直接决定用例红绿，CI 与本机跑的也不是一条链。
    from src.ai.enricher import ContentEnricher

    monkeypatch.setattr(ContentEnricher, "_refresh_focus_stage", lambda self: None)


@pytest.fixture(autouse=True)
def isolate_member_cache(tmp_path, monkeypatch):
    # 成员画像缓存与题材退役计数默认落在 data/member_profiles（相对 cwd），
    # 测试不注入就会写进真实仓库；这里统一指到临时目录。
    from src.processing import ashare_themes, member_profile

    cache = tmp_path / "member_profiles"
    monkeypatch.setattr(ashare_themes, "MEMBERS_CACHE_DIR", cache)
    monkeypatch.setattr(member_profile, "CACHE_DIR", cache)


@pytest.fixture(autouse=True)
def _fixed_weekday_clock(monkeypatch):
    """把 horizon 入口的「现在」钉在工作日。

    周末不出报的闸按当天日期判；用例不该跟着运行日历红绿——2026-12-12 是周六，
    闸一上线就有 7 个 CLI 用例被它提前 return 截断。周末分支由
    ``test_weekend_gate.py`` 直接测 ``_weekend_notice``，不依赖这里。
    """
    import datetime as _dt

    from src import main as _main

    cst = _dt.timezone(_dt.timedelta(hours=8))
    monkeypatch.setattr(
        _main, "_now_cst", lambda: _dt.datetime(2026, 12, 11, 9, 30, tzinfo=cst)
    )


@pytest.fixture(autouse=True)
def isolate_dedup_trace(tmp_path, monkeypatch):
    # 去重回放落盘默认写 data/dedup_trace，测试一律改到临时目录，避免污染仓库
    from src.processing import dedup_trace

    monkeypatch.setattr(dedup_trace, "TRACE_DIR", tmp_path / "dedup_trace")
