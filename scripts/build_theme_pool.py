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
import atexit
import gzip
import json
import logging
import os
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

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BASE = "https://lianban.net"
LISTING = BASE + "/ticai/"
OUT_DEFAULT = Path("data/theme_pool/pool.json")
# 手工补码表：题材页完整名单里没给 /gu/ 链接、且池子其他题材也没收录过的成员，
# 代码只能靠人工核定（北京银行就是这种：在小米概念里有名字、没代码，而全池 382 个题材都没收它）。
# 放在这里而不直接写进 pool.json，是因为重建会覆盖 pool.json，但不会覆盖补码表。
CODE_SUPPLEMENT = Path("data/theme_pool/_code_supplement.tsv")
UA = "Mozilla/5.0 (compatible; HorizonDigest/1.0; +https://github.com/kennyneverland/Horizon)"

# 串行抓取。lianban 按出口 IP 限流，并发只会更快撞 429。
# 2026-12-04 按两晚 Actions 日志改口径：429 是「滚动窗口限流」，不是日配额。
# 证据是 01:31 那趟——同一 IP 上第 6 个题材撞 429，等 12 秒后第 8 个抓成功，
# 第 12、13 个才又撞。日配额用完不会有这种中间成功。
# 旧版按「日配额」把连续 2 次 429 当今天没额度、整轮退出，两晚各只抓了 8 个和 10 个。
SPACING = 2.5
# 429 退避阶梯：逐档加长后重抓同一页。四档用完仍 429 才认这一轮到头。
# 12 秒太短（旧 COOLDOWN），撞完就退会让整晚只推进十几个题材。
BACKOFF = (20.0, 45.0, 90.0, 180.0)
# 单页只打一次：重试等于再吃一次窗口配额，失败的题材 fetched_at 不更新，
# 明晚自动排最前，交给明天更划算。
ATTEMPTS = 1
RETRY_WAIT = 6.0
TIMEOUT = 30.0
# 每抓多少个题材落一次盘，进程被杀也能续。
FLUSH_EVERY = 10
# 单轮排多少个题材：仍然按 38 个排队，实际抓多少由 429 退避决定。
# 不再假设「每 IP 每天 40 页」的硬配额——两晚日志里两个新 IP 都只到 8～10 页。
BATCH_DEFAULT = 38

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


_DIVIDEND_PREFIX_RE = re.compile(r"^(XD|XR|DR)")


def _display_name(name: str) -> str:
    """展示名：去空白、去除权标记（XD/XR/DR），但保留 ST/N/C。

    页面把同一只票写成「远 望 谷」「XD马矿股」，落库前先归正；但 ST/N/C 是票的身份，不能当行情标记抹掉。
    """
    return _DIVIDEND_PREFIX_RE.sub("", _WS_RE.sub("", str(name or ""))).strip()


def _member(raw: str, code: str, rank: Optional[int]) -> Dict[str, Any]:
    """成员行：name 是归正后的展示名，raw_name 只在页面写法与它不同时才留，
    norm 是比对键（另去 ST/N/C 前缀）。落库时归正，下游按名字对齐不必各做一遍。
    """
    name = _display_name(raw)
    row: Dict[str, Any] = {"name": name, "code": code, "rank": rank}
    if str(raw or "").strip() != name:
        row["raw_name"] = str(raw or "").strip()
    row["norm"] = _key(raw)
    return row


_BUDGET_MODULE = None


def _budget_module():
    """按文件路径加载 request_budget，不 import src 包。

    2026-12-22：theme-pool 工作流不装项目依赖，`from src.processing...` 会先执行
    src/processing/__init__.py（import profiles → pydantic），报 No module named
    'pydantic'，三趟定时任务都在列表页第一步退出（#61/#62/#63）。计数器只用标准库，
    按路径加载即可。
    """
    global _BUDGET_MODULE
    if _BUDGET_MODULE is None:
        import importlib.util

        path = REPO_ROOT / "src" / "processing" / "request_budget.py"
        spec = importlib.util.spec_from_file_location("_request_budget", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"request_budget 无法加载：{path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _BUDGET_MODULE = module
    return _BUDGET_MODULE


def _budget_consume(source: str, limit: int, *, note: str = "") -> None:
    _budget_module().consume(source, limit, note=note)


def fetch(url: str) -> str:
    if url.startswith(BASE):
        _budget_consume("lianban", 40, note="lianban 题材页/列表")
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


def resolve_codes(names: List[str]) -> Dict[str, Dict[str, Any]]:
    """按名字反查代码：页面那行没有个股链接时，用同花顺标的检索（A6）。

    2026-12-27 A6：东财 suggest 已移除，改走 Financial API
    GET /api/meta/tickers/search?q=<名称>&asset_type=a-share，按名称精确匹配；
    同名/多结果只取交易所为 SH/SZ/BJ 且名称全等的唯一一条，否则不猜（宁可不对）。
    """
    out: Dict[str, Dict[str, Any]] = {}
    try:
        from src.processing import ths_finance
    except Exception as exc:  # noqa: BLE001 - 兜底失败就留空
        print(f"resolve: import ths_finance failed: {exc}", file=sys.stderr)
        return out
    for name in names or []:
        try:
            rows = ths_finance.fetch_ticker_search(name, asset_type="a-share", limit=10)
        except Exception as exc:  # noqa: BLE001 - 兜底失败就留空
            print(f"resolve({name}) failed: {exc}", file=sys.stderr)
            continue
        cands = [
            r for r in rows
            if str(r.get("name") or "").strip() == name
            and str(r.get("asset_type") or "") == "a-share"
            and str(r.get("exchange") or "") in ("SH", "SZ", "BJ")
            and len(str(r.get("ticker") or "")) == 6
        ]
        uniq = {str(r.get("ticker")): r for r in cands}
        if len(uniq) == 1:
            row = next(iter(uniq.values()))
            out[name] = {"name": name, "code": str(row.get("ticker"))}
        elif len(uniq) > 1:
            print(f"resolve({name}) ambiguous: {sorted(uniq)}", file=sys.stderr)
        time.sleep(0.2)
    return out


def parse_theme(
    html: str, known: Optional[Dict[str, str]] = None
) -> Tuple[List[str], List[Tuple[str, str]], Optional[int], str, List[str]]:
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
    # 三层兜底：完整名单区块里少数成员没有 /gu/ 链接（先进封装的华测检测、展芯股份
    # 就是这样漏掉的，还连带强度序那一只掉了名次）。先用 JSON-LD 的代码补，
    # 再用区块纯文本补名字，最后仍查不到代码的记进 unresolved，不当成员。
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
        unresolved: List[str] = []
        rescued = 0
        for name in _seg_text_names(html):
            key = _key(name)
            if key in code_by_key:
                continue
            # 第三层兜底：池子里别的题材已经收录过这只票，直接借它的代码。
            # 两晚日志里「中化国际」「神马股份」「贝特瑞」这类老票每页都在报查不到
            # 代码，其实是这些行没给 /gu/ 链接，不是票不存在。
            code = (known or {}).get(key) or ""
            if code and code not in have_codes:
                listed.append((code, name))
                have_codes.add(code)
                have_keys.add(key)
                code_by_key[key] = code
                rescued += 1
                continue
            print(
                f"::warning::pool: 名单里有「{name}」但查不到代码，先跳过",
                file=sys.stderr,
            )
            unresolved.append(name)
            code_by_key[key] = ""
        if added or rescued:
            tag = "+ld" if added else ""
            tag += "+known" if rescued else ""
            src = f"{src}{tag}" if src else tag.lstrip("+")
    else:
        unresolved = []
    return ranked, listed, total, src, unresolved


def load_code_supplement(path: Optional[Path] = None) -> Dict[str, str]:
    """手工补码表（TSV：name\tcode）。读不到就返回空，不影响抓取。"""
    target = path or CODE_SUPPLEMENT
    out: Dict[str, str] = {}
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, code = _clean(parts[0]), _clean(parts[1])
        if not name or name.lower() == "name" or not code.isdigit():
            continue
        out[_key(name)] = code
    return out


def code_index(themes: Dict[str, Any]) -> Dict[str, str]:
    """池子里已知的 名字→代码，用来补完整名单里没有 /gu/ 链接的成员。

    手工补码表排在前面：人核过的码不被池子里的旧录反盖。
    """
    idx: Dict[str, str] = load_code_supplement()
    for entry in themes.values():
        for member in (entry or {}).get("members") or []:
            code = member.get("code")
            key = _key(member.get("name") or "")
            if code and key:
                idx.setdefault(key, code)
    return idx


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
        members.append(_member(name_of.get(code) or name, code, rank))
    for code, name in listed:
        if code in used:
            continue
        used.add(code)
        members.append(_member(name, code, None))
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


# 429 一律走 BACKOFF 退避后重抓同一页，退避用尽才停本轮（见 crawl）。
# 请求间隔加 0–0.8 秒抖动，固定 1 秒的节奏更容易被识别成爬虫。
JITTER = 0.8
# 少于这个题材数说明限流吃掉太多，不提交残缺池子：补涨候选会大面积缺题材，
# 比不更新更糟——上一版至少是完整的，晚报能继续用。
MIN_THEMES = 600
# 连续这么多轮都补不齐就不再排队首：页面本身截断（275/293），再抓也没用。
STUBBORN = 3
# 列表页偶发抓不全，下架要连续几轮都不出现才认定；标 retired 只做观测，不删成员。
RETIRED_AFTER = 3


def is_incomplete(entry: Optional[Dict[str, Any]]) -> bool:
    """成员数没到页面声明总数的题材：截断名单，或当次只拿到 stub 页。

    声明数比名单多出的那几只常常是查不到代码的票，它们在 unresolved 里。不把它们算进去，
    这类题材就永远算残缺，每晚被优先重抓，白耗每天那几十条配额。
    按数字现算，不信旧存的 complete 字段，口径一改就自动生效。
    """
    if not entry:
        return False
    total = entry.get("total") or 0
    if not total:
        return False
    known = len(entry.get("members") or []) + len(entry.get("unresolved") or [])
    return total > known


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


def _reorder_by_rank(
    old_members: Sequence[Dict[str, Any]],
    ranked: Sequence[str],
    fresh: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """按新的强度序重排已有成员，其余保持原顺序。

    名单变短时（页面偶尔少给几只）不能整份丢弃：强度序只有重抓时才刷新，
    丢弃就等于前 12 的次序一直停在旧值。新进榜、旧名单里没有的票从这次
    抓到的成员里补，补不到就只重排已有那些。
    """
    if not ranked:
        return list(old_members)
    order = {_key(n): i for i, n in enumerate(ranked)}
    fresh_by_key = {_key(m.get("name") or ""): m for m in (fresh or [])}
    head: Dict[int, Dict[str, Any]] = {}
    rest: List[Dict[str, Any]] = []
    for m in old_members:
        k = _key(m.get("name") or "")
        if k in order:
            head[order[k]] = m
        else:
            rest.append(m)
    for i, n in enumerate(ranked):
        if i in head:
            continue
        hit = fresh_by_key.get(_key(n))
        if hit:
            head[i] = hit
    return [head[i] for i in sorted(head)] + rest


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
    total = len(rows)
    known = code_index(themes)
    for i, row in enumerate(rows, start=1):
        name, slug = row["name"], row["slug"]

        html = ""
        strikes = 0
        while True:
            try:
                html = fetch(BASE + slug)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    if strikes >= len(BACKOFF):
                        print(
                            f"::warning::pool: {name} 撞满 {strikes} 档退避仍是 429，"
                            f"停止本轮（本轮已抓 {done} 个），交给下一轮",
                            file=sys.stderr,
                        )
                        return done, failed_rows, True
                    wait = BACKOFF[strikes]
                    strikes += 1
                    print(
                        f"[{i}/{total}] {name}: 429，退避 {wait:.0f}s 后重抓（第 {strikes} 档）",
                        file=sys.stderr,
                    )
                    time.sleep(wait)
                    continue
                print(f"[{i}/{total}] {name}: HTTP {exc.code}", file=sys.stderr)
                break
            except Exception as exc:  # noqa: BLE001 - 单页失败不挡整趟
                # 2026-12-22：预算用满是「正常收工」而不是单页失败，已抓部分保留。
                if type(exc).__name__ == "BudgetExceeded":
                    print(
                        f"::warning::pool: {exc}；本轮收工（已抓 {done} 个），已抓部分已保存",
                        file=sys.stderr,
                    )
                    return done, failed_rows, False
                print(f"[{i}/{total}] {name}: {exc}", file=sys.stderr)
                break

        if not html:
            failed_rows.append(row)
            time.sleep(spacing)
            continue

        ranked, listed, found, src, unresolved = parse_theme(html, known)
        members = merge(ranked, listed)
        if not members:
            # 限流时 lianban 会返回没有名单的 stub 页，不当成空题材。
            print(f"[{i}/{total}] {name}: no members", file=sys.stderr)
            failed_rows.append(row)
            time.sleep(spacing)
            continue

        # 同一题材换 IP 重抓时页面偶尔少给几只（PCB 179→175、光通信 122→121），
        # 不能拿更短的名单覆盖更长的旧名单，否则每轮都在往回退。
        # 但强度序只有重抓时才刷新，整份丢弃会让前 12 的次序一直停在旧值
        # （2026-12-06 改）：保留旧成员，只按新的强度序重排前 N 位。
        old_entry = themes.get(name) or {}
        old_members = old_entry.get("members") or []
        if len(old_members) > len(members):
            if not ranked:
                print(
                    f"[{i}/{total}] {name}: 新名单 {len(members)} 只短于已有 {len(old_members)} 只，"
                    "没拿到强度序，保留旧名单",
                    file=sys.stderr,
                )
                time.sleep(spacing)
                continue
            themes[name] = dict(old_entry)
            themes[name]["members"] = _reorder_by_rank(old_members, ranked, members)
            themes[name]["ranked"] = len(ranked)
            themes[name]["fetched_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
            print(
                f"[{i}/{total}] {name}: 新名单 {len(members)} 只短于已有 {len(old_members)} 只，"
                f"保留旧成员，前 {len(ranked)} 名按新强度序重排",
                file=sys.stderr,
            )
            done += 1
            time.sleep(spacing + random.uniform(0, JITTER))
            continue

        hit_ranks = {m["rank"] for m in members if m.get("rank")}
        ranked_miss = [n for i, n in enumerate(ranked, start=1) if i not in hit_ranks]
        # 名字取到了、页面那行却没有个股链接（敷尔佳、康比特这类），按名字反查一次。
        # 查不到仍留在 unresolved，不当成员。
        if unresolved:
            got = resolve_codes(unresolved)
            if got:
                known_codes = {m.get("code") for m in members}
                for hit in got.values():
                    if hit["code"] in known_codes:
                        continue
                    members.append({"name": hit["name"], "code": hit["code"], "rank": None})
                unresolved = [n for n in unresolved if n not in got]
                print(f"[{i}/{total}] {name}: 反查补回 {len(got)} 只，剩 {len(unresolved)} 条", file=sys.stderr)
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
        # 声明数比名单多出的那几只，往往是查不到代码的票（新材料 293/291、基金增仓 212/211）。
        # 把 unresolved 计入已知，否则这类题材永远 incomplete，每晚重抓一遍还是那几只。
        complete = len(members) + len(unresolved) >= declared
        # 截断名单再抓也补不齐（页面自己只给 275/293），连续几轮没长进就退出队首，
        # 否则那 57 个顽固 incomplete 会一直吃掉每晚仅有的十几个抓取名额，
        # 700 多个没抓过的题材永远轮不到。
        streak = 0 if complete else int((themes.get(name) or {}).get("miss_streak") or 0) + 1
        themes[name] = {
            "slug": slug,
            "heat": row["heat"],
            "total": declared,
            "ranked": len(ranked),
            "ranked_miss": ranked_miss,
            # 名单来源与是否拿全：pool.json 里直接可查，不用再拿 total 和 len 现算。
            "src": src,
            "complete": complete,
            "miss_streak": streak,
            "unresolved": unresolved,
            "members": members,
            # 每晚按这个时间排队：抓失败的不会更新，明晚自动还排最前。
            "fetched_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        }
        if len(members) + len(unresolved) < declared:
            print(
                f"[{i}/{total}] {name}: 只拿到 {len(members)}/{declared} 只（src={src}），明晚重抓",
                file=sys.stderr,
            )
        if unresolved:
            print(
                f"[{i}/{total}] {name}: {len(unresolved)} 个名字查不到代码"
                f"（{'、'.join(unresolved[:5])}），未计入成员",
                file=sys.stderr,
            )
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


def _step_summary(built: int, themes: Dict[str, Any], before: int, still: int,
                  tripped: bool, failed: int, backlog: int) -> None:
    """把本轮效果写进 Actions 运行页，不用登录也能看到。"""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    stubborn = sum(
        1 for e in themes.values()
        if is_incomplete(e) and int(e.get("miss_streak") or 0) >= STUBBORN
    )
    unresolved = sum(len(e.get("unresolved") or []) for e in themes.values())
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("### 题材池轮转\n\n")
            fh.write(f"- 本轮抓到 **{built}** 个题材，失败 {failed} 个")
            fh.write("，429 退避用尽提前收工\n" if tripped else "\n")
            fh.write(f"- 池内 **{len(themes)}** 个题材，incomplete **{still}** 个"
                     f"（本轮前 {before}，补全 {before - still} 个）\n")
            fh.write(f"- 顽固 incomplete（miss_streak≥{STUBBORN}）{stubborn} 个，已不再排队首\n")
            fh.write(f"- 查不到代码的名字累计 {unresolved} 个\n")
            fh.write(f"- 剩余未抓 {backlog} 个\n")
    except Exception as exc:  # noqa: BLE001 - 写不了摘要不该影响抓取
        print(f"pool: step summary skipped ({exc})", file=sys.stderr)


def main() -> int:
    # 2026-12-22：让 request_budget 的「请求预算：lianban 当日 n/40」INFO 行进 Actions 日志。
    logging.basicConfig(level=logging.INFO, format="%(message)s")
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
        help="本次只抓最久没更新的 N 个题材，0=不限（默认每晚排 38 个，实际受 429 退避限制）",
    )
    ap.add_argument(
        "--priority-file",
        default="",
        help="优先级名单（build_priority_themes.py 生成）；名单内题材排在名单外之前",
    )
    ap.add_argument("--dry-run", action="store_true", help="只打印本轮排序，不抓取")
    args = ap.parse_args()

    out = Path(args.out)
    # 同一台机器只许一个抓取进程：两个并行就是请求量翻倍，限流会提前触发，
    # 而且退避也在互相抢窗口（2026-12-04 沙箱里就这么被封了一次，12 小时）。
    lock = out.with_name(out.name + ".lock")
    out.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists() and time.time() - lock.stat().st_mtime < 2 * 3600:
        print(f"pool: 发现 {lock.name}，已有抓取在跑，本次退出", file=sys.stderr)
        return 3
    lock.write_text(str(os.getpid()), encoding="utf-8")
    atexit.register(lambda: lock.unlink(missing_ok=True))
    doc = {"built_at": "", "source": LISTING, "themes": {}} if args.refresh else load_existing(out)
    themes: Dict[str, Any] = doc.setdefault("themes", {})

    print(f"listing: {LISTING}", file=sys.stderr)
    try:
        rows = parse_listing(fetch(LISTING))
    except Exception as exc:  # noqa: BLE001 - 列表页拿不到就不该覆盖旧池子
        # 2026-12-24（第 68/69 号）：列表页就撞上预算用尽，与 crawl() 一致按「正常收工」处理，
        # 保留旧池、退出码 0，不再标红成失败。
        if type(exc).__name__ == "BudgetExceeded":
            print(
                f"::warning::pool: {exc}；列表页未取，保留现有 {len(themes)} 个题材，本轮收工",
                file=sys.stderr,
            )
            return 0
        print(f"pool: listing unavailable ({exc}); keeping {len(themes)} themes", file=sys.stderr)
        return 1
    # 新题材与下架题材都在过滤前算，--only 不会误判。
    listed = {r["name"] for r in rows}
    new_themes = [r["name"] for r in rows if r["name"] not in themes]
    # 列表页比池子短过一成（抓取截断）时本轮不累计下架计数，避免整池误标。
    short = len(rows) * 10 - len(themes) * 9
    for name, entry in themes.items():
        if name in listed:
            entry.pop("retired_miss", None)
            entry.pop("retired", None)
            continue
        if short != 0 and max(short, 0) == 0:
            continue
        miss = int(entry.get("retired_miss") or 0) + 1
        entry["retired_miss"] = miss
        if max(miss, RETIRED_AFTER) == miss:
            entry["retired"] = True
    retired = [n for n, e in themes.items() if e.get("retired")]
    print(f"listing: new={len(new_themes)} retired={len(retired)}", file=sys.stderr)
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

    # 排序决定「今晚抓谁」，四级优先：
    # 1. 成员数不足且还没反复失手的——这类题材的补涨候选是错的，比没抓到更糟；
    # 2. 已完整的，按 fetched_at 轮转；
    # 3. 连续 STUBBORN 轮都补不齐的（页面自己截断，再抓也没用）排到最后，
    #    否则它们永远占着队首，700 多个没抓过的题材一晚也轮不到一个。
    # 抓失败的 fetched_at 不更新，明晚自动还排最前——这就是每晚跑能自愈的原因。
    # --refresh 时 themes 已被清空，排序 key 全为空串，稳定排序保持热度序。
    # 优先级名单：矩阵内的题材（晚报补涨只从这些里取候选）。
    # 读不到就当没有，抓取照跑——名单是优化，不是依赖。
    prio: set = set()
    if args.priority_file:
        pp = Path(args.priority_file)
        try:
            pdoc = json.loads(pp.read_text(encoding="utf-8"))
            prio = {_key(n) for n in (pdoc.get("themes") or []) if str(n).strip()}
            print(f"priority: {len(prio)} themes from {pp}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001 - 名单坏了不该挡抓取
            print(f"priority: 读不了 {pp}（{exc}），本轮按原轮转排序", file=sys.stderr)

    def _priority(name: str) -> tuple:
        entry = themes.get(name) or {}
        stamp = entry.get("fetched_at") or ""
        # 2026-12-06：grp 改为第一键、tier 退到第二。矩阵内题材的 Top 12
        # 强度序只有重抓时才刷新，刷新节奏比「个别题材成员暂时不全」更值钱。
        # 顽固 incomplete（页面自己截断）仍排最后：抓了也补不齐，占着名单内的
        # 配额反而拖慢真正能刷新的题材。
        grp = 0 if _key(name) in prio else 1
        if int(entry.get("miss_streak") or 0) >= STUBBORN:
            return (2, grp, stamp)
        if not is_incomplete(entry):
            return (grp, 1, stamp)
        return (grp, 0, stamp)

    todo = sorted(rows, key=lambda r: _priority(r["name"]))
    if args.dry_run:
        hits = [r["name"] for r in todo if _key(r["name"]) in prio]
        print(f"dry-run: 排队 {len(todo)} 个，名单内 {len(hits)} 个", file=sys.stderr)
        for i, r in enumerate(todo[:30], 1):
            mark = "*" if _key(r["name"]) in prio else " "
            print(f"  {i:>3}{mark} {r['name']}", file=sys.stderr)
        return 0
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
            "pool: 撞满 4 档退避仍是 429，本轮收工；已抓部分已提交，明晚自动续抓",
            file=sys.stderr,
        )
    failed = len(failed_rows)

    doc["built_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    doc["theme_count"] = len(themes)
    doc["active_count"] = sum(1 for e in themes.values() if not e.get("retired"))
    doc["retired_count"] = len(retired)
    doc["new_themes"] = sorted(new_themes)
    # 全池查不到代码的名字：落盘在这里，不用翻日志数。
    doc["unresolved_total"] = sum(len(e.get("unresolved") or []) for e in themes.values())
    doc["source"] = LISTING
    save(out, doc)
    still = sum(1 for n in themes if is_incomplete(themes[n]))
    gained = max(0, before - still)
    print(
        f"pool: {len(themes)} themes (new={len(new_themes)} retired={len(retired)}), incomplete={still}（本轮前 {before}，"
        f"补全 {gained} 个）, built={done} backlog={backlog} failed={failed} -> {out}",
        file=sys.stderr,
    )
    _step_summary(done, themes, before, still, tripped, failed, backlog)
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
