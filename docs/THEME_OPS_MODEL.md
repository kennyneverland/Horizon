# 题材管理与优化：进度、口径与验收计划

> **长期跟踪文档，不按日期另起新文件。** 每次改动在「三、进度」追加一行，待办状态就地更新，
> 结论有变写进「四、环节现状」；不重写历史，作废的判断保留并标注作废日期。
>
> **两个并列的高优先级事项（2026-12-12 用户定级）**
>
> - 共振捕捉：`RESONANCE_MODEL.md` —— 判断题材「在不在动、还能动多久」
> - 题材管理：本文件 —— 决定「有哪些题材、叫什么、属于谁、能不能用、值多少」
>
> 两者是上下游关系：题材管理是共振捕捉的供给方。上游口径错，下游判得再准也是错的。
> 所以本文件的问题优先级不低于共振侧，出现冲突时先修上游。

## 一、一句话状态（2026-12-12）

七个环节里四个有自动产物、三个靠人工表维护。映射 67 条、有覆盖率记录 34 条，其中 `main` 16 条
可直接进主读数。**当前最大风险不是映射错，是上游产物之间不同步**：概念成员表停在 12-11、
词表桥接停在 12-06、热榜只有 1 天历史，而映射表已经是 12-12。

## 二、结构事实（先看这张表）

| 环节 | 主要产物 | 当前规模 | 更新方式 | 新鲜度 |
|---|---|---|---|---|
| lianban 题材库 | `data/theme_pool/pool.json` | 759 题材（active 759 / retired 0） | 每周日 9:00 自动 | 12-12 16:00 |
| lianban 主线矩阵 | `data/mainline_map.json` + `mainline_snapshot.json` | 33 行 | 矩阵每日、行名人工维护 | 快照 12-11 |
| 同花顺概念库 | `data/ths_concept_members.json` | 72 概念 | 人工触发抓取 | **12-11（待核）** |
| 同花顺概念热榜 | `data/ths_hot_list/<date>.json` | 概念 20 / 行业 20 | 每日 | 12-11 17:57 |
| 题材映射 | `data/ths_theme_map.json` | map 67 / alias 7 / dedupe 1 / concept_merge 1 | 人工维护 + 巡检脚本 | 12-12 |
| 题材词表桥接 | `theme_crosswalk.json`、`industry_theme_map.json`、`theme_keywords_manual.json` | 37 组人工词表；行业 492 / 题材 759 / 已映射 406 | 人工 + 共现算法 | **12-06（6 天未动）** |
| 题材优先级 | `data/priority_themes.json` | 181 个 | 人工/脚本 | 待核 |

映射档位分布（`width_note.cover` 34 条）：`main` 16、`reference` 9、`insufficient` 6、`suspended` 3。
只有 `main` 进主读数，其余按档位降级或挂起。

## 三、进度

| 日期 | 事项 | 状态 |
|---|---|---|
| 12-06 | 词表桥接建立：题材×概念共现、行业×题材共现，阈值 min_hit 3 / min_share 0.1 | 已建，之后未更新 |
| 12-08 | 国产芯片题材页下线，剔题阀从 pool 移除 | 已下线，映射保留名字解析 |
| 12-11 | 同花顺概念热榜接入，补 8 个缺口概念，成员表 3 → 11 | 已完成 |
| 12-11 | 同源合并：机器人概念 → 人形机器人（交集 434/502=86.5%） | 已落地 |
| 12-11 | DeepSeek 方案 C：派生池 365 只入成员表 | 已落地 |
| 12-12 | 成员表扩到 72 概念（新增 22 个板块，含 3 个行业合成） | 已完成 |
| 12-12 | 映射补四条（商业航天/核能核电/智能电网/脑机接口），map 63 → 67 | 已完成 |
| 12-12 | 非题材缺口批量豁免约 692 个（指数成分/股东结构/资金属性/状态标签） | 已豁免，不再盘点 |
| 12-12 | 华为概念汇总名不做合并口径（用户裁定，与数字经济同处理） | 已记，代码不改 |
| 12-12 | 本文件建立，题材管理定为高优先级事项 | 已立 |
| 12-12 | 连续强度接进收盘任务（第一批 1） | 已做，待 12-14 晚报首跑验证 |
| 12-12 | 同花顺热榜接进收盘任务（第一批 2） | 已做，待 12-14 晚报首跑验证 |
| 12-12 | 桥接恢复概念索引缓存并重建（第一批 3） | 已做，pair 2145 → 2144；缓存修复待 dispatch 验证 |
| 12-12 | 成员表 `fetched_at` 改每块自记（第二批 4） | 已做，72 块回填，成员逐块 0 差异 |
| 12-12 | 热榜名单补 8 块：概念 华为概念/算力租赁/猪肉，行业 白酒/零售/小家电/影视院线/旅游及酒店（第二批 5） | 已做，块数 72 → 80，老块成员 0 差异 |
| 12-12 | 覆盖率口径更正：按类型拆为 52 概念 + 17 单行业 + 3 合成 + 8 自建，概念覆盖 52/390 = 13.3% | 已更正，旧值「72 概念 / 18%」作废 |
| 12-12 | 行业块改按内部数字 id 直取（脚本加 `--block-id`），id 由种子股反查对齐 URFI 码 | 已落地，5 个 id 记入成员表 note |
| 12-12 | 隔日回验实测：生产者可用，三条基准样本解析正确（DeepSeek 365 / 人形机器人 502 / 华为昇腾 115） | 已实测；晚报渲染块与接线未做 |
| 12-12 | 查证美股异动题材链路：新浪市值池（纳 200+纽 100，7 天 TTL）+ 手工映射表 309 条→152 个题材名 | 已查清；映射纯手工、无校验，152/152 当前全中池 |
| 12-12 | 查证新闻关联题材链路：索引 804 题材（lianban + stockinsky），字面命中→热榜前 200→模型兜底 | 已查清；池 759 全在索引内，索引周日刷新 |
| 12-12 | 查证其它信源：东财（F10 主源/行业/涨停池）、新浪（美股池/行业）、开盘啦（仅人气榜） | 已查清；东财行业缓存停 12-05 |

## 四、环节现状

### 4.1 抓取：九类来源，两种节奏

来源全表见 5.1。本节只讲有产物、有节奏的四类主源；其余五类的现状与断链见 5.1、5.6–5.9。

**lianban 题材库**（每周日 9:00）：759 题材，字段含 `heat / total / ranked / ranked_miss /
complete / miss_streak / members`。`complete=True` 仅 618 个，说明 141 个题材成员抓取不完整
（不足预期条数）。`miss_streak` 分布：0 天 754 个、2 天 4 个、3 天 1 个——连续 3 个交易日无成员
触发剔题阀下架。

**lianban 主线矩阵**：`mainline_map.json` 33 行，`mainline_snapshot.json` 每日快照。
注意 `mainline_map` 的 `note` 仍写「矩阵为固定 16 行」，与实现（33 行）不一致，属文档陈旧。

**同花顺概念库**：80 块，**不是 80 个概念**——拆开是 52 个同花顺概念 + 17 个单行业 +
3 个行业合成 + 8 个自建板块（DeepSeek应用 / Kimi应用 / 印制电路板 / 垂直应用软件 / 基础建设 /
机器人 / 机场 / 集成电路制造）。最大机器人概念 1234、芯片概念 942、DeepSeek概念 760；
最小保险 5、机场 5、集成电路制造 7。**口径更正（2026-12-12 深夜）**：此前记的「72 概念、
覆盖 18%」是块数直接除以 390，混了类型；概念覆盖实际 **52/390 = 13.3%**，行业侧 17/90。
**时间字段已改为每块自记**：每块各带 `fetched_at`，顶层只作汇总（= 最新一块），现状 69 块
记 12-11、11 块记 12-12。**已知偏差一处**：12-12 同批补录的 19 个概念当时未留名单，日期按
12-11 保守记——偏旧不偏新。**行业块取数路径**：`resolve_block` 对行业名一律 query_failed
（概念正常），只能按内部数字 id 直取；id 由 `block_memberships(种子股)` 反查、再按目录的
URFI 码对齐得到，已记入成员表 `note`。

**同花顺概念热榜**：概念榜/行业榜各 20 条，含 `order / rank_chg / hot_tag / tag / change_pct`。
目前只有 1 天数据，`rank_chg` 与「连续 N 天上榜」类判断缺历史基线。

### 4.2 映射：67 条，四个语义隔离的键

| 键 | 语义 | 条数 |
|---|---|---|
| `map` | lianban 题材名 → 同花顺概念名，参与口径换算 | 67 |
| `alias` | lianban 别名 → 题材池当期叫法，只用于取成员池 | 7 |
| `dedupe` | 概念已覆盖该题材时，行业条目不再重复出现 | 1（数字经济→量子科技） |
| `concept_merge` | 两个同花顺概念同源，概念侧只出主口径一条线 | 1（机器人概念→人形机器人） |

四者物理隔离在同一个文件的不同键下，混用会把行业名当概念名。判据见 `scripts/check_theme_map_keys.py`。

**另有第五张映射表，不在 `ths_theme_map.json` 里**：`mainline_alias.json`（人工确认的挂载，
如 地产链→产业地产/商业地产/房地产、食品饮料→预制菜概念/调味品概念/乳业、烟草制品→电子烟）。
它的优先级高于 `mainline_map` 的自动声称，但行名仍要匹配当天矩阵，行不在了就不生效。
两者不能互相替代：`mainline_map` 管「lianban 行业行 → 题材行」，`mainline_alias` 管
「这个行业行今天叫这几个题材名」。此前本文件只登记了 `ths_theme_map` 的四个键，漏了这张。

档位（`tier`）是处置档位，不是质量评分：`main` 正常参与；`reference` 只作参考不进主读数排名；
`insufficient` 样本 < 20 只、覆盖率不可作判据；`suspended` 已挂起回落 lianban 口径。

### 4.3 打标：保留但不参与判断

成员表的 `strength`（关联强度）与 `desc`（概念解析原文）**一律留空**，当前所有统计按全量成员计算。
这是有意为之：未标注的强度若参与权重，等于用空值当 0 参与运算，会静默压低所有概念。

### 4.4 下架：靠剔题阀，不靠人工

判定条件（12-08 立）：连续 3 个交易日无成员 + 本轮怀疑数恰好一个。命中后从 `pool.json` 下线，
`retired_count` 记数。下线的题材**映射保留**，只降为名字解析用途（如国产芯片）。
当前 retired 0。

### 4.5 更名：靠 alias 承接，不做自动改名

lianban 改题材叫法时，`map` 的旧 key 保留（新闻侧与主线矩阵仍在用历史叫法），新增 `alias`
把当期叫法接上。不自动改名，因为改名会同时打断新闻侧关键词与主线矩阵的行名绑定。

### 4.6 词表桥接：三张表，已 6 天未更新

- `theme_keywords_manual.json`：37 组人工同义词（稀土永磁/固态电池/人形机器人 等），早报关键词匹配用。
- `theme_crosswalk.json`：题材 × 概念共现（min_hit 3 / min_share 0.1），12-06 构建。
- `industry_theme_map.json`：行业 492 × 题材 759，已映射 406，12-06 构建。

后两张 6 天未更新，而期间题材池新增了题材、成员表扩了 22 个板块，桥接结果已落后于上游。

**另两张表是「读活写死」**（2026-12-12 夜核实）：

- `theme_aliases.json`（12-03）：读取方 `src/processing/ashare_themes.py` 与 `src/ai/theme_picker.py`
  都在跑，但写入方 `src/processing/theme_alias.py` 没有任何生产导入（零引用），生成链已断。
- `theme_keywords.json`（12-05）：`src/ai/gate_shadow.py`、`scripts/industry_audit.py`、
  `scripts/theme_tier_audit.py` 仍在读，但原生成器 `scripts/build_theme_keywords.py` 已于 12-06
  随 `b696c24` 删除（提交说明「drop broken legacy builder」），现存唯一写入者
  `scripts/mine_theme_terms.py` 零引用。

这两张表的内容只会停在旧版本，读方却以为它在更新。处置见 5.9。

### 4.7 题材权重：已有实现，口径是十日落地阶梯

**2026-12-12 夜核实，原记「现状待核」作废。** `src/processing/theme_weight.py` 已被
`src/orchestrator.py` 导入并参与排序，口径写在模块头部：粗阶梯，不是拟合分。

| 项 | 值 | 含义 |
|---|---|---|
| `LADDER` | (6,1.0) / (4,0.6) / (2,0.3) | 近十个交易日里出现涨停的**天数**档位 → 加成 |
| `OVERHEAT_WINDOW` | 2 | 该线在 2 个交易日内被标记过热，说明仍在回落，不给加成 |
| `SIGNAL_WEIGHT` | 1.0 | 订单/中标/合同可作「资金承载」证据，但不额外给权重 |
| 数据来源 | `mainline_snapshot.json` + `mainline_map.json` | 只读已落盘文件，不额外请求 |

设计意图写在模块里：一天涨停是轮动，十天里六天出现才是市场真正在买单；阶梯要能让读者自己
核对（「这条线最近十天上过七天」是对盘面的陈述，不是模型输出）。

**未并入的部分**：`pool.json` 的 `heat / total / ranked / ranked_miss` 与热榜
`order / rank_chg` 不参与这套权重。两套数字目前互不相干——这正是 P2 要收口的地方：
先确认 lianban 自带的 `heat` 是否并入，再决定要不要第二套计算。收口前不新增。

## 五、全量清单与断链（2026-12-12 盘点）

这一节回答「还有哪些题材工作和来源没被管起来」。盘点口径（2026-12-12 夜全量重扫）：
`scripts/` 61 个脚本里 33 个与题材相关，按「是否被引用」分为主流程、链条、零引用三类；
`data/` 下题材相关文件 61 个（含分片与备份）；`src/processing` 下题材模块 21 个；
11 个 workflow 里题材相关 5 个。

### 5.1 题材来源共 9 类，比原先记的多 5 类

| # | 来源 | 落地脚本 | 产物 | 是否自动 |
|---|---|---|---|---|
| 1 | lianban 题材库 | `build_theme_pool.py` | `theme_pool/pool.json` | ✅ theme-pool.yml |
| 2 | lianban 主线矩阵 | `mainline_matrix.py` + `maintain_mainline_map.py` | `mainline_snapshot.json` / `mainline_map.json` | ✅ 两个 workflow |
| 3 | 同花顺概念库 | `build_ths_members.py` | `ths_concept_members.json` | ❌ 手动 |
| 4 | 同花顺概念热榜 | `fetch_ths_hot_list.py` | `ths_hot_list/<date>.json` | ❌ **无调用方** |
| 5 | 同花顺 F10 个股概念 | `build_stock_concepts.py` → `stock_concepts.py` | `stock_concepts.json.gz.b64` | ❌ 手动 |
| 6 | 东财行业 | `fetch_industry_em.py` → `build_industry_theme_map.py` | `industry_theme_map.json` | ❌ **无调用方** |
| 7 | 人气榜（同花顺+东财） | `renqi.py` | 人气榜产物 | ✅ post-market |
| 8 | 涨停反推题材 | `build_theme_from_limitup.py` | `theme_from_limitup/` | ❌ **无调用方** |
| 9 | 同花顺全量板块目录 | thsdk `industry_block_quotes` + `concept_block_quotes`（一次性落盘，无入库脚本） | `ths_block_catalog.json`（行业 90 / 概念 390） | ❌ 只有目录 |

原先只记了 1–4 四类，漏了 5–9。其中 5（个股概念索引）和 6（行业桥接）是词表桥接的底座，
8（涨停反推）是独立于 lianban 归类的题材识别能力，目前闲置。

**第 9 类是本轮最大的覆盖度发现**：`ths_block_catalog.json`（12-12 15:14）已经落了同花顺
**行业 90 个、概念 390 个**的全量目录，而 `ths_concept_members.json` 的成员只覆盖 **72 个概念**，
覆盖率约 18%。目录在手、成员没抓，意味着「题材池里出现了某个概念、但拿不到它的成员」只能靠
人工补抓——这正是成员表长期靠手动维护的结构原因。

### 5.2 脚本三类，17 个零引用

**主流程在用（4）**：`build_theme_pool`、`mainline_matrix`、`focus_themes`、`renqi`。
（这里指「直接决定对外产物的入口」；若按「挂了 workflow」算则是 10 个，另有
`build_priority_themes`、`build_theme_crosswalk`、`stock_concepts`、`maintain_mainline_map`、
`audit_mainline_map`、`check_mainline_map`。）

**链条中被引用（13）**：`build_priority_themes`、`build_theme_crosswalk`、`build_ths_members`、
`maintain_mainline_map`、`audit_mainline_map`、`check_mainline_map`、`check_theme_map_keys`、
`merge_concept_cache`、`stock_concepts`、`suggest_line_themes`、`align_mainline_lines`、
`replay_ths_members`、`_build_ths_members`（旧版，已被 `build_ths_members` 取代）。

**零引用（16）**，逐个核对过调用方为 0：

`backfill_zt_pool`、`build_industry_theme_map`、`build_mainline_candidates`、
`build_stock_concepts`、`build_theme_from_limitup`、`build_theme_streak`、
`check_theme_next_day`、`collect_mainline_lines`、`fetch_industry`、`fetch_industry_em`、
`fetch_member_profiles`、`fetch_ths_hot_list`、`industry_audit`、`mine_theme_terms`、
`resolve_pool_unresolved`、`theme_tier_audit`、`review_focus`。

口径：上列按「无 workflow、无 src 导入、无其他脚本调用、无测试」四条同时为空计算，
12-12 夜已重算一遍（排除 `scripts/_*.py` 临时脚本与文档提及），共 17 个。

### 5.3 断链后果：哪些产物因此停更

零引用 + 无定时任务 = 产物不会自己更新。对照文件修改时间：

| 产物 | 最后更新 | 生成脚本 | 后果 |
|---|---|---|---|
| `ths_hot_list/` | 12-11（仅 1 天） | `fetch_ths_hot_list`（零引用） | 热榜无法每日落盘，排名变化类判断无历史 |
| `industry_theme_map.json` | 12-06 | `build_industry_theme_map`（零引用） | 行业×题材桥接落后于题材池 |
| `theme_crosswalk.json` | 12-06 | `build_theme_crosswalk`（月更，每月最后一个周日） | **不是失败**：12-06 是手动跑的，下次自动 12-27；真问题是底座用仓库旧索引（见下） |
| `stock_concepts.json.gz.b64` | 12-04 | `build_stock_concepts`（零引用） | 个股概念索引落后，影响题材反查个股 |
| `theme_keywords.json` | 12-05 | `build_theme_keywords`（**12-06 已删**，`b696c24`） | 生成器已废但读方仍在，属「读活写死」 |
| `theme_aliases.json` | 12-03 | `src/processing/theme_alias.py`（**零导入**） | 写入方未接线，别名只读不写 |
| `theme_index.json.gz.b64` | 12-06 | `src/main.py` 周日调 `theme_index_refresh` | **节奏正常**：12-06 是上一个周日，下次 12-13 |
| `priority_themes.json` | 12-06 | `build_priority_themes`（在 theme-pool 里跑） | 优先级名单只在题材池任务时刷新 |

**`theme_crosswalk` 停 12-06 已查清（2026-12-12 夜）**：它的节奏是**月更**（每周日触发、由 guard 判断
「今天加 7 天是否跨月」，只在每月最后一个周日真跑），12-06 是手动跑的，下次自动是 12-27。
所以「停更」不是失败，也不该补成日更。

**但它的输入底座是旧的**：`build_theme_crosswalk.py` 读 `data/stock_concepts.json.gz.b64`，
这份索引由晚报每天 `--save-concepts` 写进 actions/cache、**从不入仓库**，所以仓库副本是
「最后一次有人手动跑」的版本（停在 12-04）。不恢复缓存，每月重建出来的对照表永远基于旧索引。
已修：`theme-crosswalk.yml` 增加 restore `stock-concepts-` 缓存，取最新一次晚报的索引；
没有缓存就退回仓库副本，行为与改前一致。

### 5.4 闲置但可能有用的能力

- `replay_ths_members.py`（603 行）：批量回放「概念成员 vs 当日涨停」，输出命中/误报/漏报。
  这正是用户要的「漏捕可证」工具，目前只在测试里被引用，没进日常验收。
- `theme_tier_audit.py`：离线审计成员主营与题材名是否匹配，可用于发现错归。
- `fetch_member_profiles.py`：成员主营画像缓存，可续跑。
- `mine_theme_terms.py`：从产品标签挖掘题材词，可用于自动扩词表。
- `build_mainline_candidates.py`：用东财行业共现反推「题材→主线」候选，可辅助主线行名维护。
- `resolve_pool_unresolved.py`：把题材池里「有名字没代码」的条目反查补回。

### 5.5 定时任务现状（11 个 workflow，题材相关 5 个）

`theme-pool.yml`、`mainline-matrix.yml`、`mainline-map-watch.yml`、`theme-crosswalk.yml`、
`post-market.yml`（含 `--save-concepts`）。

**没有定时任务的环节**：热榜抓取、成员表抓取、行业桥接、隔日回验、题材连续强度单跑、
个股概念索引、题材词表与别名刷新（索引本身由主流程周日刷，不算缺口）。

另有 6 个 workflow 与题材无关但会碰题材产物：`ci.yml`、`daily-summary.yml`、`deploy-docs.yml`、
`data-size.yml`、`push-longimage.yml`、`us-movers-pool.yml`。

**已删除的题材任务**：`theme-pool-boost.yml` 于 12-05 随 `8d3b443` 删除（临时补抓），
现在题材池只有 `theme-pool.yml` 的三档 cron，没有补抓兜底。

### 5.6 加工层：`src/processing` 里 21 个题材模块（原先只盘了 scripts）

脚本只是入口，真正做换算、判定、影子计算的在这一层。按「有没有生产导入」分三类：

**主流程直连（9）**：`ashare_themes`（orchestrator / enricher / summarizer / theme_direction /
analysis_log 共用）、`mainline`、`mainline_resolve`、`theme_index_refresh`、`theme_key`、
`theme_weight`、`focus_history`、`china_focus`、`lianban_calendar`。

**只挂零引用脚本或测试（8）**：`theme_next_day`、`theme_streak`、`theme_tape`、`theme_verify`、
`theme_verify_brief`、`theme_verify_store`、`ths_hot_list`、`ths_members`。

**没有任何导入（4，待核是否死代码）**：

| 模块 | 本应承担的职责 | 现状 |
|---|---|---|
| `concept_source.py` | 个股→题材，东财 F10 主源 + 同花顺补漏（12-06 实测东财快 3.6 倍、两边交集低至 2/9） | 零导入，双源链没接上，`stock_concepts` 实际只走单源 |
| `theme_alias.py` | 题材同义表两层：成员自举 + 人工显式表（每条须写依据） | 零导入，别名表因此只读不写（见 4.6） |
| `zt_pool.py` | 涨停池读取与字段规整 | 零导入，`data/zt_pool/` 由 `post_market` 侧直接写 |
| `focus_ledger.py` | 重点关注台账读写 | 零导入，台账逻辑内联在 `scripts/post_market.py` |

**这条是本轮最该先修的结构问题**：承载「隔日回验」的 `next_day.py`（内含 `theme_verify` 三件套
调用）只被 7 个测试导入，**没有任何生产入口**；承载「题材连续强度」的 `theme_streak.py` 只被
零引用的 `build_theme_streak.py` 拉起。也就是说，用户在验收里要求的「共振块与隔日回验必须能
捕捉到真实异动题材」，当前只有测试在跑，日常流程并不产出回验结论——`data/theme_streak.json`
之所以 12-12 还在更新，是因为今天手工跑过一次。

**`theme_tape.py` 是本轮新发现的能力**：把 `zt_pool` 里已采到却一直没用的字段（换手率、
成交额、封单额、首封/最后封板时间、开板次数）算成筹码质量指标，输出进 streak 的并列字段。
模块头部写明边界：**只算不判**，档位仍由 `ths_members.judge` 决定，字段缺失返回 `None` 不补 0。
它解释了 `theme_streak.json` 里 `shadow_v3` 键的来源——题材从扩散到退潮的更早信号
（头部换手放大、开板次数上升、首封时间后移）现在有地方算了，但还没进判定。

### 5.7 消费层与台账：题材往下游走了哪些路

这些产物每天都在更新，却不在「抓取/映射/打标/下架/更名/桥接/权重」七环节里，原先没有归属：

| 产物 | 最新 | 写入方 | 用途 |
|---|---|---|---|
| `focus_themes/<date>.json` | 12-11 | `focus_themes.py`（post-market 内） | 当日「主线/活跃/潜伏」三档题材与个股，含 `cited_news` |
| `focus_prune/<date>.json` | 12-11 | `post_market.py` | 被剔除的个股，以及把题材名从 `signal` 文本里剪掉的前后对照 |
| `focus_ledger/2026-12.jsonl` | 12-11 | `post_market.py` | 每日推荐台账，含 `sector / gain60 / from_high60`，是隔日回验的输入 |
| `priority_themes.json` | 12-06 | `build_priority_themes.py`（theme-pool 内跑） | 181 条优先级题材，源为 `mainline_map` 175 + `market_history` 11 |
| `theme_streak.json` | 12-12 | `build_theme_streak.py`（零引用，手工跑） | 9 条连续强度 + `shadow_v3` 影子档位 |

三个口径问题：

- `focus_themes` 的 `BUCKETS` 定义了四档（主线/活跃/潜伏/蓄势），12-11 实际只落三档，
  **蓄势为空**。是当天无蓄势票，还是分支没走到，未核。
- `priority_themes.json` 的 `source` 字段写进了本机绝对路径（`C:\Users\kenny\...`），提交到
  仓库等于把本地目录结构带出去，应改仓库相对路径。
- `focus_themes` 与 `theme_verify` 都读 `focus_themes/`，但后者只读当天；跨日对比
  （「这个题材连续几天在主线档」）目前没有实现。

### 5.8 人工补丁、分片与备份：五个容易被误删或误判的东西

| 文件 | 性质 | 注意 |
|---|---|---|
| `theme_pool/_code_supplement.tsv` | 7 条人工补的 name→code（北京银行、春立医疗、安杰思…） | `build_theme_pool.py` 会读它补代码，**不是临时文件** |
| `theme_pool/_pcb_full.tsv` | PCB 题材完整成员表（name/code/rank，含光洋股份等） | 手工整理，**没有脚本读它**，来源与整理时间无记录 |
| `theme_index.json.gz.b64` + `.p2/.p3/.p4` | **同一份数据的四个分片，不是四份备份** | `theme_index_refresh.write_parts` 按 `PART_COUNT=4` 切块，`read_index` 用字节拼接还原，**删任何一片都会读坏** |
| `stock_concepts.json.gz.b64` + `.p2/.p3/.p4` | 同上（个股概念索引） | 同上，四片各 142599 字节，是切块不是副本 |
| `cache_backup/` | 12-05 的抓取备份（`industry_em` 2.9MB、`industry_sina`、`theme_keywords` 等） | 备份用途，非主链输入；可清理，但需先确认无脚本回读 |

前两项属「人工介入但没有记录」：谁补的、为什么补、什么时候补的都没写。题材池每周日重建，
补丁文件本身不会被覆盖，但补了哪些、是否仍需要无从判断——这是下架/更名之外的第三个
人工干预口子，目前没有登记表。

### 5.9 已删除的资产与「读活写死」的处置

| 资产 | 删除时间 | 提交 | 说明 |
|---|---|---|---|
| `scripts/build_theme_keywords.py` | 12-06 | `b696c24` | 提交说明「drop broken legacy builder」。所以 `theme_keywords.json` 停 12-05 **不是漏接任务，是生成器已废** |
| `.github/workflows/theme-pool-boost.yml` | 12-05 | `8d3b443` | 临时补抓任务，已删；题材池自此没有补抓兜底 |
| `.cache/crosswalk_concepts.json` | 早于 12-03 | — | 桥接中间缓存，已迁到 `data/` |

**结论**：`theme_keywords.json` 与 `theme_aliases.json` 的停更属于「写方已废、读方仍在」。
处理方式不是「补个定时任务重跑」，而是先决定这两张表还要不要：

- 要 → 补回生成器：`mine_theme_terms.py` 已能写 keywords，接线即可；aliases 需把
  `theme_alias.py` 接进 `build_theme_pool` 或 `post_market`。
- 不要 → 把读方切到 `theme_index` 的 `themes` 行内词表（`ashare_themes` 已同时读两处），
  然后停读，避免读一张永远停在 12-03 的表还以为它是新的。

在此之前，任何「词表已更新」的说法都不成立。

## 六、待办（按优先级）

编号于 2026-12-12 夜重排：原第 6 条「题材权重定义缺失」已核实关闭（见 4.7），其余保留原意。

### P0：会让下游读到旧数据，或让验收对象根本没在生产里跑

1. **隔日回验与连续强度不在生产链**（本轮新增，最高优先）：`next_day.py` 承载的 `theme_verify`
   三件套只被 7 个测试导入，`theme_streak.py` 只被零引用的 `build_theme_streak.py` 拉起。
   **2026-12-12 夜已接一半**：`build_theme_streak.py` 已进 `post-market.yml` 的
   `Record the market history`，产物随该步提交；回验接晚报固定块仍未做。
   后果是「共振块与隔日回验必须捕捉到真实异动题材」这条验收，日常流程并不产出结论；
   `theme_streak.json` 12-12 还在更新，是因为手工跑过一次。
   修法：`theme_streak` 接进 `post-market.yml`（收盘后读 `market_history` + `zt_pool`，只写
   `theme_streak.json`）；`next_day` 的回验输出接进次日晚报的固定块。
   验收：连续两个交易日不手工干预，两份产物都有当日结果，且 DeepSeek / 人形机器人 / 华为昇腾
   三条基准样本都被解析到。
2. ~~**概念成员表 `fetched_at` 未随 12-12 补录更新**~~：**已做 2026-12-12 夜**。原问题是字段
   停 12-11、note 却写 12-12 补了 22 个板块。改法：`build_ths_members.py` 新增 `upsert_concept()`，
   每块写自己的 `fetched_at`（默认取北京时间当天，`--fetched-at` 仍可指定），顶层取所有块的
   最大值，不再人工维护；存量 72 块按 note 回填（3 条行业合成记 12-12、69 条记 12-11）。
   验收：字段日期 = 最后一次改动日期，已满足；19 条无名单记录偏旧，偏差方向已写进 note。
3. **成员表覆盖度的口径此前是错的**（2026-12-12 深夜更正）：目录有概念 390 个、行业 90 个，
   而 80 个块里只有 52 个是同花顺概念——「72 概念、覆盖 18%」把块数除以 390，混了类型；
   概念覆盖实际 **52/390 = 13.3%**。修法：按「题材池当期是否用到」分层，先补进池的，
   不要一次抓 390 个（限流风险）。验收：题材池里出现的概念，成员表命中率 ≥ 95%。
   **热榜名单的 8 块已补（2026-12-12 深夜）**：概念 华为概念 1000 / 算力租赁 187 / 猪肉 32；
   行业 白酒 19 / 零售 69 / 小家电 26 / 影视院线 20 / 旅游及酒店 35。
   **但这批补录没有提升题材解析率**：336 个题材页标签里能解析到成员的仍是 35 个（10.4%），
   卡点在映射表不在成员表——「有映射但无成员」为 0，凡已映射的题材本来就有成员。
   命中率要上 95% 得先扩 `ths_theme_map.json`，那是另一件事，需单独决定。
4. **词表桥接停在 12-06**：题材池与成员表都已变化。修法：重跑 `build_theme_crosswalk.py` 与
   `build_industry_theme_map.py`，对比前后映射条数变化。验收：桥接 `built_at` 不早于最近一次
   题材池/成员表变更。
5. **热榜只有 1 天历史，根因是抓取脚本没接任务**：`fetch_ths_hot_list.py` 零引用、无 workflow，
   所以不是「攒 5 天」的问题，是根本不会自动跑。修法：接进每日定时任务，再攒够 5 个交易日
   启用排名变化类判断。
6. **两张表「读活写死」**（本轮新增）：`theme_keywords.json` 的生成器 12-06 已删、
   `theme_aliases.json` 的写入方零导入，而读方仍在跑。修法见 5.9：要么补回生成器，要么停读并
   切到 `theme_index` 行内词表。验收：不存在「读一张停更表却当它是新的」的路径。

### P1：文档与实现不一致

7. `mainline_map.json` 的 `note` 写「固定 16 行」，实际 33 行。修法：更新 note，并说明扩行规则。
8. 本文件「结构事实」表的新鲜度列需随每次抓取更新，避免又出现「文档说 A、产物是 B」。
9. `priority_themes.json` 的 `source` 里带本机绝对路径（`C:\Users\kenny\...`）。修法：改仓库
   相对路径并重跑一次。验收：该文件里不再出现盘符路径。
10. 4 个 `src` 模块零导入（`concept_source` / `theme_alias` / `zt_pool` / `focus_ledger`）：
    逐个判定「接线」还是「删除」。留着会让人以为它在跑，尤其 `concept_source` 的双源策略
    现在等于没生效。

### P2：口径缺口

11. **题材权重与 lianban `heat` 的合并口径**（原第 6 条改写）：权重已实现（4.7），但 `heat`
    未并入。先确认 `heat` 语义，再决定合并还是分列。
12. **`complete=False` 的 141 个题材**：成员抓取不完整，会影响按题材池取成员的下游（活跃档）。
    修法：先统计缺失比例，判断是页面结构问题还是抓取中断。
13. **新题材里混入分类标签**：12-12 新增「定增股」「控制权变更」，与已豁免的四类标签同性质。
    修法：并入批量豁免清单，避免每轮重新判断。
14. **`focus_themes` 蓄势档为空**：12-11 只落三档。先确认是当天无票，还是分支未走到。
15. **人工补丁无登记**：`_code_supplement.tsv`、`_pcb_full.tsv` 没有来源与时间记录。
    建议加 `theme_pool/_patches.md`，记谁补了什么、为什么、何时补，与下架/更名同等对待。

## 七、验收标准与优化节奏

**每次改动映射/成员表/词表后必须做**：

- **基准样本回归**：下面三条是已确认的真实异动题材，共振块与隔日回验都必须能解析到，
  缺任何一条即视为漏捕，不得放行。这三条是用户点名要求的验收对象，不靠记忆列清单。

  | 题材 | 共振块口径 | 隔日回验来源 | 回验成员数 |
  |---|---|---|---|
  | DeepSeek | 行业口径（盘面归类家数） | ths `DeepSeek应用` | 365 |
  | 人形机器人 | 行业口径（盘面归类家数） | ths `人形机器人` | 502 |
  | 华为昇腾 | 概念口径（115 只，在 150 上界内，可正常判 C） | ths `华为昇腾` | 115 |

  说明：三条在共振块的**口径不同**——DeepSeek 与人形机器人因成员过宽（365/502 > 150）
  走行业口径，靠盘面归类家数；华为昇腾 115 只在界内，走概念口径。三者都能判，
  差别只是口径来源。「华为概念」这个汇总名不在此列（已裁定不做合并口径）。
- `scripts/check_theme_map_keys.py --quiet` exit 0
- 计数前后对照（map / cover / 成员表概念数）写进本文件「三、进度」
- 涉及判据的改动另跑全量测试，结果写进进度行

**定期节奏**：

| 频率 | 事项 |
|---|---|
| 每日 | 热榜落盘检查；主线矩阵快照生成；映射解析失败（unresolved）计数 |
| 每周 | 题材池更新后，复核新增题材是否需补映射；映射巡检 |
| 每两周 | 概念成员表与词表桥接刷新；档位分布复核（main/reference/insufficient/suspended） |
| 每月 | 清理已下架题材的映射残留；复核批量豁免清单是否需扩 |

**改判据的门槛**（与共振侧一致）：先用真实数据回放命中/漏报/误伤，量化后再定松紧；
样本不足只观察不改判据。影子先行，留开关。

## 八、明确不做

- **不为宽泛题材做合并口径**：数字经济、华为概念均已裁定不做（题材过宽，对共振与回验价值有限）。
- **不自动改名**：改名会同时打断新闻关键词与主线矩阵行名绑定，只靠 alias 承接。
- **不让未标注的 `strength` 参与权重**：空值当 0 参与运算会静默压低所有概念。
- **不逐条补非题材标签**：约 692 个分类标签已批量豁免，不重复盘点。

## 九、优化计划（2026-12-12 夜定，分三批）

排序原则：先让「已经在算的东西」每天自动跑起来（加法、不改判定），再动数据新鲜度，
最后收口口径与死代码。每批结束都要有可回读的产物，不靠「改完了」自证。

### 第一批：接进流程，不动判定（低风险）

| # | 事项 | 改哪里 | 验收 |
|---|---|---|---|
| 1 | 题材连续强度每日自动生成 | `post-market.yml` 的 `Record the market history` 增加一步，产物并入同一次提交 | **已做（2026-12-12）**：本地 `--dry-run` 出 9 个题材、DeepSeek 在列；契约测试与连续强度测试 15 项通过 |
| 2 | 热榜抓取接每日任务 | 同一 workflow 增加 `fetch_ths_hot_list.py`，产物并入提交 | **已接（2026-12-12）**：本地 dry-run 抓到概念 20 / 行业 20，三条基准样本都在榜；待验：连续 5 个交易日 `ths_hot_list/` 各一份 |
| 3 | 词表桥接：先修底座再重建 | `theme-crosswalk.yml` 恢复 `stock-concepts-` 缓存（**已做 2026-12-12**）；随后手动重建一次对照表 | 重建后的 `built_at` 晚于题材池 `built_at`；映射条数前后对照写进进度；行业侧仍受 `log/industry_em.json`（12-05）限制，另算 |

### 第二批：数据新鲜度（需要判断，逐条来）

| # | 事项 | 关键点 | 验收 |
|---|---|---|---|
| 4 | 成员表 `fetched_at` 随补录刷新 | **已做 2026-12-12 夜**：改为每块自记 + 顶层取最大，收口到 `upsert_concept()` 一个入口 | 字段日期 = 最后一次改动日期（已满足） |
| 5 | 成员表覆盖度往上补 | **热榜名单 8 块已补（2026-12-12 深夜）**，块数 72 → 80；口径更正为概念 52/390 = 13.3%。命中率卡点在映射表（有映射但无成员 = 0），扩映射需单独决定 | 题材池里出现的概念，成员命中率 ≥ 95%（**未达**，需先扩映射） |
| 6 | 隔日回验接进晚报固定块 | **生产者已可用**（`check_theme_next_day.py --dump` + `theme_next_day.check_themes`，2026-12-12 实测三条基准样本解析正确）；**未做**：晚报渲染块与 workflow 接线，刻意不与 12-14 三项首跑同轮，避免混淆归因 | 连续两个交易日不手工干预都有输出，且三条基准样本都被解析到（**后半句已实测通过**） |

### 第三批：收口与清理（需要决定，不急）

| # | 事项 | 待定项 | 验收 |
|---|---|---|---|
| 7 | 两张词表去留 | `theme_keywords` / `theme_aliases` 是补回生成器还是停读 | 不存在「读一张停更表却当它是新的」 |
| 8 | 4 个零导入模块处置 | `concept_source` / `theme_alias` / `zt_pool` / `focus_ledger` 接线还是删除 | 每个都有明确结论，不留悬空 |
| 9 | 人工补丁登记 | 建 `theme_pool/_patches.md` 记谁补了什么 | 补丁可追溯，与下架/更名同等对待 |
| 10 | `priority_themes.json` 去掉本机绝对路径 | 改仓库相对路径后重跑 | 文件里不再出现盘符路径 |

### 每批的统一验收

- 改判据的另跑全量测试；只接流程的至少跑该模块测试 + `workflow_contract.py`
- 产物回读一次，把「实际生成了什么」写进三、进度，不写「应该会生成」
- 与 `RESONANCE_MODEL.md` 交叉的事项（成员表规模、回验口径）两处同步

## 十、更新约定

- 本文件只追加，不重写历史；作废结论保留并标注作废日期与原因。
- 每次改动涉及的文件、生效条件、验证方式、失败兜底，写进「三、进度」对应行。
- 与 `RESONANCE_MODEL.md` 交叉的事项（如成员表规模、同源合并），两处都要同步，避免口径分裂。

## 十一、上游三问：美股映射、新闻题材索引、多信源（2026-12-12 深夜查证）

本节回答三个上游问题——题材从哪来、怎么更新。依据是代码与产物实测，不是推断。

### 11.1 美股异动的题材：一张手工映射表

链路在 `src/processing/us_movers.py`：

1. **池子**：新浪美股按市值降序翻页，纳斯达克收 200 只、纽交所收 100 只，7 天过期重建
   （`scripts/refresh_us_universe.py`，每周一 14:00）；另有手工池叠加。缓存
   `data/us_movers_universe.json`（built 2026-12-10）。
2. **异动判定**：24 小时内涨跌幅绝对值 ≥ 3%，按幅度取前 8（`TOP_N=8`），杠杆 ETF 单列排最后。
3. **题材**：`data/us_movers_map.json`，309 条美股代码 → 152 个 A 股题材名，一只美股可对多题材
   （如 `aapl → 消费电子 / AI手机 / 苹果概念`）。
4. **硬约束**：该文件 `_note` 写明「题材名必须与 `data/theme_pool/pool.json` 完全一致，否则
   热度为空」——对不上时**静默降级**，不报错。

**实测（2026-12-12）**：152 个题材名与池 759 全部对得上，当前没有静默空热度；`updated` 停在 12-08。

**缺口**：映射表纯手工，没有生成脚本、没有校验、没有随题材池变动同步的机制；名字一旦对不上，
表现是「热度为空」而不是报错；152 个名字只覆盖池的 20%，美股异动落在其余题材上时无从表达。

### 11.2 新闻的关联题材：字面词表 + 模型兜底

链路在 `src/processing/ashare_themes.py` 与 `src/ai/theme_picker.py`：

1. **索引**：`data/theme_index.json.gz.b64` 四片（`.p2/.p3/.p4` 是分片不是备份，缺一片读坏；
   内容是 zlib 压缩后 base64，不是 gzip）。当前 804 个题材，built **2026-12-06**，字段含成员数
   与派生关键词。
2. **两源**：lianban 题材目录与成员（CC BY 4.0）+ **stockinsky.com 概念名称与描述**（辅助主题识别）。
3. **匹配顺序**：字面词表命中（`MIN_SCORE=0.5`、`RELATIVE_CUTOFF=0.72`）→ 热点榜前 200 优先
   （`HOT_THEME_LIMIT=200`）→ 字面全不中才交模型（先写传导链与环节词，再从候选题材里选，
   `MIN_PICK_SCORE=60`）。
4. **上限**：每条新闻最多 3 个题材，每题材最多 5 只成员。成员缓存 7 天过期，连续 3 天无成员
   触发剔题阀。

**实测**：池 759 全部在索引里（池有索引无 = 0），索引比池多 45 个池外题材。

**缺口**：索引**周日才刷新**且只追加不删，周中新冒出的题材字面匹配拿不到，只能靠模型兜底；
索引只收 lianban 题材，**同花顺概念不进新闻匹配**；可选别名表 `data/theme_aliases.json`
写方已废（12-03 停更，`theme_alias.py` 零导入），「英文/别名叠加」这层实际冻结。

### 11.3 除 lianban 与同花顺，还有东财、新浪、stockinsky、开盘啦

| 信源 | 用在哪些环节 | 现状 |
|---|---|---|
| 东方财富 | 题材池构建、个股→题材名（F10 核心题材，**主源**）、行业口径、涨停池补录、人气榜 | 27 个文件引用；实测东财 0.64s/只 vs 同花顺 2.31s/只，两边命名交集仅 2/9，故东财主用、同花顺补漏 |
| 新浪 | 美股市值池、行业缓存 `industry_sina.json` | 行业缓存停在 12-05 |
| stockinsky.com | 新闻匹配索引的概念名称与描述 | 随索引周日刷新 |
| 开盘啦 | 人气榜三源之一（`scripts/renqi.py`） | 仅人气榜，不进题材 |
| 连板网 | 题材池、主线矩阵、成员页、人气榜 | 主源，口径见四、五节 |

**东财侧旧账**：`data/cache_backup/industry_em.json` 停在 **12-05**，
`data/industry_theme_map.json` 因此 built 12-06，行业侧映射一直没跟上题材池变化。

**没有的事**：雪球、问财（wencai）在仓库里零引用；也不存在「东财 / 连板网 / 同花顺」三方题材名
对照表——这正是下面要补的。

### 11.4 由此新增第四批待办

| # | 事项 | 关键点 | 验收 |
|---|---|---|---|
| 11 | 美股映射表加只读校验 | 检查映射里的题材名是否都在 `pool.json`；对不上的列出来，不自动改 | 每日能列出失效映射；当前基线 152/152 全中 |
| 12 | 美股映射随池更新 | 题材改名/下架时给候选（改名走同义、下架标红），人工确认后写回 | 连续两周无静默空热度 |
| 13 | 同花顺概念进模型候选 | 概念名作为**第二套候选**进 `theme_picker`，不动字面匹配层 | 新闻出现同花顺口径名时，候选里能看到对应概念 |
| 14 | 别名表复活或注销 | `theme_aliases.json` 写方已废、读方仍在：补写方或从读方摘掉 | 二者一致，不留半死层 |
| 15 | 东财行业缓存重抓 | `industry_em.json` 停 12-05，重抓后重建 `industry_theme_map.json`，前后条数对照 | `built_at` 晚于题材池；变化写进进度 |
| 16 | 三源题材名对照表 | 东财 / 连板网 / 同花顺三套命名各一份做共现，标「同义/包含/无关」 | 表可查，供映射与改名时参考 |

排序理由：11、12 是静默失败，先做；15 是已知旧账，一次重抓即可；13、14 动的是判断层，
要单独一轮；16 是基础资料，跟着 11、12 一起做最省事。
