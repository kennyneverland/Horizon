# -*- coding: utf-8 -*-
"""追加 PROGRESS 一节，保持 LF 行尾。"""
import sys, json, io
sys.path.insert(0, ".")

doc = json.load(open("data/ths_theme_map.json", encoding="utf-8"))
wn = doc["width_note"]
cm = json.load(open("data/ths_concept_members.json", encoding="utf-8"))
print("计数 map %d alias %d cover %d ratios %d caliber %d unmapped %d 成员表 %d"
      % (len(doc["map"]), len(doc["alias"]), len(wn["cover"]), len(wn["ratios"]),
         len(wn["caliber_notes"]), len(wn["unmapped"]), len(cm["concepts"])))

TEXT = """
## 2026-12-12 深夜（六）：补四条题材映射，非题材缺口批量豁免

按用户清单补商业航天、核能核电、智能电网、脑机接口四条，并处理两处遗留。

| 题材 | 落点 | lianban | 同花顺 | 命中 | 覆盖 | 倍数 | tier |
|---|---|---|---|---|---|---|---|
| 商业航天 | 商业航天 48333 | 298 | 500 | 276 | 92.6% | 1.68x | main |
| 核能核电 | 核电 53230 | 145 | 350 | 133 | 91.7% | 2.41x | main |
| 智能电网 | 智能电网 53222 | 97 | 281 | 83 | 85.6% | 2.90x | reference |
| 脑机接口 | 脑机接口 52170 | 34 | 74 | 27 | 79.4% | 2.18x | main |

- 四条均用 `build_ths_members.py` 抓成分入表，成员表概念数 68 → 72。
- 智能电网倍数 2.90x 超 main 上限 2.45x，降 reference；核能核电 2.41x 贴线通过，
  后续板块若扩容会越线，下次复核先看它。
- 脑机接口 lianban 34 只、板块 74 只，覆盖率 79.4% 属部分覆盖，倍数在限内，记 main。

两处遗留：

1. **华为**：主线矩阵近 7 日 5 天出现、37 家涨停、峰值 14 家，是未映射题材里最强的一条；
   但 lianban 无「华为」题材页，同花顺可落点只有「华为昇腾」115 只，把泛华为链算成昇腾会错归。
   **决定不加 map**，在 `unmapped` 记明理由，维持回落 lianban 口径。
2. **机器人概念的 cover 补记**（上一轮留的存量漏检）：lianban 侧无「机器人概念」题材页，
   alias 归一到「机器人」仅 15 只，对人形机器人 502 只倍数 33.5x。`concept_merge` 的同源判定
   （434/502=86.5%）是两个同花顺概念之间的关系，不等于 lianban 有对应成员。
   故 tier 记 `insufficient`，只作名字解析，不进次日校验主读数。

`unmapped` 另加「批量豁免（非题材分类）」：703 个缺口里约 692 个是指数成分、股东结构、
资金属性、状态标签四类，同花顺无对应板块、补了也不构成题材，批量豁免，以后不再重复盘点。

验证：

- 12-11 回放四条：智能电网 3/2（放大）、核能核电 2/3（−1）、商业航天 0/2（−2）、脑机接口 0/0，
  全部走 ths 口径、无回退
- 巡检 `--quiet` exit 0；map 63→67、cover 29→34、unmapped 3→5、成员表 68→72
- 全量测试 **1704 项通过，0 失败 0 错误**
"""

p = "docs/PROGRESS.md"
s = io.open(p, encoding="utf-8", newline="").read()
if not s.endswith("\n"):
    s += "\n"
s += TEXT.replace("\r\n", "\n")
io.open(p, "w", encoding="utf-8", newline="").write(s)
print("PROGRESS 追加完成")
