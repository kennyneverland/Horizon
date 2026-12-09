from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


DATA_DIR = ROOT / "data"
_WATCHED = ("analysis", "morning_history", "news_pool")


def _data_snapshot() -> set:
    snapshot = set()
    for name in _WATCHED:
        directory = DATA_DIR / name
        if directory.is_dir():
            snapshot |= {
                name + "/" + entry.name for entry in directory.iterdir() if entry.is_file()
            }
    return snapshot


@pytest.fixture(autouse=True)
def guard_repo_data_dir():
    # 护栏：测试不许在仓库 data/ 下留新文件。
    # analysis / morning_history / news_pool 三处埋点一度直接写 _REPO_ROOT，
    # 跑一次测试就在真实仓库留下当天的档案。埋点必须走 storage.data_dir，
    # 测试传临时目录才隔离得住。
    before = _data_snapshot()
    yield
    leaked = sorted(_data_snapshot() - before)
    assert not leaked, (
        "测试在仓库 data/ 下新建了文件，说明写入路径绕过了 storage.data_dir："
        + ", ".join(leaked)
    )
