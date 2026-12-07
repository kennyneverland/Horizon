# 2026-12-07 首跑验收结果

早报 workflow `daily-summary` 02:04 UTC（10:04 北京）跑在 **a9fe36c**；
晚报 workflow `post-market` 10:30 UTC（18:30 北京）跑在 **d1bacfa**。
日志：`logs_129054866404.zip`（早报）、`logs_129229371523.zip`（晚报）。

## 十项结论

| # | 检查项 | 结果 | 证据 |
| --- | --- | --- | --- |
| 1 | 影子记录行数一致 | **不通过** | 日志 `Gate shadow: 61 codes, 456 rows`；`log/gate_shadow.jsonl` 当日实际 **799 行 / 87 codes**，差 343 行 |
| 2 | tier 分布 | 通过 | benefit 235 / carrier 270 / drop 294，**unknown = 0** |
| 3 | 当日量级 | 通过 | 799 行，在几十到几百区间 |
| 4 | jsonl 入库 | 通过 | `log/gate_shadow.jsonl` 在仓库，随早报归档提交 |
| 5 | board_theme_map | **未产出** | 页面无 strong/partial/weak/unmatched，`market_history` 无该字段 |
| 6 | 空值写法 | 部分核对 | `market_history` 里 null 48 处、空串 6 处；未逐字段区分 null/0 |
| 7 | 回验样本落盘 | 通过 | `data/verify/2026-12-07.json` rows = **12**，与日志「落盘 12 只」一致 |
| 8 | verify 日志 | 通过 | `verify: 落盘 12 只 -> data/verify/2026-12-07.json` |
| 9 | 另两行日志 | 通过 | `from_high: 面板 15/15 只用本地收盘口径，其余留空`；`fund_note: 9 只带业绩风险提示` |
| 10 | 共振块渲染 | **部分通过** | 块出现且空池时文字明确；但新闻侧为空，三条件无法逐条印 |

## 三个真问题

### 一、news_pool 从未入库（第 10 项根因）

早报日志：`News pool: 460 条候选，442 条带原文摘要 -> data/news_pool/2026-12-07.json`，
文件确实生成了。但：

- `daily-summary.yml`（早报）全文 **0 次**提到 `news_pool`，提交路径只有
  `data/calendar data/opening data/analysis data/mainline_snapshot.json log/gate_shadow.jsonl`；
- `post-market.yml`（晚报）的提交路径里有 `data/news_pool`，但晚报跑在**另一个 runner**，
  拿不到早报那份新文件。

所以 news_pool 每天生成、每天丢弃。晚报共振块读到的是空目录，页面才写
「新闻候选池尚无当前窗口内容」。这不是今天偶发，是**结构性失效**。

连带后果：

- 共振块的 loose 占比无法计算（清单要求的 12-08 对照基线拿不到）；
- `with_excerpt / pool` 只能从日志读：**442/460 = 96.1%**，正文匹配这条路是通的。

修法：把 `data/news_pool` 加进 `daily-summary.yml` 的提交路径。一行改动。

### 二、gate_shadow 被两个 workflow 各写一次（第 1 项）

799 − 456 = 343 行、87 − 61 = 26 codes，正好是晚报追加的那批；162 组
`(code, theme)` 重复。清单的「M 等于当日新增行数」按单次跑核算，两边都写就对不上。
要么只让早报写，要么清单改成「等于两次之和」。

### 三、今天的两份报告都不是最新代码

- 早报 a9fe36c：早于今天 17:26 的全部改动 → `focus_themes` 里**没有 focus_hot**，
  盘面行不会有「已过热」；
- 晚报 d1bacfa：含 13f45be 的 hot 渲染，但**不含** 45aa2a9 的并集修复，
  用的是「优先 snapshot、读不到才退回矩阵」的旧逻辑。

所以今天不能用来验收过热标记。页面 `已过热` 计数 = 0，不能据此判定功能失败。

## 其他观察

- **落标率 34/92 = 37%**，低于 60% 门槛，未落标条目扣 0.3 分；
- **同义表只有 3 个题材名**（`resonance: 同义表 3 个题材名`），`concept_cache`
  不在 CI 上，自举归零，共振的别名匹配基本没开；
- **过热跳过 0 条**（早报加权），当天没有过热线；
- 晚报页面已部署（gh-pages `39fd1bd`），共振块位置正常。

## 待办

1. `daily-summary.yml` 提交路径加 `data/news_pool`（一行，优先）；
2. 决定 gate_shadow 由谁写，并同步改清单口径；
3. `concept_cache` 缺失时给显式告警，不让同义表静默退化到 3 个；
4. 明天（12-08）用新代码重跑，再验一次过热标记与 loose 占比。
