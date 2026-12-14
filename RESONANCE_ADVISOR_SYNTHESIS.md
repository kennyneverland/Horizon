# 第三方「题材四阶段捕捉模型」建议整合

- 建档日期：2026-12-14
- 来源：用户转述的第三方顾问建议，共四轮
- 状态：**已整合，未开工**。全部排在 12-25 v3 转正判定之后
- 本文只做记录与判定，不改代码、不动阈值

---

## 一、建议来源与轮次

| 轮次 | 核心主张 |
|---|---|
| 一 | 四维指标（题材强度、资金、新闻、连板）构建题材评分 |
| 二 | 把四维细化成四阶段（启动／发酵／高潮／退潮）打分 |
| 三 | 双主线打分 `S_push` / `R_fade` + 状态机 |
| 四 | 放弃打分，改为「规则定布尔标签 + 落盘留痕 + 模型解释状态」，并给出五标签定义与全自动流水线架构 |
| 五 | 字段级落地版：共振因子字段、三态口径表、模型判断与成文约束（2026-12-14） | 结构可用；3 处前置依赖缺失、2 处与既定原则冲突、3 处口径待定，见第八节 |

第四轮的方向与 Horizon 既定口径一致，前三轮的加权打分方案**不采纳**（理由见第三节）。

---

## 二、本轮实测：仓库现有数据能支撑什么

2026-12-14 实测 `data/` 下 23 个数据目录，与五个标签直接相关的如下。

### 2.1 实测结果

| 数据源 | 文件 | 关键字段 | 覆盖 |
|---|---|---|---|
| `data/zt_pool/` | 每日一个，现存 10 个交易日（11-27 至 12-11） | `code,name,pct,amount,float_mv,turnover,seal_amount,first_seal,last_seal,open_times,boards,sector` | **仅涨停股**，12-11 为 57 只 / 39 个板块 |
| `data/market_history/` | 每日一个，含 10 日窗口 | `kpi`（limit_up、limit_down、lianban、max_board、seal_rate_pct、zhaban、adv、dec）、`breadth.today`（up_ratio_pct、above_ma20_pct、above_ma50_pct、stage2_pct、stage4_pct 等）、`regulatory`、`strength_all`、`filter`、`lines` | **全市场级**；`strength_all` 387 条为**板块级** `{name,pct,net}`，不是个股 |
| `data/theme_pool/pool.json` | 单一文件 | 759 个题材，每个 `members` **仅 5 只**（`total=5`） | 成员表覆盖窄 |
| `data/news_pool/` | 每日一个 | `id,title,url,source,profile,author,published_at,score,excerpt` | 12-12 为 564 条，**无 cluster 字段** |
| `data/resonance_judge/` | 每日一个 | `themes[].{name,resonance,direction,evidence,reason}` | 模型判共振**已落地运行** |

### 2.2 三条关键结论

1. **封单金额与换手率是有的**。`zt_pool` 的 `seal_amount`、`turnover` 在 12-11 的 57 行里 57/57 全非空，另有 `open_times`（炸板次数）、`boards`（连板数）、`first_seal/last_seal`（首末封时间）。此前判断「封单金额拿不到」**作废**。
2. **监管异动名单是结构化的**。`market_history.regulatory` 12-11 有 19 条 `{name,code,boards}`，可直接支撑「是否发布异动公告」这一支。`boards` 的确切含义待确认（疑为异动窗口天数或连板数）。
3. **全仓没有个股日线序列**。搜索 `kline / daily / quote / bar / hist` 只命中 `data/market_history` 与 `log/mainline_lines_history.json`，均为板块级或全市场级，**没有个股 OHLCV、没有个股均线、没有个股历史量能**。

### 2.3 唯一阻塞点

第 3 条是五个标签的共同瓶颈。凡需要「个股均线 / 量比 / 上影线 / 板块内个股涨跌分布」的规则，**今天全部算不了**，不是数据质量差，是没有这份数据。

**解法**：`theme_pool` 759 个题材 × 5 只成员，去重后量级在数百到一千，用 iFinD 一次性取 60 日线落盘缓存，之后每日增量。这个量级符合 iFinD「少量标的高精度查询」的定位，不需要全市场 5000 只。

---

## 三、逐条判定

判定三档：**采纳** / **改造后采纳** / **不采纳**。

### 3.1 五个布尔标签

| 标签 | 判定 | 依据 |
|---|---|---|
| `is_heavy_vol_stall` 天量滞涨 | **改造后采纳** | 炸板（`open_times`）、封单减弱（`seal_amount` 环比）、换手率（`turnover`）今天就能算；但「量比」缺个股 20 日均额、「长上影」缺 high/low、「涨幅收窄」缺日内序列。且滞涨的票往往已跌出涨停池，`zt_pool` 存在结构性盲区。**需补个股日线后才能完整实现** |
| `is_leader_lagging` 龙头掉队 | **改造后采纳** | 「龙头当日涨幅 vs 板块涨幅」可算（板块 `strength_all.pct` + 龙头 `zt_pool.pct`），但龙头不涨停就没有当日数据；「跌破 MA5/MA10」「距前高回撤」**需补个股日线** |
| `is_laggard_broken` 后排破位 | **不采纳（当前数据下）** | 需要板块内个股涨跌分布与均线位置。`theme_pool` 每题材仅 5 只成员且含龙头，后排样本剩 3–4 只，统计无意义；`strength_all` 是板块级不是个股级。**补个股日线 + 扩成员表之前不做** |
| `is_ann_cooling` 公告降温 | **拆两支** | 「是否发布异动/风险提示公告」→ **采纳**，`regulatory` 现成结构化；「收入占比极小/尚未形成收入」等语义判断 → 归模型解释层，不做布尔 |
| `is_news_blunting` 新闻钝化 | **拆两支** | 「新增事件簇数下降」→ **改造后采纳**，`news_pool` 有 title+excerpt 可做聚类，但**无 cluster 字段，需新建**；「权威口径转冷静」「泛化混炒」→ 语义判断，归模型解释层 |

**统一补充**：三个数值标签必须是 **True / False / 数据不足** 三态。成员表没抓到、`zt_pool` 当日无该票时置「数据不足」而非 False，否则会把取数失败误读成「没破位」。

### 3.2 流水线设计

| 建议项 | 判定 | 依据 |
|---|---|---|
| 定时抓取（盘中每 1–5 分钟轮询） | **不采纳** | 无盘中产品形态；lianban 每出口 IP 每天 40 个题材页，物理上做不到 |
| 规则引擎算布尔标签 | **采纳** | 即数值层 |
| 状态机自动判「共振」 | **改造后采纳** | 只作落盘标记与模型输入，**不下结论**（理由见第四节） |
| 告警网关（防抖/冷却/多级推送） | **不采纳** | 无推送形态；但「跃迁才提醒」的思想用于晚报呈现口径 |
| 事件簇去重（cluster_id + 只统计新增） | **采纳，本轮价值最高** | 把「量增质减」从语义判断变成可算数值 |
| 词典/规则 ID 版本化落盘 | **采纳** | 并入留痕字段 |
| 盘后数据不污染盘中状态 | **采纳** | 需核查现有口径是否已显式写明，未写则补 |
| 成分股分核心池/后排池 | **改造后采纳** | 现有 `theme_pool` 只有 5 只成员，分层无从谈起；先扩成员表 |
| 历史回放调阈值 | **部分采纳** | 只能排除「零触发」和「全触发」两个极端故障；中间区间靠回放调就是拟合历史 |

### 3.3 前三轮打分方案

| 建议项 | 判定 | 依据 |
|---|---|---|
| 四维加权打分 | **不采纳** | 权重无客观真值，样本量小，必然反复调参 |
| 双主线 `S_push`/`R_fade` | **不采纳** | 与 `RESONANCE_MODEL.md` 第八节「不得加第四个指标」冲突，且与 v3 转正的双变量冲突 |

---

## 四、三处口径冲突

### 4.1 状态机自动判共振 vs 共振判断交给模型（硬冲突）

Horizon 已定：新闻与题材共振的判断交给模型，不再叠加代码判断（`resonance_judge` 已在跑，字段 `resonance/direction/evidence/reason`）。顾问的 `is_resonance_start` / `is_resonance_top_fade` 是**用代码下共振结论**，两者不能并存。

更关键的是链条缺陷：状态机的新闻侧输入端是 `is_news_blunting` 或 `is_ann_cooling`，而这两条已被判定为语义判断、做不成可靠布尔。**输入端不可靠 → 状态机不可靠 → 推送更不可靠**。落盘记录时误报只是日志噪音，一旦推送「共振拐点出现」，误报就成了错误建议。

**处置**：状态机降级为落盘标记，结论仍由模型给理由。

### 4.2 盘中高频轮询 vs 早晚报形态与抓取配额

Horizon 是早报（工作日上午）+ 晚报（18:30）。顾问设计的是实时盯盘系统。lianban 每出口 IP 每天 40 个题材页、每晚 22:00–24:00 跑 3 轮，物理上不支持盘中轮询。**不为不存在的产品形态建基础设施。**

### 4.3 组合映射表是隐性权重

顾问给的两个「布尔组合 → 状态提示」例子，一旦穷举成组合表，等于把权重换个形式塞回来，同样没有客观真值。**只给「命中几条、命中哪几条」，组合解释交给模型。**

---

## 五、此前判断的更正

| 此前判断 | 更正 | 依据 |
|---|---|---|
| 封单金额、炸板拿不到 | **作废**。`zt_pool` 有 `seal_amount`、`open_times`，57/57 全非空 | 2.1 实测 |
| 三条数值规则今天就能算 | **下调**。实际只有 `zt_pool` 内的部分子规则可算，MA/量比/上影线全缺 | 2.3 实测 |
| `is_ann_cooling` 只是「部分可做」 | **上调**。`regulatory` 是结构化异动名单，异动公告这一支现成可用 | 2.1 实测 |

---

## 六、整合后的三层结构

不加第四层。

| 层 | 承担者 | 内容 | 留痕 |
|---|---|---|---|
| 数值层 | 代码 | 三个数值布尔（三态）+ `new_cluster_cnt` + 中间值 + 规则 ID | 每日每题材一行，字段见下 |
| 判断层 | 模型 | 看布尔量 + 新闻原文，下共振结论、写理由、引证据 | 沿用 `resonance_judge` 现有字段 |
| 呈现层 | 早晚报栏目 | 只写跃迁和新增恶化项，延续的标「延续」 | — |

**数值层落盘字段**（并入 `data/resonance_shadow/<date>.json`，与 5.8 留痕要求合并，不另建一套）：

- 主键：`date`、`theme`、`leader_codes`
- 布尔：`is_heavy_vol_stall`、`is_leader_lagging`、`is_laggard_broken`、`is_ann_flag`（异动公告）、`is_cluster_declining`
- 中间值：`leader_pct`、`theme_pct`、`seal_amount_chg`、`open_times`、`turnover`、`news_total_cnt`、`new_cluster_cnt`、`regulatory_hits`
- 审计：`rule_ids`、`data_status`（ok/partial/missing）

**呈现层口径**：昨天已报退潮、今天只是延续且无新增恶化项，晚报写「延续」而不是当新发现重报。这与「早报沿用前一日晚报判断」的既有设计一致，不需要新建冷却机制。

---

## 七、排序与待办

全部排在 **12-25 v3 转正判定之后**，挂在 `RESONANCE_MODEL.md` 5.8 三个介入点框架下。

1. **前置（阻塞项）**：用 iFinD 取 `theme_pool` 全部题材成员股的 60 日线，落盘缓存，验证覆盖率
2. **第一步**：扩成员表（当前每题材仅 5 只，后排破位无样本）
3. **第二步**：数值层三态布尔 + 中间值落盘，观察模式只记录不参与决策
4. **第三步**：`new_cluster_cnt` 聚类，先看分布再定阈值
5. **第四步**：攒满 10 个交易日观察期，回验假阳性/假阴性，只修定义不调权重

**不做**：盘中轮询、实时告警网关、组合映射表、任何加权打分。

---

## 八、轮次五：字段级落地版（2026-12-14）

顾问在收到「两份每日报告、判断权归模型、数据边界是硬的」说明后，给出了字段级方案。
本节记录其内容与判定，**记录在案，未开工**。

### 8.1 建议内容摘要

**A. 代码计算的共振因子（要求输出客观数值 + 三态，不输出抽象分数）**

| 类别 | 字段 |
|---|---|
| 新闻/催化 | `news_cluster_cnt`（去重事件簇数）、`new_cluster_delta`（新增簇变化）、`source_tier_max`（信源层级 1 传闻 / 2 主流财经 / 3 官方）、`cooling_claim_hits`（冷静降温表述命中数） |
| 公告/监管 | `cooling_ann_cnt`（异动/风险提示公告数）、`no_rev_phrase_hits`（「收入极小/占比不足 1%/尚未形成收入」命中数）、`supervision_alert_cnt`（监管异动名单命中数） |
| 板块/涨停池 | `sector_ret_1d`、`sector_net_inflow`、`limit_up_cnt`、`max_streak_cnt`、`seal_amt_max`、`seal_amt_delta`、`broken_board_cnt`、`avg_turnover` |
| 明确留接口（数据不足） | `leader_vol_stall`、`leader_ma_break`、`laggard_broken` |

**B. 六个三态标签**：`news_has_new_cluster`、`news_blunting`、`ann_cooling`、`sector_heat_up`、`board_divergence`、`laggard_broken` / `leader_ma_break`（后两者当前默认 `数据不足`）。

**C. 模型工作方式**：把新闻/公告侧与板块/涨停池侧放同一时间窗交叉对照，不靠硬编码组合查表；启动共振看「新增簇 + 信源升级 + 板块走强」，转弱共振看「新闻钝化/公告降温 + 涨停分歧」；`数据不足` 的维度不得声称已统计。盘前先逐条回检昨日判断（成立/不成立/待验证），盘后显式回答「昨天说 A、今天为什么变了」。

**D. 成文约束**：多说读者含义与变化证据链，少说内部字段名与三态标签堆砌，不把理论进展说成已落地。

**E. 落盘示例**：`trade_date / theme / facts{…} / tri_state_tags{…} / prev_conclusion{claim, status_to_check}`。

### 8.2 逐条判定

| 建议项 | 判定 | 依据 |
|---|---|---|
| `news_cluster_cnt`、`new_cluster_delta` | **需前置（阻塞）** | `news_pool` 无 cluster 字段（见 2.1）。这两个字段驱动 `news_has_new_cluster` 与 `news_blunting` 两个核心三态，是共振判断的新闻侧输入端，聚类未做前只能输出 `数据不足` |
| `source_tier_max` | **需前置（阻塞）** | 无「信源 → 层级」映射表。且它被用作 `news_has_new_cluster = 是` 的条件之一（信源层级提升），分级表未建前该条件不能生效 |
| `cooling_claim_hits`、`no_rev_phrase_hits` | **不采纳（数值化语义判断）** | 属关键词命中计数，中文表述无限、误报高；与 4.3「组合映射表是隐性权重」同类，等于把语义判断做成数值。正确处理：原文段落原样喂模型，代码最多做召回不做判定 |
| `supervision_alert_cnt` | **改造后采纳（单列字段）** | 选股层面已定「监管异动只要在过去 10 日名单里就剔除」，不是提示、不是降权。若并入 `ann_cooling`，「已剔除」与「仅提示」两条口径会打架。只用于叙述与风险提示，不参与选股 |
| `sector_ret_1d`、`sector_net_inflow`、`limit_up_cnt`、`max_streak_cnt` | **采纳** | `market_history.strength_all`（板块级 pct/net）与 `zt_pool` 现成可算 |
| `seal_amt_max`、`seal_amt_delta` | **待定口径** | 封单金额取收盘快照还是当日峰值、首封/末封时间如何对齐、同一题材取哪只票做代表，三项未定则环比不可比 |
| `broken_board_cnt`、`avg_turnover` | **改造后采纳** | `zt_pool.open_times` 是**单只票当日炸板次数**，不是「板块炸板家数」；写成「涨停池内炸板次数」会被读成家数。`turnover` 同为单票字段，聚合方式需写明（均值/加权/取龙头） |
| `leader_vol_stall`、`leader_ma_break`、`laggard_broken` | **采纳（占位）** | 与 2.3 阻塞点一致：缺个股 OHLCV、成员表仅 5 只。先输出 `数据不足`，不先写规则 |
| 六个三态标签的口径表 | **改造后采纳** | 需补一条：**首日无前值/无基线时必须输出 `数据不足`，不得输出 `否`**。否则上线首日会把全部维度判成「否」，模型读出一个不存在的「全面转弱」 |
| 模型交叉对照、不查组合表 | **采纳** | 与 4.3 一致 |
| `prev_conclusion` 单条 claim | **改造后采纳** | 改为数组：多条判断各带「成立/不成立/待验证」与对应证据 |
| 示例 JSON 结构 | **改造后采纳** | 并入第六节既定的 `data/resonance_shadow/<date>.json`，做字段扩展，**不新建并行目录与并行 schema** |

### 8.3 三处前置依赖（不做完，新闻侧与封单侧只能空转）

1. **新闻同题聚类**：用 `title + excerpt` 相似度合并，产出 `cluster_cnt`；再与前一窗口比对得 `new_cluster_delta`。
2. **信源分级表**：把 `news_pool.source` 映射到 1/2/3 级，作为 `source_tier_max` 的输入。
3. **封单环比取值口径**：定清快照时点、首末封对齐方式、题材代表标的选取规则。

### 8.4 两处与既定原则的冲突（不采纳理由）

- **把语义判断做成关键词计数**（`cooling_claim_hits`、`no_rev_phrase_hits`）：我们已明确不用词表路线约束模型判断，主张给更多参考信息与更好 prompt。原文段落直接进模型输入即可。
- **把监管异动并入「公告降温」标签**（`supervision_alert_cnt` → `ann_cooling`）：与选股层「过去 10 日名单内剔除」的口径冲突，必须单列。

### 8.5 与现有结构的关系

并入第六节三层结构，不新增层：

- 数值层：在既有字段基础上**扩展**，新增 `sector_*`、`limit_up_cnt`、`max_streak_cnt`、`seal_amt_*`、`broken_board_cnt`、`avg_turnover`、`supervision_hits`（单列）
- 判断层：沿用 `resonance_judge` 现有四字段（`resonance/direction/evidence/reason`），模型侧只增加「跨日回检」与「数据不足不得脑补」两条约束
- 落盘：并入 `data/resonance_shadow/<date>.json`

### 8.6 状态

记录在案，**未开工**。待整体通读后与 `RESONANCE_MODEL.md` 5.8（三个介入点）与 5.9（第三方建议索引）一并决定接入顺序，仍排在 **12-25 v3 转正判定之后**。8.3 三件前置依赖可先独立评估工作量，不与转正判定混批。
