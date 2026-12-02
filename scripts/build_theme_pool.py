#!/usr/bin/env python3
"""每周日抓取 lianban 全部题材的完整成员名单，落盘一份题材池。

用途：主线补涨的候选来源。当日矩阵给出主线题材（如「元件」），补涨要从该题材
的完整成员里筛，而不是从晚报那份按当日涨停拼出来的 members 里筛。

名单顺序按页面两处信息合并：
  1. 正文「收录 N 只成员（按近3月相对强度降序）——A、B、…等」只给前 12 个名字，
     这 12 个按强度顺序放在最前；
  2. 页面「完整名单」是代码序，未出现在第 1 步的成员按该顺序追加。
强度榜前 15 需要登录，免费版只到第 12 个，所以第 13 名之后是代码序，不是强度序。

用法：
  python scripts/build_theme_pool.py                    # 全量抓，断点续抓
  python scripts/build_theme_pool.py --limit 5          # 只抓前 5 个题材，试跑
  python scripts/build_theme_pool.py --resume           # 续抓（默认行为）

落盘：data/theme_pool/pool.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

BASE = "https://lianban.net"
LISTING = BASE + "/ticai/"
OUT_DEFAULT = Path("data/theme_pool/pool.json")
UA = "Mozilla/5.0 (compatible; HorizonDigest/1.0; +https://github.com/kennyneverland/Horizon)"

# 串行抓取。lianban 按客户端地址限流，并发只会更快撞 429。
SPACING = 1.0
# 429 之后整段暂停，不是只跳过这一页。
COOLDOWN = 12.0
# 单页最多试 2 次：lianban 限流时会返回没有成员名单的 stub 页。
ATTEMPTS = 2
RETRY_WAIT = 6.0
TIMEOUT = 30.0
# 每抓多少个题材落一次盘，进程被杀也能续。
FLUSH_EVERY = 20

_THEME_LINK_RE = re.compile(r'href="(/ticai/[a-z0-9]+-[0-9a-f]{4}\.html)"[^>]*>(.*?)</a>', re.S)
_LINK_LABEL_RE = re.compile(r"^(.*?)热度第(\d+)\s*·\s*(\d+)只")
_RANKED_RE = re.compile(
    r"收录\s*(\d+)\s*只成员[（(]按近3月相对强度降序[）)]\s*[—\-–]+\s*([^。]+)"
)
_LISTED_RE = re.compile(r"^(.*?)\s*\((\d{6})\)\s*$")
_GU_RE = re.compile(r'href="/gu/(\d{6})\.html">([^<]+)</a>')
_NAME_PREFIX_RE = re.compile(r"^(XD|XR|DR|\*?ST|N|C)")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", text or "")).strip()


def _strip_prefix(name: str) -> str:
    return _NAME_PREFIX_RE.sub("", name).strip()


def fetch(url: str) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        raw = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "ignore")


def parse_listing(html: str) -> List[Dict[str, Any]]:
    """题材列表页 → [{name, slug, total, heat}]，按热度升序。"""
    rows: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for path, label in _THEME_LINK_RE.findall(html):
        text = _clean(label)
        hit = _LINK_LABEL_RE.match(text)
        if not hit:
            continue
        name = hit.group(1).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        rows.append(
            {
                "name": name,
                "slug": path,
                "heat": int(hit.group(2)),
                "total": int(hit.group(3)),
            }
        )
    rows.sort(key=lambda r: r["heat"])
    return rows


def parse_theme(html: str) -> Tuple[List[str], List[Tuple[str, str]], Optional[int]]:
    """题材页 → (强度序名字, [(code, name)] 完整名单, 页面声明的总数)。"""
    text = _WS_RE.sub(" ", _TAG_RE.sub(" ", html))
    ranked: List[str] = []
    total: Optional[int] = None
    hit = _RANKED_RE.search(text)
    if hit:
        total = int(hit.group(1))
        for raw in hit.group(2).split("、"):
            name = re.sub(r"等$", "", raw.strip()).strip()
            if name:
                ranked.append(name)

    # 完整名单：优先 JSON-LD ItemList（带代码、按代码序），
    # 页面没有 JSON-LD 时退回 /gu/ 链接（同样是代码序）。
    listed: List[Tuple[str, str]] = []
    for block in re.findall(r'application/ld\+json">(.*?)</script>', html, re.S):
        try:
            doc = json.loads(block)
        except Exception:  # noqa: BLE001 - 坏块跳过，别的块还能用
            continue
        if not isinstance(doc, dict) or doc.get("@type") != "ItemList":
            continue
        for item in doc.get("itemListElement") or []:
            entry = str((item or {}).get("name") or "").strip()
            m = _LISTED_RE.match(entry)
            if m:
                listed.append((m.group(2), m.group(1).strip()))
        if listed:
            break
    if not listed:
        seen_codes: set[str] = set()
        for code, name in _GU_RE.findall(html):
            if code in seen_codes:
                continue
            seen_codes.add(code)
            listed.append((code, _clean(name)))
    if total is None and listed:
        total = len(listed)
    return ranked, listed, total


def merge(ranked: Sequence[str], listed: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """强度序前 12 个在前，其余按完整名单（代码序）追加。"""
    code_of: Dict[str, str] = {}
    for code, name in listed:
        code_of.setdefault(name, code)
        code_of.setdefault(_strip_prefix(name), code)

    members: List[Dict[str, Any]] = []
    used: set[str] = set()
    for rank, name in enumerate(ranked, start=1):
        code = code_of.get(name) or code_of.get(_strip_prefix(name))
        if not code or code in used:
            continue
        used.add(code)
        members.append({"name": name, "code": code, "rank": rank})
    for code, name in listed:
        if code in used:
            continue
        used.add(code)
        members.append({"name": name, "code": code, "rank": None})
    return members


def load_existing(path: Path) -> Dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("themes"), dict):
            return doc
    except FileNotFoundError:
        pass
    except Exception as exc:  # noqa: BLE001 - 坏缓存重建即可
        print(f"pool: unreadable {path} ({exc}), rebuilding", file=sys.stderr)
    return {"built_at": "", "source": LISTING, "themes": {}}


def save(path: Path, doc: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--limit", type=int, default=0, help="只抓前 N 个题材，0=全部")
    ap.add_argument("--spacing", type=float, default=SPACING)
    ap.add_argument("--refresh", action="store_true", help="忽略已有池子，全部重抓")
    ap.add_argument("--only", default="", help="只抓这些题材名，逗号分隔")
    args = ap.parse_args()

    out = Path(args.out)
    doc = {"built_at": "", "source": LISTING, "themes": {}} if args.refresh else load_existing(out)
    themes: Dict[str, Any] = doc.setdefault("themes", {})

    print(f"listing: {LISTING}", file=sys.stderr)
    try:
        rows = parse_listing(fetch(LISTING))
    except Exception as exc:  # noqa: BLE001 - 列表页拿不到就不该覆盖旧池子
        print(f"pool: listing unavailable ({exc}); keeping {len(themes)} themes", file=sys.stderr)
        return 1
    print(f"listing: {len(rows)} themes", file=sys.stderr)

    only = {x.strip() for x in args.only.split(",") if x.strip()}
    if only:
        rows = [r for r in rows if r["name"] in only]
    if args.limit:
        rows = rows[: args.limit]

    done = skipped = failed = 0
    cooldown_until = 0.0
    for i, row in enumerate(rows, start=1):
        name, slug = row["name"], row["slug"]
        if not args.refresh and name in themes and themes[name].get("members"):
            skipped += 1
            continue
        if cooldown_until > time.monotonic():
            time.sleep(cooldown_until - time.monotonic())

        html = ""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                html = fetch(BASE + slug)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    cooldown_until = time.monotonic() + COOLDOWN
                    print(f"[{i}/{len(rows)}] {name}: 429, cooling {COOLDOWN}s", file=sys.stderr)
                else:
                    print(f"[{i}/{len(rows)}] {name}: HTTP {exc.code}", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001 - 单页失败不挡整趟
                print(f"[{i}/{len(rows)}] {name}: {exc}", file=sys.stderr)
            if attempt < ATTEMPTS:
                time.sleep(RETRY_WAIT)

        if not html:
            failed += 1
            time.sleep(args.spacing)
            continue

        ranked, listed, total = parse_theme(html)
        members = merge(ranked, listed)
        if not members:
            # 限流时 lianban 会返回没有名单的 stub 页，不当成空题材。
            failed += 1
            print(f"[{i}/{len(rows)}] {name}: no members, retry next run", file=sys.stderr)
            time.sleep(args.spacing)
            continue

        themes[name] = {
            "slug": slug,
            "heat": row["heat"],
            "total": total or len(members),
            "ranked": len(ranked),
            "members": members,
        }
        done += 1
        if done % 10 == 0:
            print(f"[{i}/{len(rows)}] {name}: {len(members)} members (done={done})", file=sys.stderr)
        if done % FLUSH_EVERY == 0:
            doc["built_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
            save(out, doc)
        time.sleep(args.spacing)

    doc["built_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    doc["theme_count"] = len(themes)
    doc["source"] = LISTING
    save(out, doc)
    print(
        f"pool: {len(themes)} themes, built={done} skipped={skipped} failed={failed} -> {out}",
        file=sys.stderr,
    )
    return 0 if done or skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
