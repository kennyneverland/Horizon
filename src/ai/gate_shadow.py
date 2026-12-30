"""主营闸门影子模式：只判档、只记录，不改变任何推荐结果。

实现只此一份：

- ``src/orchestrator.py`` 在早报选股收口（``enrich_batch`` 返回）后调 ``record()``；
- ``scripts/gate_shadow.py`` 是薄封装，保留命令行入口（全池判档基线用）。

四档口径见 ``docs/HANDOFF_GATE.md``：benefit 主营词命中／carrier 词不中但行业
在主导行业集合内／drop 行业有值但不在集合内／unknown 行业缺失。

为何放 ``src/ai/`` 而不放 ``scripts/``：``src``、``src/ai``、``src/processing``
都有 ``__init__.py``，是正规包；``scripts/`` 不是包，``from gate_shadow import
record`` 会随工作目录与导入方式失败。放进 ``src/ai`` 后，本地与 CI 都是同一条
``from src.ai.gate_shadow import ...``。
"""

from __future__ import annotations

import collections
import datetime
import json
import re
import sys
from pathlib import Path

# 本文件在 src/ai/ 下，上溯两级是仓库根。只按文件位置算，不看工作目录。
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "log/gate_shadow.jsonl"

# 规则版本号：同一个号对应同一套四档参数。参数一改就升一位，
# 否则 20 天后样本混在一起，分不清哪条记录是哪套规则下的。
RULE_VERSION = 1

__all__ = ["ROOT", "OUT", "RULE_VERSION", "load", "lv", "build", "tops", "classify", "dedupe", "record", "main", "top_of", "tiers_of", "annotate"]


def load(p):
    return json.loads((ROOT / p).read_text(encoding="utf-8"))


def lv(v):
    """东财三级行业取二级（``电子-半导体-集成电路制造`` → ``半导体``）。"""
    q = (v.get("em") or "").split("-")
    return q[1] if len(q) - 1 else (q[0] if q else "")


def build():
    pool = load("data/theme_pool/pool.json")["themes"]
    prof = load("log/member_profiles_audit.json")
    ind = {k: lv(v) for k, v in load("log/industry_em.json").items()}
    terms = {
        g["themes"][0]: g["terms"]
        for g in load("data/theme_keywords.json")["groups"]
    }
    return pool, prof, ind, terms


def tops(members, ind):
    """主导行业集合：按占比降序累加覆盖到 50%，最多 3 个行业。"""
    c = collections.Counter(ind.get(m) or "" for m in members)
    n = len(members)
    out = []
    acc = 0
    for k, v in c.most_common():
        if k:
            out.append(k)
            acc = acc + v
            if max(acc * 100, 50 * n) == acc * 100 or len(out) - 3 == 0:
                break
    return out


def classify(theme, code, prof, ind, terms, top):
    p = prof.get(code) or ""
    if any(t in p for t in (terms.get(theme) or [])):
        return "benefit"
    if not top:
        return "unknown"
    i = ind.get(code) or ""
    if not i:
        return "unknown"
    return "carrier" if i in top else "drop"


_MEMBER_CODE_RE = re.compile(r"[（(](\d{6})[)）]")


def top_of(theme, pool, ind, cache=None):
    """某题材的主导行业集合（口径同 record：题材池该题材全部成员代码）。"""
    if cache is not None and theme in cache:
        return cache[theme]
    ms = [str(m.get("code")) for m in ((pool.get(theme) or {}).get("members") or [])]
    out = tops(ms, ind)
    if cache is not None:
        cache[theme] = out
    return out


def tiers_of(theme_name, members, pool, prof, ind, terms, cache=None):
    """按四档给一组「名称（代码）」成员判档，返回 {成员原串: tier}；取不到六位代码的不进字典。

    与 record() 同一套 classify/tops 口径；只判定，不改名单、不参与排序。
    """
    out = {}
    if not theme_name:
        return out
    top = top_of(theme_name, pool, ind, cache)
    for member in members or []:
        m = _MEMBER_CODE_RE.search(str(member))
        if not m:
            continue
        out[str(member)] = classify(theme_name, m.group(1), prof, ind, terms, top)
    return out


def annotate(themes, ctx=None):
    """给早报题材 dict 写 ``carry_tier``（成员原串 → 四档），返回写入的题材数。

    2026-12-28 起正文「（主营无对应，属资金承载）」只认这里的 carrier 档；
    ``theme["carry"]``（member_profile.carry_mark 参考字段）不再驱动标签。
    只标注：不改 members、不改排序。
    """
    pool, prof, ind, terms = ctx if ctx is not None else build()
    cache = {}
    n = 0
    for theme in themes or []:
        name = str(theme.get("name") or "").strip()
        members = theme.get("members") or []
        theme["carry_tier"] = (
            tiers_of(name, members, pool, prof, ind, terms, cache) if name else {}
        )
        n += 1
    return n


def dedupe(path=None):
    """把 jsonl 按 (date, code, theme) 保序去重后就地重写，返回删掉的行数。

    早报与晚报跑在不同 runner 上，各自 append；两份提交在 main 上汇合后，
    同一组 (code, theme) 会出现两遍。2026-12-07 实测：799 行里 637 个唯一键，
    162 个键重复，且重复行的 tier 与 rule_version 完全一致——就是写了两遍，
    不是两次判定不同。

    只在 ``_seen()`` 里挡不住：它读的是本进程启动时的磁盘快照，而另一份在
    另一个 runner 的 checkout 里。所以每次写之前先对整份文件去重，让
    「行数 = 唯一键数」不依赖两个任务谁先跑、跑几次。

    损坏行（不是 JSON）原样保留，不静默丢弃：这类行要能被人看到才能修。
    """
    p = Path(path) if path else OUT
    if not p.exists():
        return 0
    # 保留**最后一条**，不是第一条：同一组 (date, code, theme) 出现两次时，
    # 后写的那条才是新的。规则版本升级后重跑，旧档在文件里、新档在文件尾，
    # 保留第一条会把新判定丢掉、把旧判定留下。
    last = {}
    order = []
    bad = []
    dropped = 0
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            r = json.loads(s)
        except ValueError:
            bad.append(s)
            continue
        k = (r.get("date"), r.get("code"), r.get("theme"))
        if k in last:
            dropped += 1
        else:
            order.append(k)
        last[k] = s
    if dropped:
        kept = [last[k] for k in order] + bad
        p.write_text("".join(x + chr(10) for x in kept), encoding="utf-8")
    return dropped


def _seen(date):
    """当日已落盘的 (code, theme) 键集。

    早报与晚报跑在不同 runner 上，但处理的是重叠名单（同一批候选票）。
    没有这道去重，同一组 (code, theme) 一天会被写两遍，清单里
    「M 等于当日新增行数」永远对不上。
    """
    if not OUT.exists():
        return set()
    out = set()
    for line in OUT.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("date") == date:
            out.add((str(r.get("code")), str(r.get("theme"))))
    return out

def record(codes, date, themes=None, ctx=None, pairs=None):
    """记录候选票的四档判定，返回写入行数。

    ``codes`` 只收纯代码（``300324``），不收「旋极信息（300324）」；
    ``themes`` 为空时按题材池反查该代码所属的全部题材；
    ``ctx`` 可传已加载的 ``build()`` 结果，避免同一轮重复读盘；
    ``pairs`` 是当日正文实际渲染的 ``(code, theme)`` 对：早报成员里可能有
    不在该题材池成员表内的票（题材池外补充票），只按 ``cmap`` 反查会漏记，
    2026-12-30 实测渲染判 carrier 59 对、日志只记到 57 对；显式 pairs 一并
    入档，与 ``annotate`` 同一套 ``classify``/``tops`` 口径。
    """
    # 先清掉另一个 runner 写进来的重复行，再算 seen。
    _dropped = dedupe()
    if _dropped:
        print("gate_shadow: 去重删除 %d 行" % _dropped, file=sys.stderr)
    pool, prof, ind, terms = ctx if ctx is not None else build()
    cmap = collections.defaultdict(list)
    for th, e in pool.items():
        for m in e.get("members") or []:
            cmap[str(m.get("code"))].append(th)
    tc = {}
    todo = []
    for c in [str(x) for x in codes]:
        for th in themes or cmap.get(c) or []:
            todo.append((c, th))
    for c, th in pairs or []:
        todo.append((str(c), str(th)))
    n = 0
    seen = _seen(date)
    f = OUT.open("a", encoding="utf-8")
    for c, th in todo:
        if th not in tc:
            ms = [
                str(m.get("code"))
                for m in ((pool.get(th) or {}).get("members") or [])
            ]
            tc[th] = tops(ms, ind)
        if (c, th) in seen:
            continue
        seen.add((c, th))
        t = classify(th, c, prof, ind, terms, tc[th])
        f.write(
            json.dumps(
                {"date": date, "theme": th, "code": c, "tier": t, "rule_version": RULE_VERSION},
                ensure_ascii=False,
            )
            + "\n"
        )
        n = n + 1
    f.close()
    return n


def main():
    """命令行：对当日题材池全量判档，追写 ``log/gate_shadow.jsonl``。"""
    _dropped = dedupe()
    if _dropped:
        print("gate_shadow: 去重删除 %d 行" % _dropped, file=sys.stderr)
    # --dedupe：只去重、不写新行。CI 在 git commit 前跑这一步，
    # 把早报与晚报两个 runner 汇合后的重复行清掉再提交。
    if "--dedupe" in sys.argv:
        print("gate_shadow: 去重删除 %d 行" % _dropped)
        return
    pool, prof, ind, terms = build()
    _args = [a for a in sys.argv[1:] if not a.startswith("--")]
    date = _args[0] if _args else datetime.date.today().isoformat()
    n = 0
    seen = _seen(date)
    f = OUT.open("a", encoding="utf-8")
    for th, e in pool.items():
        members = [
            str(m.get("code")) for m in (e.get("members") or []) if m.get("code")
        ]
        if not members:
            continue
        top = tops(members, ind)
        for c in members:
            if (c, th) in seen:
                continue
            seen.add((c, th))
            t = classify(th, c, prof, ind, terms, top)
            f.write(
                json.dumps(
                    {"date": date, "theme": th, "code": c, "tier": t, "rule_version": RULE_VERSION},
                    ensure_ascii=False,
                )
                + "\n"
            )
            n = n + 1
    f.close()
    print("wrote", n, date)


if __name__ == "__main__":
    main()
