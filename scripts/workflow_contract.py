#!/usr/bin/env python3
"""workflow 结构契约：版本表只比对字节，这一层看 jobs 里少了什么。

版本表能发现「文件改了没同步」，发现不了「文件被重新上传过、字节对得上、却
少了 guard job」——2026-11-28 的 a9dde740 正是这样：post-market.yml 删掉整个
guard job、brief 的 needs/if、Record the signal version，同时把 cron 从 20:00
改到 18:30；文件照常提交，版本表跟着重算，两道闸一起放过，结果 11-30 晚报跑
了两次、微信推了两轮。

这一层只回答一个问题：每个 workflow 该有的 job、该挂的闸、该有的步骤，还在不在。

不引 PyYAML（CI 环境没装，pyproject 里也没有），用缩进扫描：
  jobs: 之后缩进 2 的 key        -> job 名
  job 内缩进 4 的 needs:/if:     -> 该 job 的依赖与条件
  steps: 之下缩进 6 的 - name:   -> 步骤名
workflow 的缩进由本仓库自己维护、风格固定，扫描比多引一个依赖更轻。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Tuple


# 每个 workflow 的契约。cron 是精确值：错开主路径是设计的一部分，不是可调参数。
CONTRACTS: Dict[str, Dict] = {
    ".github/workflows/post-market.yml": {
        # 20:00 Asia/Shanghai。主路径是 Cloudflare Worker 在 18:30 调 dispatch。
        "cron": ["0 12 * * 1-5"],
        "jobs": ["guard", "brief"],
        "gated": {"brief": "guard"},
        "steps": {
            "guard": ["Decide whether the fallback cron should run"],
            "brief": [
                "Check lianban has a page for the target close",
                "Build the brief",
                "Check the brief was written",
                "Set the brief date",
                "Commit the focus ledger",
                "Deploy to GitHub Pages",
                "Record the signal version",
                "Backfill and verify watchlist",
                "Record resonance shadow",
                "Push long image",
                "Check the WeChat push landed",
            ],
        },
    },
    ".github/workflows/daily-summary.yml": {
        # 10:20 兜底；主路径是 Worker 在 09:02 调 dispatch。
        "cron": ["20 2 * * *"],
        "jobs": ["guard", "daily-summary"],
        "gated": {"daily-summary": "guard"},
        "steps": {
            "daily-summary": ["Compute gate metrics", "Audit news noise"],
        },
    },
    ".github/workflows/mainline-matrix.yml": {
        # 19:40 兜底；主路径是 Worker 在 18:10 调 dispatch。
        "cron": ["40 11 * * 1-5"],
        "jobs": ["guard", "matrix"],
        "gated": {"matrix": "guard"},
        "steps": {},
    },
    ".github/workflows/data-size.yml": {
        # 每周日 20:00 Asia/Shanghai 起来，由 gate 步判「今天是不是本月最后一个
        # 周日」；cron 表达不了「最后一个周日」，所以契约锁的是这个每周日表达式。
        "cron": ["0 12 * * 0"],
        "jobs": ["size"],
        "gated": {},
        "steps": {
            "size": [
                "Decide whether this is the last Sunday",
                "Measure the data folder",
                "Commit the size log",
                "Fail when a limit is crossed",
            ],
        },
    },
    ".github/workflows/theme-pool-60d.yml": {
        "cron": ["30 7 * * 1-5", "10 8 * * 1-5"],
        "jobs": ["pool60d"],
        "gated": {},
        "steps": {
            "pool60d": ["Cache theme pool 60d lines", "Commit cache"],
        },
    },
}


def scan(text: str) -> Tuple[List[str], Dict[str, Dict]]:
    """从 workflow 文本里取出 cron 列表与 job 结构。"""
    cron: List[str] = []
    jobs: Dict[str, Dict] = {}
    cur: str | None = None
    in_steps = False
    in_jobs = False
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        if line.startswith("- cron:"):
            cron.append(line.split(":", 1)[1].strip().strip("'\""))
            continue
        if indent == 0:
            # 只有顶层 jobs: 之后缩进 2 的 key 才是 job；
            # on: 下的 schedule:/workflow_dispatch: 同样是缩进 2，不能算。
            in_jobs = line == "jobs:"
            cur, in_steps = None, False
            continue
        if not in_jobs:
            continue
        if indent == 2 and line.endswith(":") and not line.startswith("-"):
            cur = line[:-1].strip()
            jobs.setdefault(cur, {"needs": None, "if": None, "steps": []})
            in_steps = False
            continue
        if cur is None:
            continue
        if indent == 4:
            in_steps = line.startswith("steps:")
            if line.startswith("needs:"):
                jobs[cur]["needs"] = line.split(":", 1)[1].strip()
            elif line.startswith("if:"):
                jobs[cur]["if"] = line.split(":", 1)[1].strip()
            continue
        if in_steps and indent == 6 and line.startswith("- name:"):
            jobs[cur]["steps"].append(line.split(":", 1)[1].strip())
    return cron, jobs


def check(root: Path) -> List[str]:
    problems: List[str] = []
    for rel, want in CONTRACTS.items():
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} 不存在")
            continue
        cron, jobs = scan(path.read_text(encoding="utf-8"))

        for expr in want["cron"]:
            if expr not in cron:
                problems.append(
                    f"{rel} 的 cron 不含 '{expr}'（实际 {cron or '无'}）"
                )

        for job in want["jobs"]:
            if job not in jobs:
                problems.append(f"{rel} 缺少 job: {job}")

        for job, gate in want["gated"].items():
            if job not in jobs:
                continue  # 已在上一条报过，不重复
            got = jobs[job]
            if got["needs"] != gate:
                problems.append(
                    f"{rel} 的 {job}.needs 应为 {gate}，实际 {got['needs'] or '无'}"
                )
            expect_if = f"needs.{gate}.outputs.skip"
            if not (got["if"] or "").startswith(expect_if):
                problems.append(
                    f"{rel} 的 {job}.if 应以 '{expect_if}' 开头，实际 {got['if'] or '无'}"
                )

        for job, names in (want.get("steps") or {}).items():
            if job not in jobs:
                continue
            have = jobs[job]["steps"]
            for name in names:
                if name not in have:
                    problems.append(f"{rel} 的 {job} 缺少步骤: {name}")
    return problems


def describe(root: Path) -> str:
    out = []
    for rel in CONTRACTS:
        path = root / rel
        if not path.is_file():
            out.append(f"{rel}: 不存在")
            continue
        cron, jobs = scan(path.read_text(encoding="utf-8"))
        out.append(f"{rel}")
        out.append(f"  cron: {cron}")
        for job, info in jobs.items():
            need = f" needs={info['needs']}" if info["needs"] else ""
            cond = " if=✓" if info["if"] else ""
            out.append(f"  job {job}{need}{cond}  steps={len(info['steps'])}")
    return "\n".join(out)


def main(argv: List[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path(__file__).resolve().parents[1]
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    if "--list" in argv:
        print(describe(root))
        return 0
    problems = check(root)
    if problems:
        for p in problems:
            print(f"::error::workflow 契约不符: {p}")
        return 1
    print(f"workflow 契约一致：{len(CONTRACTS)} 个文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
