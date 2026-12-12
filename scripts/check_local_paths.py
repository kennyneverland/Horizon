"""本机绝对路径防回归检查（第三批第 10 项）。

仓库是公开的，任何一处本机绝对路径都会泄露机器结构与用户名。
2026-12-13 全仓扫描已为 0 命中，本脚本用来防止以后被写回去。

只读，不改任何文件。默认退出码 0（体检不该让流程变红），--strict 才返回 1。

用法：
    python scripts/check_local_paths.py
    python scripts/check_local_paths.py --strict
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUFFIXES = {".py", ".md", ".json", ".yml", ".yaml", ".toml", ".txt", ".cfg", ".ini"}
# 这些目录不扫：.git 是元数据，log/ 与 outputs/ 是运行产物，tests 里可能有示例路径。
SKIP_DIRS = {".git", "log", "outputs", "node_modules", "__pycache__", ".venv", ".uv"}

# 判据：只报「真实用户名」。脱敏后的占位符（如 C:\\Users\\<用户名>）不算泄露，
# 否则修完之后脚本会一直报自己刚写的占位符。
PATTERNS = [
    (re.compile(r"[A-Za-z]:\\+Users\\+(?!<)", re.I), "Windows 用户目录"),
    (re.compile(r"[A-Za-z]:/Users/(?!<)", re.I), "Windows 用户目录（正斜杠）"),
    (re.compile(r"file://[A-Za-z]:", re.I), "file:// 本地地址"),
    (re.compile(r"/Users/[A-Za-z0-9_.-]+/"), "macOS 用户目录"),
    (re.compile(r"/home/[A-Za-z0-9_.-]+/"), "Linux 用户目录"),
]

MAX_HITS_SHOWN = 40


def load_ignored() -> tuple:
    """读 .gitignore 的显式条目。未入库的文件不构成泄露，不该报。"""
    gi = ROOT / ".gitignore"
    files, dirs = set(), set()
    if not gi.exists():
        return files, dirs
    for line in gi.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        if line.endswith("/"):
            dirs.add(line.rstrip("/"))
        elif not any(ch in line for ch in "*?["):
            files.add(line)
    return files, dirs


def iter_files():
    ignored_files, ignored_dirs = load_ignored()
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in SUFFIXES:
            continue
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        # 脚本自身的正则字面量里就写着要检查的模式，不跳过会自匹配
        if rel.as_posix() == "scripts/check_local_paths.py":
            continue
        rel_s = rel.as_posix()
        if rel_s in ignored_files:
            continue
        if any(rel_s.startswith(d + "/") for d in ignored_dirs):
            continue
        yield p, rel


def main(argv: list) -> int:
    strict = "--strict" in argv
    hits = []
    scanned = 0

    for path, rel in iter_files():
        scanned += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for pat, label in PATTERNS:
                m = pat.search(line)
                if m:
                    hits.append((str(rel), lineno, label, m.group(0)))
                    break

    print(f"扫描 {scanned} 个文本文件（跳过 {', '.join(sorted(SKIP_DIRS))}）")

    if not hits:
        print("未发现本机绝对路径")
        return 0

    print(f"发现 {len(hits)} 处：")
    for rel, lineno, label, frag in hits[:MAX_HITS_SHOWN]:
        print(f"  {rel}:{lineno}  [{label}]  {frag}")
    if len(hits) > MAX_HITS_SHOWN:
        print(f"  ...另有 {len(hits) - MAX_HITS_SHOWN} 处未列出")

    print("::warning::仓库含本机绝对路径，公开仓库会泄露机器结构")
    return 1 if strict else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
