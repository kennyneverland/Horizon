# -*- coding: utf-8 -*-
"""一次性构建 data/ths_concept_members.json（来源：iFinD 选股 CSV 导出）。

关联强度不自动分档：关键词规则实测 76/117 落空（三未信安、电科网安、
格尔软件等核心票均未命中），强行分档会制造假精度。故 strength 一律留空，
只保留同花顺原文解析供人工/模型标注。回放按全量成员计算。
"""
import csv, io, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")

src = os.path.join(os.environ["TEMP"], "ths_q.csv")
raw = open(src, "rb").read().decode("utf-8-sig")
rows = list(csv.DictReader(io.StringIO(raw)))
assert rows and "股票代码" in rows[0], rows[:1]

members = []
for r in rows:
    code = (r.get("股票代码") or "").strip()
    name = (r.get("股票简称") or "").strip()
    desc = (r.get("概念解析") or "").strip()
    if not code:
        continue
    members.append({
        "code": code,
        "name": name,
        "strength": None,
        "desc": desc,
    })

doc = {
    "schema": 1,
    "source": "ths_ifind",
    "concept": "量子科技",
    "fetched_at": "2026-12-11",
    "member_count": len(members),
    "note": "成员名单与关联强度分属两件事。名单取自同花顺概念板块（117 只，含参股、战略协议等弱关联）；strength 一律留空，待人工或模型标注后再参与统计，当前任何统计都按全量成员计算。desc 为同花顺概念解析原文，作标注依据。",
    "concepts": {
        "量子科技": {
            "ths_name": "量子科技",
            "member_count": len(members),
            "members": members,
        }
    },
}

with open("data/ths_concept_members.json", "w", encoding="utf-8", newline="\n") as fh:
    json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
    fh.write("\n")

print("members:", len(members))
print("size:", os.path.getsize("data/ths_concept_members.json"))
