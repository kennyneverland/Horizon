#!/usr/bin/env python3
"""每晚按配额抓取 lianban 题材的完整成员名单，落盘一份题材池。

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
  python scripts/build_theme_pool.py --incomplete --batch 0  # 只补成员数不足的题材

落盘：data/theme_pool/pool.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import subprocess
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

# 串行抓取。lianban 按出口 IP 限流，并发只会更快撞 429。
# 2026-12-03 确认的规则：每个出口 IP 每天只能浏览 40 个题材页，这是「日配额」，
# 不是频率限制——撞到 429 说明当天配额已经用完，冷却多久都不会恢复。
# 所以节奏不是关键，把 40 个配额尽量用在没抓过的题材上才是关键。
SPACING = 2.0
# 429 后短暂停顿再确认一次，避免偶发的单次 429 把整晚误停。
COOLDOWN = 12.0
# 单页只打一次：日配额下重试等于白白吃掉另一个题材的额度，
# 失败的题材 fetched_at 不更新，明晚自动排最前，交给明天更划算。
ATTEMPTS = 1
RETRY_WAIT = 6.0
TIMEOUT = 30.0
# 每抓多少个题材落一次盘，进程被杀也能续。
FLUSH_EVERY = 10
# 每个出口 IP 每天的题材页配额。列表页占 1 个请求，再留 1 个余量给确认重试。
DAILY_QUOTA = 40
# 单轮默认抓多少个：配额减列表页、减 1 个余量。
BATCH_DEFAULT = DAILY_QUOTA - 2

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


def _key(name: str) -> str:
    """比对用的键：去掉所有空白与 XD/ST 前缀。

    页面会把某些名字渲染成「远 望 谷」，而强度序那一段可能写「远望谷」，
    不去空白就会当成两只股，强度序里的那只拿不到名次、掉到代码序里去。
    """
    return _strip_prefix(_WS_RE.sub("", str(name or "")))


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


def _seg_listed(html: str) -> List[Tuple[str, str]]:
    """「概念股完整名单」区块里的 /gu/ 链接：全部成员、按代码序、没有 100 条上限。"""
    seg = ""
    for anchor in ("按代码排序", "概念股完整名单", "完整名单"):
        i1 = html.find(anchor)
        if i1 < 0:
            continue
        i2 = html.find("名单每交易日收盘后重算", i1)
        if i2 < 0:
            i2 = html.find("近30日大事记", i1)
        if i2 <= i1:
            i2 = min(len(html), i1 + 400000)
        seg = html[i1:i2]
        break
    if not seg:
        return []
    rows: List[Tuple[str, str]] = []
    seen_codes: set[str] = set()
    for code, name in _GU_RE.findall(seg):
        if code in seen_codes:
            continue
        seen_codes.add(code)
        rows.append((code, _clean(name)))
    return rows


def _seg_block(html: str) -> str:
    """「概念股完整名单」区块的原始 HTML 片段。"""
    for anchor in ("按代码排序", "概念股完整名单", "完整名单"):
        i1 = html.find(anchor)
        if i1 < 0:
            continue
        i2 = html.find("名单每交易日收盘后重算", i1)
        if i2 < 0:
            i2 = html.find("近30日大事记", i1)
        if i2 <= i1:
            i2 = min(len(html), i1 + 400000)
        return html[i1:i2]
    return ""


_SEG_NOISE = {"按代码排序", "概念股完整名单", "完整名单", "点名字看个股档案", "名单每交易日收盘后重算"}


def _seg_text_names(html: str) -> List[str]:
    """完整名单区块里夹在 /gu/ 链接之间、没有链接的成员名字。

    只在区块边界可靠时启用：切片长度正常才扫（退化成 40 万字符说明没找到结束锚点），
    否则说明切片退化了（会扫进图例、大事记和问答正文），直接返回空。
    名字限定 3~6 个汉字，把「红色」这类两字图例词挡在外面。
    """
    seg = _seg_block(html)
    if not seg or len(seg) > 200000:
        return []
    i = seg.find("/gu/")
    if i < 0:
        return []
    out: List[str] = []
    for raw in _TAG_RE.sub("\n", seg[i:]).split("\n"):
        name = _clean(raw)
        if not (3 <= len(name) <= 6):
            continue
        if re.search(r"[0-9A-Za-z\u00b7\u3001,\uff0c\u3002:\uff1a/%-]", name):
            continue
        if name in _SEG_NOISE or name in out:
            continue
        out.append(name)
    return out


def _jsonld_listed(html: str) -> List[Tuple[str, str]]:
    """JSON-LD ItemList 兜底：只有前 100 条，大题材会被截断。"""
    for block in re.findall(r'application/ld\+json">(.*?)</script>', html, re.S):
        try:
            doc = json.loads(block)
        except Exception:  # noqa: BLE001 - 坏块跳过，别的块还能用
            continue
        if not isinstance(doc, dict) or doc.get("@type") != "ItemList":
            continue
        rows: List[Tuple[str, str]] = []
        for item in doc.get("itemListElement") or []:
            entry = str((item or {}).get("name") or "").strip()
            m = _LISTED_RE.match(entry)
            if m:
                rows.append((m.group(2), m.group(1).strip()))
        if rows:
            return rows
    return []


def parse_theme(html: str) -> Tuple[List[str], List[Tuple[str, str]], Optional[int], str]:
    """题材页 → (强度序名字, [(code, name)] 完整名单, 页面声明的总数, 名单来源)。

    两个来源取更长的一份：完整名单区块（代码序、全量）优先，JSON-LD（前 100 条）
    只在区块缺失或更短时兜底。旧版只要两边条数不等就整体退回 JSON-LD，大题材
    因此永久卡在 100 只——池子里 61 个题材就是这么来的。
    """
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

    seg = _seg_listed(html)
    ld = _jsonld_listed(html)
    if len(seg) >= len(ld):
        listed, src = seg, "seg"
    else:
        listed, src = ld, "jsonld"
    if not listed:
        src = ""
    if total is None and listed:
        total = len(listed)
    # 两层兜底：完整名单区块里少数成员没有 /gu/ 链接（先进封装的华测检测、展芯股份
    # 就是这样漏掉的，还连带强度序那一只掉了名次）。先用 JSON-LD 的代码补，
    # 再用区块纯文本补名字，最后仍查不到代码的只告警不硬塞。
    if total and len(listed) < total:
        have_codes = {c for c, _ in listed}
        have_keys = {_key(n) for _, n in listed}
        added = 0
        for code, name in ld:
            if code not in have_codes and _key(name) not in have_keys:
                listed.append((code, name))
                have_codes.add(code)
                have_keys.add(_key(name))
                added += 1
        code_by_key = {_key(n): c for c, n in ld}
        code_by_key.update({_key(n): c for c, n in listed})
        for name in _seg_text_names(html):
            if _key(name) in code_by_key:
                continue
            print(
                f"::warning::pool: 名单里有「{name}」但查不到代码，先跳过",
                file=sys.stderr,
            )
            code_by_key[_key(name)] = ""
        if added:
            src = f"{src}+ld" if src else "ld"
    return ranked, listed, total, src


def merge(ranked: Sequence[str], listed: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """强度序前 12 个在前，其余按完整名单（代码序）追加。"""
    code_of: Dict[str, str] = {}
    name_of: Dict[str, str] = {}
    for code, name in listed:
        name_of.setdefault(code, name)
        for key in (name, _strip_prefix(name), _key(name)):
            if key:
                code_of.setdefault(key, code)

    members: List[Dict[str, Any]] = []
    used: set[str] = set()
    for rank, name in enumerate(ranked, start=1):
        code = code_of.get(name) or code_of.get(_strip_prefix(name)) or code_of.get(_key(name))
        if not code or code in used:
            continue
        used.add(code)
        # 显示名用完整名单里的写法（页面上「远 望 谷」保持带空格），不用强度序那段的简写。
        members.append({"name": name_of.get(code) or name, "code": code, "rank": rank})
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


# 连续这么多次 429 就停本轮。日配额制下 429 就是「今天没额度了」的信号，
# 再撞只会白耗请求，连续 2 次确认即停。
# 原先的冷却续抓（COOL_WAIT/COOL_ROUNDS）已删除：日配额不会因为等待而恢复，
# 睡 15 分钟再抓只会拿到同一个 429，白占 job 时间。
BREAKER = 2
# 请求间隔加 0–0.8 秒抖动，固定 1 秒的节奏更容易被识别成爬虫。
JITTER = 0.8
# 少于这个题材数说明限流吃掉太多，不提交残缺池子：补涨候选会大面积缺题材，
# 比不更新更糟——上一版至少是完整的，晚报能继续用。
MIN_THEMES = 600


def is_incomplete(entry: Optional[Dict[str, Any]]) -> bool:
    """成员数没到页面声明总数的题材：截断名单，或当次只拿到 stub 页。

    旧池子没有 complete 字段，按 total > len(members) 现算，不用等重抓一轮才生效。
    """
    if not entry:
        return False
    if isinstance(entry.get("complete"), bool):
        return not entry["complete"]
    return (entry.get("total") or 0) > len(entry.get("members") or [])


def _git_commit(out: Path, msg: str) -> None:
    """每抓一批提交一次：Actions 被取消或超时，已抓到的部分也留在仓库里。

    本地跑没有 git 仓库或没配用户时，只记一行日志，不挡抓取。
    """
    try:
        subprocess.run(["git", "add", str(out)], check=False, capture_output=True)
        staged = subprocess.run(["git", "diff", "--cached", "--quiet"], check=False)
        if staged.returncode == 0:
            return
        subprocess.run(["git", "commit", "-q", "-m", msg], check=False, capture_output=True)
        # checkout@v4 拉下来是 detached HEAD，裸 `git push` 没有上游分支，
        # 必然 fatal: You are not currently on a branch —— 而且原先吞掉了返回码，
        # 日志照样打「committed」，看起来成功其实一个字节都没推上去。
        # 显式 HEAD:main 才推得动；被拒（远端这期间前进）就回滚这次 commit，
        # 让下一批把更多题材一起提交，不能留一个永远推不出去的本地提交。
        pushed = subprocess.run(
            ["git", "push", "-q", "origin", "HEAD:main"],
            check=False,
            capture_output=True,
            text=True,
        )
        if pushed.returncode == 0:
            print(f"pool: committed — {msg}", file=sys.stderr)
        else:
            subprocess.run(
                ["git", "reset", "-q", "--soft", "HEAD~1"], check=False, capture_output=True
            )
            detail = (pushed.stderr or "").strip().replace("\n", " ")[:200]
            print(f"pool: push rejected ({detail}) — 已回滚，下一批一起提交", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - 提交失败不该中断抓取
        print(f"pool: commit skipped ({exc})", file=sys.stderr)


def crawl(
    rows: List[Dict[str, Any]],
    themes: Dict[str, Any],
    spacing: float,
    flush: Any = None,
    commit_every: int = 0,
    out: Optional[Path] = None,
) -> Tuple[int, List[Dict[str, Any]], bool]:
    """抓一轮，返回 (成功数, 失败行, 是否因连续 429 提前停)。"""
    done = 0
    failed_rows: List[Dict[str, Any]] = []
    cooldown_until = 0.0
    consecutive_429 = 0
    total = len(rows)
    for i, row in enumerate(rows, start=1):
        name, slug = row["name"], row["slug"]
        if cooldown_until > time.monotonic():
            time.sleep(cooldown_until - time.monotonic())

        html = ""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                html = fetch(BASE + slug)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    # 429 不重试：冷却期内再打只会加深限流，交给补抓轮。
                    consecutive_429 += 1
                    cooldown_until = time.monotonic() + COOLDOWN
                    print(
                        f"[{i}/{total}] {name}: 429（当天配额可能已用完），确认 {COOLDOWN}s",
                        file=sys.stderr,
                    )
                    if consecutive_429 >= BREAKER:
                        print(
                            f"::warning::pool: 连续 {consecutive_429} 次 429，停止本轮"
                            f"（本轮已抓 {done} 个），交给下一轮",
                            file=sys.stderr,
                        )
                        return done, failed_rows, True
                    break
                print(f"[{i}/{total}] {name}: HTTP {exc.code}", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001 - 单页失败不挡整趟
                print(f"[{i}/{total}] {name}: {exc}", file=sys.stderr)
            if attempt < ATTEMPTS:
                time.sleep(RETRY_WAIT)

        if not html:
            failed_rows.append(row)
            time.sleep(spacing)
            continue

        ranked, listed, found, src = parse_theme(html)
        members = merge(ranked, listed)
        if not members:
            # 限流时 lianban 会返回没有名单的 stub 页，不当成空题材。
            print(f"[{i}/{total}] {name}: no members", file=sys.stderr)
            failed_rows.append(row)
            time.sleep(spacing)
            continue

        # 同一题材换 IP 重抓时页面偶尔少给几只（PCB 179→175、光通信 122→121），
        # 不能拿更短的名单覆盖更长的旧名单，否则每轮都在往回退。
        old_members = (themes.get(name) or {}).get("members") or []
        if len(old_members) > len(members):
            print(
                f"[{i}/{total}] {name}: 新名单 {len(members)} 只短于已有 {len(old_members)} 只，保留旧名单",
                file=sys.stderr,
            )
            time.sleep(spacing)
            continue

        hit_ranks = {m["rank"] for m in members if m.get("rank")}
        ranked_miss = [n for i, n in enumerate(ranked, start=1) if i not in hit_ranks]
        declared = found or len(members)
        # 强度序那一段是最容易静默丢掉的信息：抽不到就整份名单退化成代码序，
        # 抽到了但名字对不上就会掉到后面。两种都得当晚就能在日志里看到。
        hit_rank = sum(1 for m in members if m.get("rank"))
        if not ranked:
            print(
                f"[{i}/{total}] {name}: 没定位到强度序那一段，总名单按代码序",
                file=sys.stderr,
            )
        elif hit_rank < len(ranked):
            print(
                f"[{i}/{total}] {name}: 强度序 {len(ranked)} 只只对上 {hit_rank} 只，"
                "未对上的掉到代码序",
                file=sys.stderr,
            )
        themes[name] = {
            "slug": slug,
            "heat": row["heat"],
            "total": declared,
            "ranked": len(ranked),
            "ranked_miss": ranked_miss,
            # 名单来源与是否拿全：pool.json 里直接可查，不用再拿 total 和 len 现算。
            "src": src,
            "complete": len(members) >= declared,
            "members": members,
            # 每晚按这个时间排队：抓失败的不会更新，明晚自动还排最前。
            "fetched_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        }
        if len(members) < declared:
            print(
                f"[{i}/{total}] {name}: 只拿到 {len(members)}/{declared} 只（src={src}），明晚重抓",
                file=sys.stderr,
            )
        consecutive_429 = 0
        done += 1
        if (done + len(failed_rows)) % 20 == 0:
            print(
                f"[{i}/{total}] {name}: {len(members)} members "
                f"(done={done}, failed={len(failed_rows)})",
                file=sys.stderr,
            )
            if flush:
                flush()
        if commit_every and out and done % commit_every == 0:
            if flush:
                flush()
            _git_commit(out, f"chore(theme-pool): 中间提交 {done} 个题材")
        time.sleep(spacing + random.uniform(0, JITTER))
    return done, failed_rows, False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--limit", type=int, default=0, help="只抓前 N 个题材，0=全部")
    ap.add_argument("--spacing", type=float, default=SPACING)
    ap.add_argument("--refresh", action="store_true", help="忽略已有池子，全部重抓")
    ap.add_argument("--top", type=int, default=0, help="只抓热度前 N 个题材，0=全部")
    ap.add_argument("--commit-every", type=int, default=0, help="每抓 N 个提交一次，Actions 用")
    ap.add_argument("--only", default="", help="只抓这些题材名，逗号分隔")
    ap.add_argument(
        "--incomplete",
        action="store_true",
        help="只重抓成员数不足的题材（截断名单）；配额够时配合 --batch 0 一次补齐",
    )
    ap.add_argument(
        "--batch",
        type=int,
        default=BATCH_DEFAULT,
        help="本次只抓最久没更新的 N 个题材，0=不限（日配额 40，默认每晚 38 个）",
    )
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
    if args.top:
        rows = rows[: args.top]
    if args.incomplete:
        rows = [r for r in rows if is_incomplete(themes.get(r["name"]))]
        print(f"incomplete: {len(rows)} themes", file=sys.stderr)

    # 排序决定「今晚抓谁」，三级优先：
    # 1. 成员数不足的最前——这类题材的补涨候选是错的，比没抓到更糟，
    #    不能让它按 fetched_at 慢慢轮回来（大题材每次重抓都可能再截断）；
    # 2. 没有 fetched_at 的（新题材、旧版池子）；
    # 3. 抓取时间最早的。
    # 抓失败的 fetched_at 不更新，明晚自动还排最前——这就是每晚跑能自愈的原因。
    # --refresh 时 themes 已被清空，排序 key 全为空串，稳定排序保持热度序。
    todo = sorted(
        rows,
        key=lambda r: (
            0 if is_incomplete(themes.get(r["name"])) else 1,
            (themes.get(r["name"]) or {}).get("fetched_at") or "",
        ),
    )
    backlog = max(0, len(todo) - args.batch) if args.batch else 0
    if args.batch:
        todo = todo[: args.batch]

    def flush() -> None:
        doc["built_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        save(out, doc)

    before = sum(1 for n in themes if is_incomplete(themes[n]))
    done, failed_rows, tripped = crawl(todo, themes, args.spacing, flush, args.commit_every, out)
    flush()
    if tripped:
        print(
            "pool: 撞到 429，本出口 IP 当天配额已用完；已抓部分已提交，明晚自动续抓",
            file=sys.stderr,
        )
    failed = len(failed_rows)

    doc["built_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    doc["theme_count"] = len(themes)
    doc["source"] = LISTING
    save(out, doc)
    still = sum(1 for n in themes if is_incomplete(themes[n]))
    gained = max(0, before - still)
    print(
        f"pool: {len(themes)} themes, incomplete={still}（本轮前 {before}，"
        f"补全 {gained} 个）, built={done} backlog={backlog} failed={failed} -> {out}",
        file=sys.stderr,
    )
    if (
        args.refresh
        and not args.limit
        and not args.top
        and not only
        and not tripped
        and len(themes) < MIN_THEMES
    ):
        print(
            f"::error::pool: 只拿到 {len(themes)} 个题材（低于 {MIN_THEMES}），不提交残缺池子",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
