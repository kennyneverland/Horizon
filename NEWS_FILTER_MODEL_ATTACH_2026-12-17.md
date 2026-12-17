# 新闻筛选评级优化 · 附件：2026-12-17 早报 0 条事件与数据存档

> 归属主文档：`docs/NEWS_FILTER_MODEL.md`。本附件单独存档 2026-12-17 早报 0 条事件的时间线、当日数据快照与 12-14～12-17 对照，供 12-18 回验验收评估时直接引用；不改写主文档已有判据。
> 数据口径：`data/analysis/<date>.jsonl` 为评分埋点逐条记录；G = 被闸门拦掉条数，H = 被拦条目中原始分 `score ≥ 8` 的条数，T = 被拦条目中落上题材（`themes` 非空）的条数。

## 一、事件一句话

2026-12-17 早报分析 579 条，仅 5 条过线且全部落在中国股市；跨组去重后剩 4 条，随后 `domestic balance` 在 `foreign == 0` 时把 4 条国内源逐条删到 0，入报 0 条，页面变成空报。直接触发因素是 12-15 15:37 `efcd8c4` 在早报 `ANALYSIS_RULES` 里加严 `tradability` 判定，叠加 `source_cap` 在国内源占满时的清空缺陷。

## 二、时间线（北京时间）

| 时间 | 事件 | 证据 |
|---|---|---|
| 12-15 15:37 | `efcd8c4` 加严早报 `tradability`：只有同行业/同主题、点不出具体 A 股承接的一律判 0 | `git show efcd8c4 -- src/ai/prompting/analysis.py` |
| 12-16 早报 | 严格口径首次生效：分析 574、过线 6（1.0%），较 12-15 的 52 条骤降 | `data/analysis/20261216.jsonl` |
| 12-17 09:03 | 12-17 早报起跑（GitHub Actions `daily-summary`） | 运行日志 01:03:20 UTC |
| 12-17 09:08 | 抓取 600 条；美股异动筛选召回 40、过窗口 40、最终 16 | 运行日志 01:08:52 UTC |
| 12-17 09:35 | 评分埋点完成：579 条 → 过线 5、落题材 83、tradability 拦 546（其中原分≥8 的 5 条、落题材 72 条） | 运行日志 01:35:09 UTC |
| 12-17 09:35 | 跨组去重删 1 条剩 4 条；`domestic balance` 以 `foreign=0` 裁掉全部 4 条国内源；`Balanced digest selected 0/0 items` | 运行日志 01:35:15 UTC |
| 12-17 09:45 | 开盘异动正常取数：`sealed_open=24`、`broken_open=6`、`auction=5`、`late=0.0s` | `data/opening/20261217.json`、运行日志 01:45:01 UTC |
| 12-17 09:45 | 入报统计：抓取 600 / 去重后 579 / 分析后 579 / **入报 0**；生成并部署空报页面，文字版与长图照常推送 | 运行日志 01:45:01～01:47:15 UTC |
| 12-17 11:09 | `13bdd05` 修复：`tradability` 回退宽口径、严格版改 `tradability_strict` 只落盘；`source_cap` 在 `foreign == 0` 时停止删除；入报 0 条时 `_require_digest_items` 抛错并通知失败 | `git show 13bdd05` |
| 12-17 11:17 | `a856179` 手动触发新增 `skip_push` 开关（跳过微信推送，仅生成并发布页面） | `git show a856179` |

## 三、12-14～12-17 漏斗与闸门对照

| 日期 | 分析条数 | 过线 | 过线率 | G（被拦） | H（原分≥8） | T（被拦且落题材） | 整体落题材 | 口径 |
|---|---|---|---|---|---|---|---|---|
| 12-14 | 488 | 31 | 6.4% | 328 | 0 | 23 | 76 | 宽口径 |
| 12-15 | 582 | 52 | 8.9% | 355 | 0 | 28 | 84 | 宽口径（15:37 才改提示词） |
| 12-16 | 574 | 6 | 1.0% | 534 | 5 | 65 | 78 | 严格口径首日 |
| 12-17 | 579 | 5 | 0.9% | 546 | 5 | 72 | 83 | 严格口径 + 国内源清空 |

- 12-17 按板块过线/分析：财经要闻 0/204、其他科技 0/116、中国股市 5/92、AI 硬件 0/84、AI 应用 0/83。
- 12-17 `tradability` 分布：0 共 546 条、1 共 8 条、2 共 25 条；`evidence` 中 rumor 过线 0 条。
- 12-17 交叉校验：被拦 546 条里落题材 72 条（13%），整体 83/579（14%）。
- 12-17 日志中 226 条 `Conduction gate dropped` 是题材传导归因剔除，不删新闻条目，与入报 0 条无关。

## 四、12-17 过线的 5 条明细

| 标题 | 板块 | 原始分 | 落标扣分 | 阈值 | 判定用分 | tradability | 题材 |
|---|---|---|---|---|---|---|---|
| 从「下一个iPhone」到「感觉像死产品」：苹果Vision Pro黯然退场 | 中国股市 | 6.2 | 0.3 | 6.0 | 6.5 | 2 | 无 |
| 盘前必读丨美股芯片股强劲反弹；科创半导体ETF华夏增持2股 | 中国股市 | 7.0 | 0.0 | 6.0 | 7.0 | 2 | 光通信模块、半导体 |
| 芯片股大反攻！闪迪西部数据涨超11%，原油飙升近3%金银齐跳水 | 中国股市 | 8.5 | 0.0 | 6.0 | 8.5 | 1 | 半导体 |
| 高盛：调整汽车相关股目标价 上调福耀玻璃及敏实集团评级至「买入」 | 中国股市 | 5.7 | 0.3 | 6.0 | 6.0 | 2 | 无 |
| 连续增持持股升至超7% 兆易创新朱一明启动10亿元增持计划 | 中国股市 | 5.7 | 0.3 | 6.0 | 6.0 | 2 | 无 |

- 判定用分 = `score_gated + penalty`；落标扣分只参与排序，不参与去留判定（代码注释口径）。
- 跨组去重保留「芯片股大反攻」，丢掉「盘前必读」；剩余 4 条随后被 `domestic balance` 全部裁掉。
- 完整字段（含 id、url、source、evidence）见 `data/analysis/20261217.jsonl` 中 `passed=true` 的 5 行。

## 五、12-17 高分被拦（H）的 5 条明细

| 标题 | 板块 | 原始分 | 阈值 | tradability | 题材 |
|---|---|---|---|---|---|
| Apple commits US$8.5 billion to Micron's Virginia fab for first US-made LPDDR5X | AI 硬件 | 8.0 | 6.5 | 0 | 无 |
| Micron and Apple Expand Partnership with American-made Memory | AI 硬件 | 8.0 | 6.5 | 0 | 无 |
| Gov. Abbott looks to cement his legacy with TSMC's $22 billion Texas buildout plan | AI 硬件 | 8.0 | 6.5 | 0 | 无 |
| 梁汝波：豆包工作日活破 1200 万，豆包工作和飞书企业客户 ARR 超过 65 亿元 | AI 应用 | 8.0 | 6.0 | 0 | 抖音概念(字节概念) |
| Volkswagen Group approves $4B Audi plant in Georgia - WardsAuto | 其他科技 | 8.0 | 6.5 | 0 | 无 |

- 这 5 条是 H 清单，不是误杀证据；12-18 回验时可按需核对其中是否有明确 A 股主体。

## 六、12-17 存档文件与日志摘录

- `data/analysis/20261217.jsonl`：579 行；字段为 `date`、`id`、`title`、`url`、`source`、`profile`、`score`、`score_gated`、`gated`、`penalty`、`threshold`、`passed`、`tradability`、`evidence`、`themes`。**该文件生成于修复前，不含 `tradability_strict` 字段**；12-17 重跑文件（`bf5054b`）曾落该字段；12-17 晚决定 12-18 起把严格口径移出共享提示，不再要求模型产出该字段（模型/落盘字段保留以兼容历史数据）。
- `data/news_pool/2026-12-17.json`：579 条候选，559 条带原文摘要；`counts` = `{analyzed: 579, pool: 579, with_excerpt: 559}`。
- `data/opening/20261217.json`：09:45 开盘快照，`sealed_open=24`、`broken_open=6`、`auction=5`、`max_board=4`。
- 原始存档提交：`c3e35f6`（12-17 09:45 CST，即 01:45 UTC，落盘日历/开盘快照/评分埋点与主线基线）。
- 运行日志关键行（Actions job 日志，UTC）：

```text
评分埋点：579 条 → 20261217.jsonl（过线 5，落题材 83，其中 rumor 过线 0，tradability 拦掉 546，其中原分≥8 的 5 条、落题材的 72 条）
交叉校验：被拦 546 条里落题材 72 条（13%），整体 83/579（14%）
⭐️ Selected 5 items with profile filters
profile pass-rate (kept/analysed): finance-news 0/204, tech-news 0/116, china-market 5/92, ai-hardware 0/84, ai-app 0/83
🧹 Removed 1 topic duplicates → 4 unique items (cross-group)
• domestic balance: trimmed 4 domestic item(s) to keep Chinese sources below foreign sources
⚖️ Balanced digest selected 0/0 items
Counts: 抓取 600 | 去重后 579 | 分析后 579 | 入报 0
Opening block: boards=True pool=True broken=True prev=True prev_from=archive today_sealed_open=24 late=0.0s
```

## 七、12-18 回验验收时怎么用

1. **先看修复是否生效**：12-18 早报为第四态（共享提示词不含 `tradability`，仅中国股市 profile 保留有限 `tradability` 判断）；`data/analysis/20261218.jsonl` 中只有 `china-market` 行有 `tradability`，其他板块该字段为空且不参与闸门；中国股市行的 `tradability` 分布应明显高于 12-16/17 的严格状态。若中国股市仍只有个位数过线，先查其 `tradability=0` 占比与原始分达阈值但被闸门拦掉的数量；其他板块过线少则看分数/阈值，不看 tradability。
2. **按主文档第八节三条判据验收**：① 财经要闻填充率 ≥5/8；② 交叉校验只报 G/H/T 与两端退化，不设效果阈值；③ rumor 过线占比 <5%。同时记录各板块填充率、过线数、G/H/T。
3. **四状态对照**：把 12-18 与三种历史状态并排看：① 12-15 前旧状态（宽口径，12-15 过线 52）；② 12-15 15:37～12-17 第一次早报的严格状态（12-16 过线 6、12-17 第一次过线 5 且入报 0）；③ 12-17 手动重跑状态（严格口径未移出，过线 10、入报 9，539/591 判 0，535/591 与严格字段同判 0）；④ 12-18 新状态（严格口径移出共享提示，仅中国股市保留有限 tradability 判断，其他板块不判断不拦截）。对照记录各状态的分析数、过线数、中国股市 `tradability` 0/1/2 分布、G/H/T、各板块填充率，不要只看入报总数。
4. **国内源清空修复核对**：12-18 日志若出现 `domestic balance: trimmed ...`，确认不会再在 `foreign=0` 时把某组国内源删空；若再次入报 0 条，应看到 `_require_digest_items` 的「入报 0 条：停止生成空报」报错并触发失败通知，而不是生成空报页面。
5. **比较口径注意**：12-16、12-17 第一次是严格提示词样本，12-17 重跑是严格口径未移出的修复样本，12-14、12-15 是旧宽口径样本，12-18 是「共享提示词移除 tradability + 仅中国股市保留有限判断」新状态；四者不可直接同比过线率，应按状态分别归因，重点看 12-18 是否从个位数过线恢复、中国股市板块是否仍能挡住完全无关条目，以及其他板块是否恢复不受 tradability 拦截。
6. **已发页面不回改**：12-17 上午空报已由 11:32 重跑部署覆盖为 9 条版（gh-pages 3a678b2），后续不再回改；12-18 起按新状态执行。
7. **内容优劣比对**：四状态不能只比漏斗数量，还须比对实际新闻内容输出优劣；按第三态附录第八节 8.1 的维度与记录表执行，重点看高分被拦是否误杀、入报是否混入低价值稿、板块结构是否靠凑数填满。

## 八、关联提交与文件

| 项 | 位置 |
|---|---|
| 主文档 | `docs/NEWS_FILTER_MODEL.md` |
| 12-15 加严提示词 | `efcd8c4`（`src/ai/prompting/analysis.py`） |
| 12-17 存档提交 | `c3e35f6`（`data/analysis/20261217.jsonl`、`data/opening/20261217.json` 等） |
| 12-17 修复提交 | `13bdd05`（`src/ai/prompting/analysis.py`、`src/processing/source_cap.py`、`src/orchestrator.py`、`src/processing/analysis_log.py`、`src/processing/news_pool.py`、`src/models.py`、`tests/test_morning_zero_1217.py`） |
| 12-17 跳过推送开关 | `a856179`（`.github/workflows/daily-summary.yml`） |
| 过程记录 | `docs/PROGRESS.md` 12-17 各节 |
| 第三态完整附录 | `docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md` |

## 九、12-17 手动重跑记录（skip_push，11:32～12:08）

- 触发：用户于 12-17 11:32 手动触发 `daily-summary`，勾选 `skip_push`；日志确认 `Disable WeChat push for manual run` 已执行，未运行 `Push long image`，页面照常部署（gh-pages 提交 `3a678b2`）。
- 页面与数据：页面保留重跑版（9 条入报）；`data/analysis/20261217.jsonl`、`data/news_pool/2026-12-17.json`、`data/opening/20261217.json` 已按约定还原为 `c3e35f6` 上午原始快照（579 行、过线 5、09:45 开盘快照 sealed_open=24/broken_open=6）。重跑原始数据保留在 `bf5054b` 与本次运行日志中。
- 重跑结果：分析 591 条 → 过线 10 → 跨组去重 9 → 均衡配比 9/9 → 入报 9（财经要闻 1/8、中国股市 4/10、其他科技 0/5、AI 硬件 3/5、AI 应用 1/5）。
- 闸门与观察字段：G=539、H=4、T=73，整体落题材 92/591；`tradability` 分布 0=539、1=27、2=25；`tradability_strict` 分布 0=555、1=8、2=27、缺失 1。`tradability_strict` 已按修复后口径落盘。
- 过线分布：财经要闻 1/204、中国股市 5/116、其他科技 0/116、AI 硬件 3/81、AI 应用 1/74。原始分加落标扣分达到阈值的共 60 条，其中 50 条被 `tradability=0` 封顶 4.0 拦掉：财经要闻 16 条中拦 15、中国股市 7 条中拦 2、其他科技 9 条中拦 9、AI 硬件 8 条中拦 5、AI 应用 20 条中拦 19。
- 与宽口径对照：12-15 宽口径 `tradability=0` 为 355/582（61%）、过线 52 条；12-17 重跑仍为 539/591（91%）、过线 10 条。重跑数据中 535/591 条的 `tradability` 与 `tradability_strict` 同为 0，说明模型仍在用严格标准判 `tradability`，宽口径没有真正恢复。提示词里仍保留严格口径原文（虽改名为 `tradability_strict`），从现象看很可能被模型同时套用到两个字段；这是待验证的机制判断，不是已证实因果。
- 对 12-18 验收的含义：`13bdd05` 的国内源清空修复和入报 0 条拦截已生效（本次入报 9、未触发拦截），`tradability_strict` 观察字段已生效；但过线数量仍低，12-18 验收时不能假设「宽口径已恢复」。需先处理提示词里严格口径对 `tradability` 的串扰，再按主文档第八节三条判据评估基线周。
- 重跑时点影响：11:32 起跑，`Opening block read 6459s after 09:45; board moves ... dropped`，开盘异动实时板块表被丢弃；新闻窗口为 12-16 11:32～12-17 11:32，与 09:45 早报口径不同。故重跑只用于验证修复，不作为正式早报口径或 12-18 验收的同比基线。
- 第三态完整数据（10 条过线/9 条入报明细、两字段交叉、高分被拦代表条目、12-18 验收用法）见独立附录 `docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md`。

## 十、12-17 晚提示词调整（12-18 生效，第四态）

- 背景：12-17 重跑证明严格口径原文留在共享系统提示时，模型会把严格标准同时套用到 `tradability`，导致 539/591 判 0。按用户 12-17 要求，12-18 起做第四态：把严格口径移出共享系统提示，仅中国股市保留中等强度 `tradability` 判断。
- 共享提示词（`src/ai/prompting/analysis.py`）：完全移除 `tradability` 规则与输出字段（包括 `tradability_strict` 的严格定义）；其他版块不再判断、不输出该字段，也不受该闸门约束。低优先类（组织调整、高管分工、产品改名、内部工具开放、券商评级复述）只压分。
- 中国股市 profile（`profiles/china-market/analysis.md`）：新增「tradability 判定（中国股市）」：2 = 主角是 A 股/港股公司或直接交易对手；1 = 未点名公司但能明确对应 A 股/港股题材或产业链环节；0 = 完全落不到中国股市、无可解释传导。只有完全落不到才判 0，不因未点名公司或只是同主题/海外扩产判 0；并要求该 profile 返回 `tradability` 字段。
- 作用域（`src/processing/tradability.py`）：`GATED_PROFILES` 只保留 `china-market`；其他板块即使出现 `tradability=0` 也不封顶、不拦截。`analysis_log` 的缺失统计也只统计 `china-market`。
- 落盘：`models.py` / `analysis_log.py` / `news_pool.py` 的 `tradability_strict` 字段保留以兼容历史数据；模型不再要求产出，12-18 起该字段应为空/缺失；`analysis_log` 的「严格观察」汇总行改为仅当存在非空值时打印。
- 四状态对照表见第七节第 3 条；12-18 验收按主文档第八节三条判据 + 本附件第七节执行。
