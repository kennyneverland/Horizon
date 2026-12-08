# -*- coding: utf-8 -*-
"""验收：晚报 note 里不再出现位置句。

判据只能盯「\u8ddd60\u65e5\u9ad8」与「\u8fd1\u4e09\u6708\u6da8」两个写法，
不能搜「\u8ddd\u9ad8\u70b9」「\u521b 60 \u65e5\u65b0\u9ad8」「\u9ad8\u4e8e\u524d\u9ad8」——那是
``lianban_extra.high_position()`` 的合法输出，本来就该印在页面上。

``high_position()`` 输出「\u8ddd\u9ad8\u70b9 \u2212X%」，不带「60\u65e5」二字；
note 里那句「\u8ddd60\u65e5\u9ad8\u4ec52.0%」才是模型自己算的。两者写法不同，
所以「\u8ddd60\u65e5\u9ad8」出现次数就是 note 违规次数。

用法::

    python scripts/check_note_position.py --date 2026-12-08
    python scripts/check_note_position.py --file path/to/post-market.html
"""
import argparse
import io
import os
import re
import subprocess
import sys

# note 不该出现的写法。位置句的合法写法由 high_position() 回填，见模块说明。
FORBIDDEN = {
    "\u8ddd60\u65e5\u9ad8": "note \u81ea\u5df1\u7b97\u4e86\u4e00\u4efd\u4f4d\u7f6e",
    "\u8fd1\u4e09\u6708\u6da8": "note \u590d\u8ff0\u4e86 gain60",
}

# 仅作对照打印，不参与判定。
ALLOWED = ["\u8ddd\u9ad8\u70b9", "\u521b 60 \u65e5\u65b0\u9ad8", "\u9ad8\u4e8e\u524d\u9ad8"]

WL_N = re.compile(r"<span class=['\"]wl-n['\"]>(.*?)</span>", re.S)
NM = re.compile(r"<span class=['\"]nm['\"]>(.*?)</span>", re.S)
TAG = re.compile(r"<[^>]+>")


def _plain(html: str) -> str:
    return TAG.sub("", html).strip()


def load(date: str, path: str) -> str:
    if path:
        return io.open(path, encoding="utf-8", errors="replace").read()
    local = os.path.join("post-market", "%s.html" % date)
    if os.path.exists(local):
        return io.open(local, encoding="utf-8", errors="replace").read()
    # 晚报落在 gh-pages 分支，工作区里没有。
    ref = "origin/gh-pages:post-market/%s.html" % date
    got = subprocess.run(
        ["git", "show", ref], capture_output=True
    )
    if got.returncode != 0 or not got.stdout:
        raise SystemExit(
            "\u8bfb\u4e0d\u5230 %s\uff1a\u5de5\u4f5c\u533a\u6ca1\u6709\uff0c`git show %s` \u4e5f\u5931\u8d25\u3002"
            "\u5148 `git fetch origin gh-pages`\u3002" % (local, ref)
        )
    return got.stdout.decode("utf-8", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="", help="YYYY-MM-DD")
    ap.add_argument("--file", default="", help="\u76f4\u63a5\u7ed9 HTML \u8def\u5f84")
    args = ap.parse_args()
    if not args.date and not args.file:
        ap.error("\u9700\u8981 --date \u6216 --file")

    html = load(args.date, args.file)
    spans = WL_N.findall(html)
    if not spans:
        print("\u6ca1\u627e\u5230 wl-n \u5143\u7d20\uff0c\u9875\u9762\u7ed3\u6784\u53ef\u80fd\u53d8\u4e86")
        return 2

    hits = {k: [] for k in FORBIDDEN}
    for raw in spans:
        text = _plain(raw)
        # \u7968\u540d\u5728\u540c\u4e00\u4e2a li \u91cc\uff0c\u4ece\u6587\u672c\u672c\u8eab\u62ff\u4e0d\u5230\uff0c\u53ea\u80fd\u56de\u5230\u539f HTML \u627e\u524d\u4e00\u4e2a nm\u3002
        for key in FORBIDDEN:
            if key in text:
                hits[key].append(text)

    total = 0
    for key, why in FORBIDDEN.items():
        n = len(hits[key])
        total += n
        print("%s\uff1a%d \u6b21\uff08%s\uff09" % (key, n, why))
        for text in hits[key]:
            print("    %s" % text[:120])

    print("\u2014\u2014 \u5bf9\u7167\uff08\u5408\u6cd5\uff0c\u4e0d\u8ba1\u5165\u5224\u5b9a\uff09\u2014\u2014")
    joined = " ".join(_plain(x) for x in spans)
    for key in ALLOWED:
        print("%s\uff1a%d \u6b21" % (key, joined.count(key)))

    print("\u2014\u2014")
    print("wl-n \u5171 %d \u6761\uff0c\u8fdd\u89c4 %d \u5904" % (len(spans), total))
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
