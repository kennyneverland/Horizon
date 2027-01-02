#!/usr/bin/env python3
"""版本表：把交接文档 7.1 那 29 个文件的字节数与 blob sha 锁成一张表。

这张表只做一件事：其中任何一个文件被人改了，表里的 sha 就对不上，接手的人不必
再逐个抓远端比对，CI 直接点名是哪一行漂了。（7.1 是 2026-11-28 12:33 人工核的，
当晚 A3/A4 一动就有四行过期。）

用法：
    python scripts/version_table.py --write    # 重新生成 docs/version-table.md
    python scripts/version_table.py --check    # CI 用：逐行比对，不一致就红

判据是逐行比对而不是整份文件快照：报错按文件点名，写清表里的值与实际值。
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

# 这份清单本身不受校验（自指没有意义）：CI 只按它逐行比对，不会反过来看它。
# 两个方向的后果得说清，别记反了：
#   * 加进清单但忘了重跑 --write → 表里缺行，--check 报「版本表缺行」，红；
#   * 该锁的文件却忘了往这里加 → 没有任何提示。这一条才是真空白，不靠 CI 提醒。
FILES = (
    "scripts/post_market.py",
    "scripts/post_market_page.py",
    "scripts/lianban_extra.py",
    "scripts/renqi.py",
    "scripts/mainline_matrix.py",
    "scripts/long_image.py",
    "scripts/dispatch_guard.py",
    "scripts/audit_llm_usage.py",
    "scripts/news_noise_audit.py",
    "src/ai/enricher.py",
    "src/ai/summarizer.py",
    "src/processing/market_calendar.py",
    "src/processing/next_day.py",
    "src/processing/asia_open.py",
    "src/processing/opening.py",
    "src/processing/overnight.py",
    "src/processing/session.py",
    "src/processing/premarket.py",
    "src/processing/conduction.py",
    "src/processing/theme_weight.py",
    "src/processing/eastmoney.py",
    "src/processing/turnover.py",
    "src/processing/ths_quotes.py",
    "src/processing/lianban_calendar.py",
    "src/processing/digest_rules.py",
    "src/processing/focus_ledger.py",
    "src/processing/focus_history.py",
    "src/processing/price_stage.py",
    ".github/workflows/daily-summary.yml",
    ".github/workflows/post-market.yml",
    ".github/workflows/theme-pool-60d.yml",
    ".github/workflows/mainline-matrix.yml",
    ".github/workflows/push-longimage.yml",
    ".github/workflows/deploy-docs.yml",
    "scripts/data_size.py",
    "scripts/morning_eval.py",
    ".github/workflows/data-size.yml",
    "src/processing/morning_history.py",
)

HEADER = (
    "<!-- 由 scripts/version_table.py --write 生成；CI 用 --check 逐行比对，不要手改。 -->",
    "",
    "| 文件 | 字节 | blob sha |",
    "|---|---|---|",
)


def _root(explicit: str | None) -> Path:
    return Path(explicit).resolve() if explicit else Path(__file__).resolve().parents[1]


def _rows(root: Path) -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    for rel in FILES:
        path = root / rel
        if not path.is_file():
            raise SystemExit(f"::error::版本表列出了不存在的文件：{rel}")
        data = path.read_bytes()
        # 2026-12-30：Windows 本地工作区可能被 autocrlf 转成 CRLF，而仓库与 CI 是 LF；
        # 版本表锁的是入库内容，统一按 LF 计算，避免本地 --write 出与 CI 不一致的行。
        if b"\r\n" in data:
            data = data.replace(b"\r\n", b"\n")
        # 与 git hash-object 同一算法：sha1("blob <len>\\0" + bytes)
        digest = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()[:8]
        out.append((rel, len(data), digest))
    return out


def render(root: Path) -> str:
    lines = list(HEADER)
    for rel, size, digest in _rows(root):
        lines.append(f"| `{rel}` | {size:,} | `{digest}` |")
    return "\n".join(lines) + "\n"


def _parse(text: str) -> dict[str, tuple[int, str]]:
    table: dict[str, tuple[int, str]] = {}
    for line in text.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 3:
            continue
        table[cells[0].strip("`")] = (int(cells[1].replace(",", "")), cells[2].strip("`"))
    return table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="版本表的生成与校验")
    parser.add_argument("--write", action="store_true", help="重新生成 docs/version-table.md")
    parser.add_argument("--check", action="store_true", help="逐行比对，不一致返回 1")
    parser.add_argument("--root", default=None, help="仓库根，默认脚本所在仓库")
    args = parser.parse_args(argv)
    root = _root(args.root)
    table_path = root / "docs" / "version-table.md"

    if args.write:
        table_path.parent.mkdir(parents=True, exist_ok=True)
        table_path.write_text(render(root), encoding="utf-8", newline="\n")
        print(f"已写入 {table_path.relative_to(root)}：{len(FILES)} 行")
        return 0
    if not args.check:
        parser.error("需要 --write 或 --check 之一")

    if not table_path.is_file():
        print(f"::error::版本表不存在：{table_path.relative_to(root)}（先跑 --write）")
        return 1

    table = _parse(table_path.read_text(encoding="utf-8"))
    problems: list[str] = []
    for rel, size, digest in _rows(root):
        if rel not in table:
            problems.append(f"版本表缺行: {rel}")
            continue
        old_size, old_digest = table[rel]
        if (old_size, old_digest) != (size, digest):
            problems.append(
                f"版本表与远端不一致: {rel}（表里 {old_size:,}/{old_digest}，实际 {size:,}/{digest}）"
            )
    for rel in sorted(set(table) - set(FILES)):
        problems.append(f"版本表多出一行: {rel}")

    if problems:
        for problem in problems:
            print(f"::error::{problem}")
        return 1
    print(f"版本表一致：{len(FILES)} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
