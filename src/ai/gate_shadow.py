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
import sys
from pathlib import Path

# 本文件在 src/ai/ 下，上溯两级是仓库根。只按文件位置算，不看工作目录。
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "log/gate_shadow.jsonl"

# 规则版本号：同一个号对应同一套四档参数。参数一改就升一位，
# 否则 20 天后样本混在一起，分不清哪条记录是哪套规则下的。
RULE_VERSION = 1

__all__ = ["ROOT", "OUT", "RULE_VERSION", "load", "lv", "build", "tops", "classify", "record", "main"]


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

def record(codes, date, themes=None):
    """记录候选票的四档判定，返回写入行数。

    ``codes`` 只收纯代码（``300324``），不收「旋极信息（300324）」；
    ``themes`` 为空时按题材池反查该代码所属的全部题材。
    """
    pool, prof, ind, terms = build()
    cmap = collections.defaultdict(list)
    for th, e in pool.items():
        for m in e.get("members") or []:
            cmap[str(m.get("code"))].append(th)
    tc = {}
    n = 0
    seen = _seen(date)
    f = OUT.open("a", encoding="utf-8")
    for c in [str(x) for x in codes]:
        for th in themes or cmap.get(c) or []:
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
    pool, prof, ind, terms = build()
    date = sys.argv[1] if len(sys.argv) - 1 else datetime.date.today().isoformat()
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
