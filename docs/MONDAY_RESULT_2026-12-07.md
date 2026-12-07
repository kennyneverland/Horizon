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

## 修复记录（同日当晚）

| 问题 | 改动 | 验证 |
| --- | --- | --- |
| news_pool 不入库 | `daily-summary.yml` L152 提交路径加 `data/news_pool` | 全文计数 0 -> 1 |
| gate_shadow 双写 | `src/ai/gate_shadow.py` 新增 `_seen()`，`record()`/`main()` 对 `(date, code, theme)` 幂等 | 同参数连续调两次：16 行 -> 0 行，文件总行数 799 不变 |
| 同义表只剩 3 个 | `data/concept_cache.json` 从 `.gitignore` 移除并入库；`post_market.py` 为空时打 `::warning::` | 自举恢复：3 -> 33 个题材名，18 对完全同物异名 |
| 两份报告非最新代码 | 不改代码：`checkout` 未指定 ref，自动取 main 最新 | 明天重跑自动生效 |

### 双写结构的修正

上一版写「87 个 code 全被写两次、162 组重复」，实测更准确的口径是：

- 87 个 code **每个都出现 3 次以上**，那是一股挂多题材，正常；
- 真正的重复是 **162 组 `(code, theme)`**：637 个唯一键 + 162 重复 = 799 行，
  正好对上「早报 456 + 晚报 343，其中 162 组与早报重叠」。

所以两个 workflow 处理的是**重叠名单**，不是两批不同的票。幂等后，早报写 456，
晚报只补新出现的 181 组，当日文件 = 637 行，清单「M 等于当日新增行数」成立。

### 未处理

- 本地 `log/gate_shadow.jsonl` 有 343 行晚报数据未提交（重复部分已含在内）。
  不手动提交：数据由 workflow 管，且手动提交会把 162 组重复固化进历史。
- 落标率 34/92 = 37%，低于 60% 门槛。同义表恢复后需重跑再测，今天不结案。

## 第 5、6 项补查（同日晚）

### 5. board_theme_map — 未验证（不是没实现）

代码存在：`scripts/post_market.py:2847` 算好后放进 AI 上下文，
`_board_theme_map()` 在 L2326，另有 `tests/test_board_theme_map.py`。
它本来就不进 `market_history`，所以先前「字段缺失」的判断不成立。

今天拿不到三档分布的原因是**页面没渲染这块**：`post-market/2026-12-07.html` 里
strong／partial／weak／unmatched 四个词出现次数均为 0。
按清单要求写「未验证」，不当作通过。

### 6. 空值写法 — 无法核对

`data/focus_ledger/2026-12.jsonl` 只有 **3 行**，日期为 12-01、12-02、12-03，
**12-07 没有记录**。当日 ledger 不存在，就无从核对「缺值写 null 不写 0」。

这不是验收口径问题，是新发现的缺口：ledger 当天没落盘。
`market_history` 里 null 18 处、空串 4 处，但那是晚报数据，不是清单指的 ledger。

### 第 10 项的两个基线数

| 指标 | 12-07 基线 | 状态 |
| --- | --- | --- |
| with_excerpt / pool | 442 / 460 = **96.1%** | 有 |
| loose 占比 | — | **永久缺失** |

loose 占比补不回来：`data/news_pool/2026-12-07.json` 生成在早报 runner 上，
没提交，实例销毁后文件已不存在。只能从 12-08 开始记。

## 收口（同日晚）：第 5 项通过，第 6 项根因已修

### 5. board_theme_map — 通过

它不渲染到页面，只进 AI 上下文（`post_market.py:2847`）。本地用当日数据
复现 `_board_theme_map()`，结果：

| 档位 | 数量 |
| --- | --- |
| strong | 5 |
| partial | 18 |
| weak | 1 |
| unmatched | 7 |

三档都出现，unmatched 7 个是融资融券、基金重仓、保险重仓、股权激励、
业绩预升、社保重仓、深圳本地——全是业绩／持仓／区域类，本就不该映射，
符合清单判据。先前「未产出」是找错了地方：它本来就不进 `market_history`，
也不上页面。

### 6. 空值写法 — 根因已修（当日仍无法核对）

台账从 **12-04 起就没再写入**（11 月连续 8 条，12 月只到 12-03）。

根因：`src/processing/focus_ledger.py` 在 `record()` 里调 `logger.warning`，
但文件既没 `import logging` 也没定义 `logger`。只要 AI 返回了三类判断，
`role_counts` 非空，就抛 `NameError`，整条台账写不进去。

为什么三天没发现：`post_market.py` 把异常吞进 `payload["errors"]`，
而那段统一打印（L5331）在 ledger 调用（L5360）**之前**，之后追加的
永远看不到。

修法：补 `import logging` 与 `logger = logging.getLogger(__name__)`；
ledger 异常当场 `print` 到 stderr。

验证：带三类判断的 payload 跑 `record()`，修复前抛 `NameError`，
修复后输出 `Focus roles: {补涨: 1, 龙头: 1}` 并成功写入
（lianban 3 组 + model 2 组）。

12-07 当日的 model 三类是 AI 输出，没落盘就没了，不伪造补录；
空值写法的核对从 12-08 开始。

### 十项终态

通过 7 项（2、3、4、5、7、8、9），部分通过 1 项（10，loose 基线永久缺失），
不通过 1 项（1，代码已修，当日数为修复前），待重跑核对 1 项（6）。