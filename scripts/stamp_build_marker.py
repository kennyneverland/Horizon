#!/usr/bin/env python3
"""给本期 summary 打 build 标记。

日期不自己算「今天」。2026-12-11 00:56 的早报空跑就是这么红的：延迟的
schedule 跨过零点，horizon 按 runner 的 UTC 日期写成 ``2026-12-10-summary-zh.md``，
而这段收尾按 Asia/Shanghai 算「今天」= 12-11，去找 12-11 的文件必然找不到。

现在改成读本次运行**实际写出**的文件名：runner 是干净 checkout，
``git status --porcelain`` 能直接给出这次改了哪几个。日期只有一个来源，
跨零点不会再劈叉。

判据仍是「今天该不该出报」，不是「今天的文件在不在」：

- 周六、周日不出报      -> notice + ``SUMMARY_SKIPPED=1``，后续 deploy/长图跳过（绿）
- 该出报却没写出文件     -> 红（早报没出来，读者收不到，不能绿）
- 文件在但一个都没打上   -> 红（front matter 不是 ``---`` 开头，产物坏了）

周末（周六、周日）按 Asia/Shanghai 的 weekday 判；market_calendar 的表只收落在周一到周五的
休市日，周末不进表，所以那里给不出「今天是周日」这个答案。

只给本次写出的文件打标，不碰历史 summary：否则 checkout 里任何一份没打过标
的旧文件都会被写成当前 build，长图那道 marker 闸就分不清「新图」与「旧图」。
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))
POSTS = Path("docs/_posts")
SUFFIX = "-summary-zh.md"


def written_summary_zh(root: Path = POSTS, *, runner=None) -> list[str]:
    """本次运行写出的 ``*-summary-zh.md`` 文件名，去重后按名字排序。

    ``-uall`` 是必要的：未跟踪文件默认按目录折叠成 ``?? docs/_posts/``，
    那样连文件名都拿不到，只能退回去自己算日期。

    ``--ignored`` 同样是必要的，2026-12-14 修：``.gitignore`` 里有
    ``docs/_posts/*.md``（summary 不入库，只随 gh-pages 发布），而 git status
    默认不报告被忽略的新文件——实测 ``?? `` 与 ``!!`` 都只由 ``--ignored`` 给出。
    缺这个参数时 ``written`` 恒为空，每天都会误判成「早报没生成」，
    连带跳过 Deploy 与 Push long image 两步：12-14 早报文字版已推送，
    长图与页面却整步没跑。
    """
    run = runner or subprocess.run
    proc = run(
        ["git", "status", "--porcelain", "-uall", "--ignored", "--", str(root)],
        capture_output=True,
        text=True,
    )
    names: list[str] = []
    for line in (proc.stdout or "").splitlines():
        line = line.rstrip()
        if len(line) < 4:
            continue
        # porcelain 的格式是 "XY <path>"，前三个字符是状态位与空格
        name = Path(line[3:].strip().strip('"')).name
        if name.endswith(SUFFIX):
            names.append(name)
    return sorted(set(names))


def main(
    argv: list[str] | None = None,
    *,
    root: Path = POSTS,
    runner=None,
    now: datetime | None = None,
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    build, env_path = argv[0], argv[1]
    now = now or datetime.now(CST)
    posts = sorted(root.glob(f"*{SUFFIX}"))

    if now.date().isoweekday() >= 6:
        which = "周六" if now.date().isoweekday() == 6 else "周日"
        print(f"::notice::{now:%Y-%m-%d} 是{which}，不出报：跳过 build 标记、部署与长图")
        with open(env_path, "a", encoding="utf-8") as fh:
            fh.write("SUMMARY_SKIPPED=1\n")
        return 0

    written = written_summary_zh(root, runner=runner)
    if not written:
        latest = posts[-1].name if posts else "（仓库里没有任何 summary）"
        raise SystemExit(
            f"::error::本次运行没有写出 summary-zh（北京时间 {now:%Y-%m-%d %H:%M}，"
            f"仓库里最新一份是 {latest}）：早报没生成"
        )

    day = written[-1][:10]
    by_name = {path.name: path for path in posts}
    missing = [name for name in written if name not in by_name]
    if missing:
        raise SystemExit(
            f"::error::git 显示写出了 {', '.join(missing)}，"
            f"但 {root} 下找不到：产物没落对目录"
        )

    stamped = 0
    stale: list[str] = []
    for name in written:
        path = by_name[name]
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            stale.append(name)
            continue
        head = text.split("\n---", 1)[0]
        if "build:" in head:
            continue
        path.write_text("---\n" + f"build: {build}\n" + text[4:], encoding="utf-8")
        stamped += 1

    print(f"build marker {build} stamped on {stamped} summary file(s)（本期 {day}）")
    if stale:
        raise SystemExit(
            f"::error::{day} 的 {len(stale)} 个 summary 没打上 build 标记"
            f"（front matter 不是以 --- 开头）：{', '.join(stale)}"
        )
    if stamped == 0:
        print(f"::notice::{day} 的 summary 已带 build 标记（重跑），不重复打标")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
