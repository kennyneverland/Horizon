#!/usr/bin/env python3
"""落盘容量月检：每月量一次 data/ 与整个仓库的体积，超阈值就红。

GitHub 对仓库的建议上限是 1 GB，单个文件超过 50 MB 会警告、超过 100 MB 直接
拒收。这套早晚报每天往仓库里写 data/market_history 与 data/zt_pool，一天两份，
不看就会慢慢长——所以每月 1 号量一次，把当月体积、较上月的增量、增长最快的
目录、最大的单文件写进 step summary，并推一张卡片。

阈值都在官方线以下留一截提前量：仓库 800 MB、data/ 400 MB、单文件 40 MB。
提醒比限制早到，才有时间删或归档。

用法：
    python3 scripts/data_size.py                 # 打印报告
    python3 scripts/data_size.py --write-log     # 追加一行到 data/size_log.jsonl
    python3 scripts/data_size.py --push          # 发卡片（读 HORIZON_WEBHOOK_URL）
    python3 scripts/data_size.py --check         # 超阈值退出 2，CI 用
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

MB = 1024 * 1024
KB = 1024
LIMIT_REPO = 800 * MB
LIMIT_DATA = 400 * MB
LIMIT_FILE = 40 * MB
TOP_DIRS = 3
TOP_FILES = 5
LOG_REL = "data/size_log.jsonl"
# .git 不参与统计：它随提交历史线性增长，跟 data 落盘是两回事，混进来会盖住真信号。
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"}


def _fmt(n: int) -> str:
    if n >= MB:
        return f"{n / MB:.1f} MB"
    if n >= KB:
        return f"{n / KB:.1f} KB"
    return f"{n} B"


def _fmt_delta(n: Optional[int]) -> str:
    if n is None:
        return "—"
    if n == 0:
        return "0 B"
    return ("+" if n > 0 else "-") + _fmt(abs(n))


def _walk(root: Path) -> Dict[str, Any]:
    """走一遍仓库，按「data/<子目录> 或 顶级目录」归集字节数。"""
    total = 0
    files = 0
    dirs: Dict[str, Dict[str, int]] = {}
    biggest: List[Dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                rel = path.relative_to(root).as_posix()
            except ValueError:
                continue
            # 月检日志自己也在 data/ 下：算进来「增长最快」会永远是 data/(根)，
            # 每月一行 400 B 的自增长盖住真正的增长点。
            if rel == LOG_REL:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            total += size
            files += 1
            parts = rel.split("/")
            if parts[0] == "data":
                key = "data/" + parts[1] if len(parts) > 2 else "data/(根)"
            else:
                key = parts[0]
            slot = dirs.setdefault(key, {"bytes": 0, "files": 0})
            slot["bytes"] += size
            slot["files"] += 1
            biggest.append({"path": rel, "bytes": size})
    biggest.sort(key=lambda x: -x["bytes"])
    return {"repo_bytes": total, "repo_files": files, "dirs": dirs, "max_files": biggest[:TOP_FILES]}


def measure(root: Path) -> Dict[str, Any]:
    info = _walk(root)
    data_bytes = sum(v["bytes"] for k, v in info["dirs"].items() if k.startswith("data/"))
    data_files = sum(v["files"] for k, v in info["dirs"].items() if k.startswith("data/"))
    info["data_bytes"] = data_bytes
    info["data_files"] = data_files
    return info


def _limits(cur: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    if cur["repo_bytes"] > LIMIT_REPO:
        problems.append(
            f"仓库 {_fmt(cur['repo_bytes'])} 超过 {_fmt(LIMIT_REPO)}（GitHub 建议 1 GB）"
        )
    if cur["data_bytes"] > LIMIT_DATA:
        problems.append(f"data/ {_fmt(cur['data_bytes'])} 超过 {_fmt(LIMIT_DATA)}")
    for item in cur["max_files"]:
        if item["bytes"] > LIMIT_FILE:
            problems.append(
                f"单文件 {item['path']} {_fmt(item['bytes'])} 超过 {_fmt(LIMIT_FILE)}"
                f"（GitHub 50 MB 警告、100 MB 拒收）"
            )
    return problems


def _read_log(path: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        return []
    return out


def _monthly_rate(logs: List[Dict[str, Any]], cur: Dict[str, Any]) -> Optional[float]:
    """按首末两条记录外推每月增量（字节）。只有一条记录时给不出速率。"""
    seq = [x for x in logs if isinstance(x.get("repo_bytes"), int)]
    if not seq:
        return None
    first = seq[0]
    try:
        d0 = dt.date.fromisoformat(str(first.get("date")))
        d1 = dt.date.fromisoformat(str(cur.get("date")))
    except ValueError:
        return None
    months = (d1.year - d0.year) * 12 + (d1.month - d0.month)
    if months <= 0:
        return None
    return (cur["repo_bytes"] - first["repo_bytes"]) / months


def render(cur: Dict[str, Any], prev: Optional[Dict[str, Any]], logs: List[Dict[str, Any]]) -> str:
    # 历史日志可能是旧版本写的、字段不全；缺的按空处理，别让月检自己崩掉。
    cur = {
        "repo_bytes": 0, "data_bytes": 0, "repo_files": 0, "data_files": 0,
        "dirs": {}, "max_files": [], "date": "", **cur,
    }
    out: List[str] = []
    out.append(f"## 落盘容量月检 {cur['date'][:7]}")
    out.append("")
    repo_delta = None
    data_delta = None
    if prev:
        repo_delta = cur["repo_bytes"] - int(prev.get("repo_bytes") or 0)
        data_delta = cur["data_bytes"] - int(prev.get("data_bytes") or 0)
    out.append("| 项 | 本月 | 较上月 |")
    out.append("|---|---|---|")
    out.append(
        f"| 仓库（不含 .git） | {_fmt(cur['repo_bytes'])} | {_fmt_delta(repo_delta)} |"
    )
    out.append(f"| data/ | {_fmt(cur['data_bytes'])} | {_fmt_delta(data_delta)} |")
    out.append(
        f"| 文件数 | {cur['repo_files']} 个（data/ {cur['data_files']} 个） | "
        f"{'—' if not prev else str(cur['repo_files'] - int(prev.get('repo_files') or 0)) + ' 个'} |"
    )
    out.append("")

    # 增长最快的目录：只看 data/，docs 的静态资源不随日报增长。
    if prev:
        prev_dirs = prev.get("dirs") or {}
        rows = []
        for key, val in cur["dirs"].items():
            if not key.startswith("data/"):
                continue
            delta = val["bytes"] - int((prev_dirs.get(key) or {}).get("bytes") or 0)
            if delta > 0:
                rows.append((delta, key, val["bytes"]))
        rows.sort(reverse=True)
        if rows:
            out.append("**增长最快**：" + "、".join(
                f"{k} {_fmt_delta(d)}（现 {_fmt(b)}）" for d, k, b in rows[:TOP_DIRS]
            ))
        else:
            out.append("**增长最快**：本月 data/ 各目录都没有增加")
        out.append("")

    out.append("**最大单文件**：")
    for item in cur["max_files"]:
        out.append(f"- `{item['path']}` {_fmt(item['bytes'])}")
    out.append("")

    rest = LIMIT_REPO - cur["repo_bytes"]
    rate = _monthly_rate(logs, cur)
    tail = f"距 {_fmt(LIMIT_REPO)} 预警线还剩 {_fmt(max(rest, 0))}"
    if rate and rate > 0:
        months = rest / rate
        tail += f"；按近 {len(logs)} 次记录平均 {_fmt_delta(int(rate))}/月外推，约 {months:.0f} 个月到线"
    elif rate is not None:
        tail += "；体积没有增长"
    else:
        tail += "；这是第一条记录，下个月起才能算增速"
    out.append(tail)

    problems = _limits(cur)
    if problems:
        out.append("")
        out.append("**已越线**：" + "；".join(problems))
    return "\n".join(out)


def _post(url: str, title: str, desp: str, timeout: float = 30.0) -> bool:
    """一条 POST，不重试：拒收的请求照样计额度，重发只会再烧一条。"""
    body = urllib.parse.urlencode({"title": title, "desp": desp}).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - 推送失败不该让月检本身失败
        print(f"size push: 发送失败（{exc}）", file=sys.stderr)
        return False
    try:
        code = json.loads(raw).get("code", 0)
    except ValueError:
        print(f"size push: 非 JSON 回执 {raw[:120]}", file=sys.stderr)
        return False
    if code in (0, "0", None):
        return True
    print(f"size push: 被拒 code={code} {raw[:200]}", file=sys.stderr)
    return False


def _push_all(text: str, cur: Dict[str, Any]) -> None:
    urls = os.environ.get("HORIZON_WEBHOOK_URL", "").strip()
    targets = [u.strip() for u in urls.replace("\n", ",").split(",") if u.strip()]
    if not targets:
        print("size push: 没有配置推送地址，跳过", file=sys.stderr)
        return
    title = f"落盘容量月检 {cur['date'][:7]}"
    short = f"仓库 {_fmt(cur['repo_bytes'])}，data/ {_fmt(cur['data_bytes'])}"
    for index, url in enumerate(targets):
        ok = _post(url, title, text)
        print(f"size push[{index + 1}/{len(targets)}]: {'ok' if ok else 'failed'}")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--write-log", action="store_true")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    cur = measure(root)
    cur["date"] = now.strftime("%Y-%m-%d")
    cur["max_file"] = cur["max_files"][0] if cur["max_files"] else None

    if args.check:
        problems = _limits(cur)
        for p in problems:
            print(f"::error::落盘容量: {p}")
        if problems:
            return 2
        print(f"落盘容量在阈值内：仓库 {_fmt(cur['repo_bytes'])}，data/ {_fmt(cur['data_bytes'])}")
        return 0

    log_path = root / LOG_REL
    logs = _read_log(log_path)
    prev = logs[-1] if logs else None
    text = render(cur, prev, logs)
    print(text)

    if args.write_log:
        # 同一天重跑只保留最后一条：月检可能被手动触发两次。
        seq = [x for x in logs if str(x.get("date")) != cur["date"]]
        seq.append(cur)
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(
                "\n".join(json.dumps(x, ensure_ascii=False) for x in seq) + "\n",
                encoding="utf-8",
            )
            print(f"\nsize log: 已记 {len(seq)} 条 -> {LOG_REL}")
        except OSError as exc:
            print(f"size log: 写不进去（{exc}）", file=sys.stderr)

    if args.push:
        _push_all(text, cur)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
