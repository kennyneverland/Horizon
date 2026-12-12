# -*- coding: utf-8 -*-
"""补 cover['机器人概念']（存量漏检）+ width_note.unmapped 加「华为」「批量豁免」。"""
import sys, json, io
sys.path.insert(0, ".")

pool = json.load(open("data/theme_pool/pool.json", encoding="utf-8"))["themes"]
cm = json.load(open("data/ths_concept_members.json", encoding="utf-8"))["concepts"]

lb = {x.get("norm") or x.get("name") for x in (pool.get("机器人") or {}).get("members") or []}
ths = {m.get("name") for m in cm["人形机器人"]["members"]}
hit = len(lb & ths)
ratio = len(ths) / len(lb) if lb else 0
print("机器人概念：lianban「机器人」%d ∩ 人形机器人 %d = %d，倍数 %.2fx" % (len(lb), len(ths), hit, ratio))

P = "data/ths_theme_map.json"
doc = json.load(open(P, encoding="utf-8"))
wn = doc["width_note"]

wn["cover"]["机器人概念"] = {
    "cover": round(hit / len(lb), 4) if lb else None,
    "hit": hit, "lb": len(lb), "ths": len(ths),
    "verdict": "泛称落点过宽，只作名字解析",
    "tier": "insufficient",
    "note": ("2026-12-12 补记（存量漏检）：map 里「机器人概念」→人形机器人 502 只，但 lianban 侧没有「机器人概念」"
             "这个题材页，alias 归一到「机器人」仅 %d 只，倍数 %.1fx 远超 main 上限。"
             "concept_merge 已判定「机器人概念」与「人形机器人」同源（同花顺内部交集 434/502=86.5%%），"
             "主口径取人形机器人；但那是两个同花顺概念之间的关系，不等于 lianban 侧有对应成员。"
             "故本条只作新闻侧与主线矩阵的名字解析，tier 记 insufficient，不进次日校验主读数。" % (len(lb), ratio))
}
print("cover['机器人概念'] 已补")

wn["unmapped"]["华为"] = {
    "reason": ("主线矩阵里「华为」近 7 日有 5 天出现、累计 37 家涨停、峰值 14 家，是未映射题材里最强的一条；"
               "但 lianban 题材池没有「华为」这个题材页，取不到 lianban 侧成员，覆盖率无从计算。"
               "同花顺可落点为「华为昇腾」115 只（map 里已由「华为概念(华为昇腾)」占用），语义偏窄，"
               "把 37 家涨停的泛华为链都算成昇腾会错归。"),
    "decision": "2026-12-12 不加 map「华为」：加了也只能记 insufficient，且泛称映射到昇腾会错归；维持回落 lianban 口径。",
    "fallback": "resolve_concept 返回 None → theme_streak 与次日校验都回落 lianban 口径，不丢弃、不报错。",
    "revisit": "若 lianban 出现独立的「华为」题材页，或同花顺出现覆盖 37 家涨停的华为链板块，再补映射。"
}

wn["unmapped"]["批量豁免（非题材分类）"] = {
    "reason": ("题材池 759 个题材里未映射 703 个，其中约 692 个不是题材，而是四类分类标签："
               "①指数成分：上证380、深成500、中证500、创业板综、HS300_、上证180_、深证100R、AH股、AB股；"
               "②股东结构：股东户数减少、股东户数增加、股权分散、股权集中、QFII新进、社保新进、养老金、外资背景；"
               "③资金属性：基金增仓、私募重仓、私募新进、保险新进、密集调研、参股新三板；"
               "④状态标签：破发股、微利股、低价股、超跌股、百元股、风险提示、减持计划、转债标的、股权激励、控制权变更。"
               "同花顺没有对应板块，补了也不构成「题材」，且与题材归因无关。"),
    "decision": "2026-12-12 批量豁免，不逐条补映射，以后不再重复盘点这 692 个。",
    "fallback": "未映射题材在 theme_streak 里自动回落 lianban 口径（resolve_concept 返回 None → 用 lianban 家数），不丢弃、不报错。",
    "scope": "仅豁免上述四类分类标签；同属缺口但属于真题材的（商业航天、核能核电、智能电网、脑机接口）已单独补映射。"
}
print("unmapped 已加「华为」「批量豁免」")

io.open(P, "w", encoding="utf-8", newline="").write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
print("已写回；map %d, cover %d, unmapped %d" % (len(doc["map"]), len(wn["cover"]), len(wn["unmapped"])))
