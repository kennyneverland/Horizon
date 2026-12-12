"""Stamp summary build marker 的日期来源：读实际写出的文件名，不自己算今天。

2026-12-11 00:56 的空跑：12-10 02:20 UTC 的兜底 cron 被压了 14h36m，跨过北京
零点后 horizon 按 runner 的 UTC 日期写成 ``2026-12-10-summary-zh.md``，而收尾
按 Asia/Shanghai 找 12-11 的文件，必然找不到。这里锁住「日期只有一个来源」。
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "stamp_build_marker_under_test", ROOT / "scripts" / "stamp_build_marker.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Proc:
    def __init__(self, stdout: str = ""):
        self.stdout = stdout
        self.returncode = 0


@pytest.fixture()
def stamp():
    return _load()


def _runner(names, calls=None):
    """假的 git：只回放「本次写出了这几个文件」。"""

    def run(cmd, **kwargs):
        if calls is not None:
            calls.append(list(cmd))
        return _Proc("".join(f"?? docs/_posts/{name}\n" for name in names))

    return run


def _write(root: pathlib.Path, name: str, body: str = "---\ntitle: t\n---\n正文\n"):
    path = root / name
    path.write_text(body, encoding="utf-8")
    return path


def _cst(stamp, day, hour=9, minute=40):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=stamp.CST)


def _front(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8").split("\n---", 1)[0]


def test_cross_midnight_uses_written_file_not_today(stamp, tmp_path, capsys):
    # 实测那次：北京时间已是 12-11 00:56，写出的却是 12-10 的文件。
    _write(tmp_path, "2026-12-10-summary-zh.md")
    code = stamp.main(
        ["20261211T005600Z", str(tmp_path / "env")],
        root=tmp_path,
        runner=_runner(["2026-12-10-summary-zh.md"]),
        now=_cst(stamp, 11, 0, 56),
    )
    assert code == 0
    text = (tmp_path / "2026-12-10-summary-zh.md").read_text(encoding="utf-8")
    assert text.startswith("---\nbuild: 20261211T005600Z\ntitle: t\n---\n")
    assert "stamped on 1" in capsys.readouterr().out


def test_missing_summary_is_red(stamp, tmp_path):
    _write(tmp_path, "2026-12-09-summary-zh.md")
    with pytest.raises(SystemExit) as exc:
        stamp.main(
            ["B", str(tmp_path / "env")],
            root=tmp_path,
            runner=_runner([]),
            now=_cst(stamp, 11),
        )
    message = str(exc.value)
    assert "::error::" in message
    # 报出仓库里最新一份，便于一眼看出停在哪天
    assert "2026-12-09-summary-zh.md" in message


def test_broken_front_matter_is_red_and_untouched(stamp, tmp_path):
    path = _write(tmp_path, "2026-12-11-summary-zh.md", body="# 没有 front matter\n")
    with pytest.raises(SystemExit) as exc:
        stamp.main(
            ["B", str(tmp_path / "env")],
            root=tmp_path,
            runner=_runner(["2026-12-11-summary-zh.md"]),
            now=_cst(stamp, 11),
        )
    assert "::error::" in str(exc.value)
    assert path.read_text(encoding="utf-8") == "# 没有 front matter\n"


def test_one_broken_file_among_good_ones_is_red(stamp, tmp_path):
    # 不许因为「有一个打上了」就放过坏掉的产物
    _write(tmp_path, "2026-12-11-summary-zh.md")
    _write(tmp_path, "2026-12-11b-summary-zh.md", body="坏文件\n")
    with pytest.raises(SystemExit) as exc:
        stamp.main(
            ["B", str(tmp_path / "env")],
            root=tmp_path,
            runner=_runner(["2026-12-11-summary-zh.md", "2026-12-11b-summary-zh.md"]),
            now=_cst(stamp, 11),
        )
    assert "2026-12-11b-summary-zh.md" in str(exc.value)


def test_rerun_does_not_double_stamp(stamp, tmp_path, capsys):
    path = _write(
        tmp_path, "2026-12-11-summary-zh.md", body="---\nbuild: OLD\ntitle: t\n---\n正文\n"
    )
    code = stamp.main(
        ["NEW", str(tmp_path / "env")],
        root=tmp_path,
        runner=_runner(["2026-12-11-summary-zh.md"]),
        now=_cst(stamp, 11),
    )
    assert code == 0
    assert _front(path) == "---\nbuild: OLD\ntitle: t"
    assert "重跑" in capsys.readouterr().out


def test_sunday_skips_without_writing(stamp, tmp_path):
    # 2026-12-11 是周五，12-13 是周日
    env = tmp_path / "env"
    code = stamp.main(
        ["B", str(env)], root=tmp_path, runner=_runner([]), now=_cst(stamp, 13)
    )
    assert code == 0
    assert env.read_text(encoding="utf-8") == "SUMMARY_SKIPPED=1\n"


def test_history_summary_is_not_stamped(stamp, tmp_path):
    # 只给本期写出的文件打标，历史文件不能被写成当前 build
    old = _write(tmp_path, "2026-12-09-summary-zh.md")
    _write(tmp_path, "2026-12-11-summary-zh.md")
    stamp.main(
        ["B", str(tmp_path / "env")],
        root=tmp_path,
        runner=_runner(["2026-12-11-summary-zh.md"]),
        now=_cst(stamp, 11),
    )
    assert "build:" not in _front(old)


def test_written_but_not_on_disk_is_red(stamp, tmp_path):
    _write(tmp_path, "2026-12-09-summary-zh.md")
    with pytest.raises(SystemExit) as exc:
        stamp.main(
            ["B", str(tmp_path / "env")],
            root=tmp_path,
            runner=_runner(["2026-12-11-summary-zh.md"]),
            now=_cst(stamp, 11),
        )
    assert "没落对目录" in str(exc.value)


def test_git_status_asks_for_all_untracked(stamp, tmp_path):
    # 不带 -uall 时未跟踪文件会折叠成 "?? docs/_posts/"，文件名就丢了
    _write(tmp_path, "2026-12-11-summary-zh.md")
    calls: list[list[str]] = []
    stamp.main(
        ["B", str(tmp_path / "env")],
        root=tmp_path,
        runner=_runner(["2026-12-11-summary-zh.md"], calls),
        now=_cst(stamp, 11),
    )
    assert "-uall" in calls[0]


def test_saturday_is_skipped_too(stamp, tmp_path):
    """周六与周日一样不出报（2026-12-12 修：此前只挡周日，周六照发）。"""
    env = tmp_path / "env"
    env.write_text("", encoding="utf-8")
    rc = stamp.main(
        ["20261212T000000Z", str(env)],
        root=tmp_path,
        runner=_runner([]),
        now=dt.datetime(2026, 12, 12, 9, 30, tzinfo=stamp.CST),
    )
    assert rc == 0
    assert "SUMMARY_SKIPPED=1" in env.read_text(encoding="utf-8")
