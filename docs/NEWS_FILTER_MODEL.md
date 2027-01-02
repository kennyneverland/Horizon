# 新闻筛选评级机制优化 · 工作文档（2026-12-15 建）

> 本文件是该专项的交接入口，汇总第三方评估《Horizon早报新闻筛选评分机制评估_2026-12-11》、12-13 落地、12-12 审计意见与 12-14 首跑验收。
> 材料来源：`docs/TODO_2026-12-14.md` 第三节、`docs/ACCEPT_2026-12-14.md` 第二节、`docs/AUDIT_2026-12-12_tradability_crosscheck.md`、`docs/PROGRESS.md`（12-13 排期二～四、12-12 夜各节、12-12 深夜「次日盘面校验」）、`docs/LESSONS.md` 第四十三～四十八条、用户附件《Horizon早报新闻筛选评分机制评估_2026-12-11(1).docx》。冲突时以更晚、带提交号者为准。
> 附件原文未入库；第三节是原文要点摘录，逐字原文向用户索取。
> 12-17 早报 0 条事件与当日数据存档见附件 `docs/NEWS_FILTER_MODEL_ATTACH_2026-12-17.md`（供 12-18 回验验收评估引用）。

## 一、这个专项在做什么

评估结论一句话：**评分机制本身没坏，坏在评分之后的三个环节——配额、去重、以及一个已经算出来却不用的字段（tradability）。** 九个交易日里 AI 评分从约 570 条内容中稳定筛出 36～102 条过线新闻，筛选器在工作；但过线新闻只有 32%～67% 被采用，一半以上被配额和去重挡在门外；tradability 自 12-04 起就已产出，却既不参与过滤也不落盘。

本专项落地顺序：**先止血（闸门 + 落盘）→ 再校准（配额驱动 + 去重例外）→ 后闭环（次日盘面回验）**。

## 二、机制现状（四层）

| 层 | 实现 | 约束力 |
|---|---|---|
| 评分规则 | 7 个 profile 的 `analysis.md`：0-10 分档位、读者优先级、5 分以下负面清单、「投资者能否定价」设问 | 提示词级，模型可偏离 |
| 输出契约 | JSON 返回 `score` / `reason` / `summary` / `tags` / `evidence` / `tradability`（0 无 A 股供应链、1 间接、2 可直接映射，12-04 起产出；契约在 `src/ai/prompting/analysis.py:36` 公共提示词，对所有 profile 生效） | 结构化，字段必有 |
| 过滤与配比 | `processing.profile_settings` 的 threshold（按 profile 各不同）→ 组内去重 → 跨组去重 → 均衡配比 → backlog 补位 | 代码级，强制执行 |
| tradability 闸门（12-13 新增） | `src/processing/tradability.py`：`tradability=0` 时分数封顶 `CAP=4.0`（低于所有板块阈值）；白名单 `GATED_PROFILES` 只列五个板块 | 代码级；开关 `processing.tradability_gate` 默认开 |

12-11 反推的当日阈值：财经要闻 6.0、中国股市 5.7、其他科技 7.0、AI 硬件 7.0、AI 应用 6.0。五个板块五把尺子、rubric 是统一 0-10 分档。阈值以实际运行配置为准（`src/setup/wizard.py` 里的 7.0 是模板值，不是运行值）。

## 三、第三方评估原文要点（2026-12-11，基于 12-02～12-11 九个交易日）

### 3.1 九日漏斗

口径：「AI 分析条数 → 过线条数 → 最终呈现条数」。

| 日期 | 抓取 | 分析 | 过线 | 过线率 | 财经要闻 | 中国股市 | AI 硬件 | 呈现 |
|---|---|---|---|---|---|---|---|---|
| 12-02 | 607 | 591 | 102 | 17.3% | 7/8 | 10/10 | 5/5 | 33 |
| 12-03 | 602 | 589 | 89 | 15.1% | 8/8 | 10/10 | 5/5 | 33 |
| 12-04 | 600 | 578 | 98 | 17.0% | 8/8 | 10/10 | 5/5 | 33 |
| 12-05 | 595 | 566 | 59 | 10.4% | 5/8 | 9/10 | 4/5 | 29 |
| 12-07 | 472 | 460 | 36 | 7.8% | 5/8 | 8/10 | 1/5 | 24 |
| 12-08 | 569 | 549 | 56 | 10.2% | 8/8 | 10/10 | 4/5 | 33 |
| 12-09 | 613 | 594 | 55 | 9.3% | 8/8 | 7/10 | 5/5 | 33 |
| 12-10 | 603 | 578 | 69 | 11.9% | 4/8 | 10/10 | 5/5 | 30 |
| 12-11 | 610 | 588 | 68 | 11.6% | 5/8 | 9/10 | 5/5 | 32 |

两个要点：过线率从 17% 掉到 7.8%～11.9%，发生在 12-04 契约变更之后；财经要闻九天内五天填不满（12-10 只出 4 条，当天 finance-news 过线 27 条为全期最高），候选充足却填不满，问题不在评分。

### 3.2 六个缺陷

| 编号 | 缺陷 | 证据 |
|---|---|---|
| P0-1 | tradability 算出来了但没用 | 12-04 起产出，过滤只看 score，`news_pool` 不落它 |
| P0-2 | 评分规则被模型违反且无拦截 | 戴安娜王妃「复仇裙」拍卖 6.0 进财经要闻；本田任命新 CEO 7.0 进其他科技动态；瑞银下调东亚银行目标价 6.7 进中国股市 |
| P1-1 | 阈值固定，分数分布却在漂 | 过线数 36～102 摆动（极差 2.8 倍）；财经要闻 ≥7 分条目 12-10 有 15 条、12-11 只剩 5 条 |
| P1-2 | 去重把多角度报道并成一条 | 12-11 跨组去重删 18 条剩 40 条，中央经济工作会议 4 条不同角度并成 1 条，财经要闻 8 掉到 5 |
| P1-3 | 12-04 契约变更没做基线对比 | 改 13 个文件 +118/-35 行，同时改 7 个 analysis.md、输出契约、开盘异动时点；12-05 起过线数腰斩，无法区分原因 |
| P2-1 | 定向抓取（美股异动）召回没有账 | 连续三天「8 个检索词、召回 40、过窗口 40、最终 16」，60% 丢弃无原因 |
| P2-2 | 配额刚性，无弹性调剂 | 12-07 全市场过线 36 条、AI 硬件 1/61 过线，backlog 一次未触发 |

### 3.3 六条优化建议

| 优先级 | 动作 | 做法 | 预期 |
|---|---|---|---|
| 1 | tradability 升为硬闸门 | tradability=0 分数封顶 4.0；落盘补 evidence、tradability、tags | 三类反例当天即被拦 |
| 2 | 落盘补全字段 | `news_pool` item 增加 evidence / tradability / tags / matched_theme | 每次淘汰都能复盘 |
| 3 | 阈值改为配额驱动 | 按当日各 profile 分数分布取第 N 名作阈值，N = 配额 × 2.5，下限不低于 5.0 | 过线数稳定在配额 2-3 倍 |
| 4 | 去重规则加例外 | 同一事件保留最多 2 条不同角度，不跨板块合并；重大政策类不参与跨组去重 | 财经要闻不再从 8 掉到 4-5 |
| 5 | 规则执行做代码校验 | 「券商评级 / 高管变动 / 组织调整」类打标后强制降分 | 消除规则被违反 |
| 6 | 建立回灌闭环 | 入选新闻次日对应题材异动匹配率按周统计；连续两周低于基线触发复核 | 评分是否预测了盘面有数可依 |

报告第六节「需要先定的一件事」：第 3 条属行为变更，按项目约定要先有基线再上——先做第 1、2 条（只加闸门、只加落盘，不改选择逻辑），跑满一周积累基线，第 3、4 条再上。并强调：**评分机制与「股票题材与新闻共振判断模块」是两条链，评估口径必须分开**（新闻板块看「值不值得读者看」，共振模块看「能不能落到题材上」）；tradability 落盘后两边都能用。

## 四、逐条处置与现状（截至 2026-12-18）

| 评估条目 | 处置 | 状态 |
|---|---|---|
| 建议 1 tradability 硬闸门 | 12-13 排期二落地 `src/processing/tradability.py`；12-13 排期四改白名单；12-17 晚收窄为仅 `china-market` | **已做**，12-14 首跑生效（G=328）；12-18 第四态 `G=11` |
| 建议 2 落盘补全字段 | `news_pool` 每条加 `tradability` / `evidence` / `tags`；`analysis_log` 每行加 `tradability` / `evidence`；另加影子双记 `score` / `score_gated` / `gated` | **已做**；`matched_theme` 未单列（`themes` 已有） |
| 建议 3 阈值改配额驱动 | 未做 | **暂缓到 12-25**：12-14～12-18 基线周三条判据未全过；12-25 复盘时参照系用 `score` 重算旧规则 |
| 建议 4 去重加多角度例外 | 12-18 晚已落地：`deduplication.py` 的 `keep_extra` + `orchestrator.py::merge_topic_duplicates`，同事件最多保留 2 个不同角度、跨板块不互并 | **已做**，12-21 起生效 |
| 建议 5 券商评级/高管变动强制降分 | 12-18 晚已把券商评级复述写入 rubric 负面清单（共享与各板块 `analysis.md`） | **部分做**：未上强制降分/关键词黑名单；12-21 起生效 |
| 建议 6 建立回灌闭环 | 次日盘面硬校验已搭：`src/processing/theme_next_day.py` + `scripts/check_theme_next_day.py`（12-12 深夜） | **已搭**，12-14 起有被拦样本；12-18 已完成一周汇总（样本小只记录不下结论） |
| P2-1 美股异动召回无账 | 已查清：不是常量，是天花板（`RESULTS_PER_QUERY=5`、`MOVER_MAX_PER_QUERY=2`，8 个词 → 40 / 16）；日志补触顶标注与算式 | **已解释**；独立召回率/题材落位率指标仍未做 |
| P2-2 配额刚性 | 与建议 3 同批；产品意图：**宁可空着，也不塞落不到标的的新闻** | 未做 |
| P1-1 阈值固定 | 与建议 3 同批 | 未做 |
| P1-2 去重合并 | 与建议 4 同批 | **已做**（12-18 晚，12-21 起生效） |
| P1-3 契约变更无基线对比 | 12-13 起以影子双记补基线：`analysis_log` 每行并排 `score` / `score_gated` / `gated` | **已补**（事后基线，不能替代事前对照） |

## 五、12-13 落地细节（可核对）

- `src/processing/tradability.py`：`CAP = 4.0`；`GATED_PROFILES = (finance-news, china-market, tech-news, ai-hardware, ai-app)`；`capped_score(score, tradability)` 只在 `tradability == 0` 时封顶，缺字段（`None`）按原分走；`gated(analysis, enabled, profile_id)` 先问 `applies_to(profile_id)`；开关 `processing.tradability_gate` 默认开，置 false 回到「只记录、不拦截」。
- **三处同一口径**：判定 `orchestrator.passes_profile_filter` 用封顶后的分比阈值；补位 `digest_rules` 的 below 池排除被闸门拦下的条目；埋点 `analysis_log` 的 `passed` 也用封顶后的分。
- 闸门必须在进入去重（`filter_items_with_cross_group_dedup`）之前生效，已写进代码注释。
- 缺失告警：`tradability` 全缺失时报「闸门未生效」，部分缺失只报条数。
- 汇总行每次运行常印（G=0 也印）：「过线 N，落题材 M，其中 rumor 过线 K，tradability 拦掉 G」，并带「其中原分≥8 的 H 条、落题材的 T 条」；2026-12-31 起行末并列 `G=… / H=… / T=…`，缺失行带应判板块分母与全样本条数（当前仅中国股市应判；12-30 为 30/112，12-31 为 39/112，提交 `ae4b0b40`）。
- 交叉校验对照行：被拦 ≥3 条时并排印「被拦 G 条里落题材 T 条（T/G），整体 M/N」。
- 白名单内板块阈值不高于封顶值时，每次运行单独印一行「闸门对 X 无效」。
- `evidence=rumor` 只记录不拦截，一周后看占比决定是否加封顶。
- 测试：`tests/test_tradability_gate.py`（十余条：纯函数、判定、开关、补位排除、两处落盘、交叉校验四条、低阈值告警）、`tests/test_us_movers_log.py`。

## 六、埋点字段与回验口径（交接关键）

### 6.1 `data/analysis/<date>.jsonl`（analysis_log）每行

原有 11 键：`date` `id` `passed` `penalty` `profile` `score` `source` `themes` `threshold` `title` `url`。
12-12 下午起新增：`tradability` `evidence` `gated` `score_gated`（`ffda1de`、`54444be`）。

- `score` = 闸门关掉时会用的分（原始分）；`score_gated` = 判定实际用的分；`gated` = 是否被拦；`passed` 用封顶后的分。
- `themes` = `ThemeIndex.match(matching_text(item))` 词法匹配 + `conduction_filter`，纯代码、不调模型（`analysis_log._theme_matcher()`）。
- `tradability` = 模型在分析阶段给的 0/1/2，是模型判断。

### 6.2 三数 G / H / T 的定义与读法

- **G** = 当天被闸门拦掉的条数；**H** = 被拦条目中原始分 `score ≥ 8` 的条数；**T** = 被拦条目中落上题材表（`themes` 非空）的条数。
- T 是「代码侧题材匹配」与「模型侧 tradability」的**分歧数**，不是误杀证据（来源独立、语义不独立：`conduction_filter` 与 tradability 都在回答「能不能落到 A 股」）。12-12 整体挂题材基线 86/564 = 15%，只作并排对照，只报不判。
- H 是待查清单，不是误杀证据（美联储加息给 9 分判 0 都合理）；要看 H 里有没有明确 A 股主体的条目。
- 两端退化提示（仅信号失效判断，要求 G ≥ 3）：T = G（匹配器把一切都挂上题材，信号无区分力）、T = 0（题材表与被拦集合无交集，信号空转）。
- 「落题材比例超过 20% 自动告警」已于 12-12 撤回（`8ead5a2`），改为只报数，效果阈值等一周 T 的分布再定；「疑似误杀」措辞已删（`7676f79`），测试断言文本不含「误杀」二字。

### 6.3 次日盘面硬校验（真正的独立校验）

- 模块：`src/processing/theme_next_day.py`；入口 `python scripts/check_theme_next_day.py --from-analysis 20261214 --next 2026-12-15 --dump`（被闸门拦掉且挂了题材的条目）；`--themes 量子科技,旅游 --next ...`；`--from-history 2026-12-10 --next 2026-12-11` 自测。
- 口径：**成员固定在前一日取定**（前一日与次日用同一天解析出的成员取交集）；名字解析只做精确三层（`ths` → `pool` → `unresolved`），不做包含匹配；取不到标 `absent` 不参与判定，不补 0。
- 三档：`amplified`（次日池内涨停 ≥ 2 家且比前一日多）、`flat`（有成员但没放大）、`absent`（取不到成员或 `tier=suspended`，不参与）。
- 限制：池内命中数不是全市场涨停数，只能同题材跨日比、或与当日全市场涨停总数比；首条样本仅 2-3 条不下结论。
- 已知缺口（待补映射走 `scripts/build_ths_members.py`）：回退题材池的有芯片、食品饮料、数字经济、算力、通信、脑机接口、商业航天、美容护理、智能电网、酿酒、零售；完全取不到的有华为概念（含华为昇腾）、虚拟人、金融概念(资产管理)、海峡两岸、光通信、烟草制品、核电、农业(水产品)、农业、医药、热力、文化传媒(影视院线)、人工智能(DeepSeek)。其中「芯片」最值得先补（池 295 只 vs 同花顺 941 只）。

## 七、12-14 首跑验收（`docs/ACCEPT_2026-12-14.md` 第二节）

| 项 | 实测 | 判定 |
|---|---|---|
| 闸门四字段 | `data/analysis/20261214.jsonl` 488 行，`tradability`/`gated`/`score_gated`/`evidence` 四键各 488 次 | 通过 |
| tradability 非空 | 488/488 = 100% | 通过 |
| 被拦条数 G | gated=true **328** 条 | 通过 |
| 降级日志 | 无「tradability 全部缺失」 | 通过 |
| 交叉校验三数 | **G=328，H=0**（原分≥8 的 0 条），**T=23**（落题材 23 条） | 已记，只报不判 |
| 板块填充率 | 财经要闻 **5**（≥5/8 通过）；中国股市 8、AI 硬件 4、AI 应用 3、其他科技 2；合计 22 条 | 通过（22 < 上限 33，观察项） |
| rumor 占比 | 过线 31 条中 rumor 1 条 = **3.2%** < 5% | 通过 |
| 首跑快照 | 488 条 → 过线 31，落题材 76；tradability 拦 328（原分≥8 的 0、落题材 23） | 已记 |

## 八、待验收判据与时点（12-14～12-18 基线周 + 之后）

| 时点 | 事项 | 判据 |
|---|---|---|
| 每日早报（12-14～12-18） | 闸门基线周 | 记 G / H / T、各板块填充率、rumor 条数与占比；看被拦条目的 profile 分布与原始分分布（出现 9 分被拦单独看） |
| 12-15 起 | 次日盘面硬校验 | 12-14 被拦条目（G=328）次日题材是否放大；首条样本仅 2-3 条不下结论，**12-18 收盘后一周汇总**，看被拦最多的前 5 条；被拦 ≥3 条时并排印「被拦挂题材率」与「整体挂题材率」 |
| 12-18 收盘后 | 基线周三条判据 | ① 财经要闻填充率 **≥5/8**；② 交叉校验只报 G/H/T 与两端退化（不设效果阈值）；③ rumor 过线占比 **<5%**（N ÷ 当日过线总数）。三条全过才可上配额驱动；参照系用 `score` 重算「旧规则会选出什么」 |
| 12-18 | 「券商评级 / 高管变动」类观察满一周 | 若仍稳定进正文，优先强化 rubric 负面清单，不上关键词黑名单 |
| 基线周之后 | 未做三条 | 配额驱动暂缓到 12-25（届时按三条判据与 `score` 对照复盘）；去重多角度例外与五类噪声 rubric 已于 12-18 晚执行（12-21 起生效）；券商评级/高管变动降分（与闸门重叠，仍有漏网再补） |
| 12-22 已定夺 | 早报遗留 | strength 三档标注：不做（字段全空、不参与任何统计/呈现，需模型标注 + 人工抽检，无当前收益）；行业口径条目占比：已测（12-10～12-22 共 9 期晚报共振块 68 条：概念 39、行业 16、未标注 13，行业占已标注 29.1%）；P1-12：已定稿并落地（统计行与推送的 N 改用「分析后」数，四数写入 morning_history.counts，自 12-23 早报起）。详见 `docs/TODO_2026-12-22.md` 末节 |
| 12-27 已落地 | 优化 1+2（用户拍板立即落地） | 同事件去重前置（`event_key` 折叠）+ 去重后回填；财经要闻补源（RSS 42→45、google_news 42→44），阈值/配额不动。提交 `ad030385`，自 12-28 早报起生效；回放与改动见 `docs/PROGRESS.md` 12-27 节 | 12-28 早报首验，12-28～01-02 观察，2027-01-02 回验并同轮做配额驱动判定；目标财经填充 ≥5/8 但不放宽阈值，同事件重复占比下降且噪声率不升（对照 12.6%） |

> 12-17 早报因 `tradability` 加严提示词与国内源清空落到 0 条；当日漏斗、G/H/T、过线与高分被拦明细见附件 `docs/NEWS_FILTER_MODEL_ATTACH_2026-12-17.md`。12-18 验收按「宽口径修复首日」与 12-14/15 对照，不与 12-16/17 严格口径直接同比。
> 12-17 手动重跑（skip_push）结果：分析 591、过线 10、入报 9；`tradability_strict` 已落盘，但 `tradability=0` 仍 539/591，宽口径未恢复；页面保留重跑版，`data/analysis`、`news_pool`、`opening` 已还原为 `c3e35f6` 上午原始快照。详见附件第九节；第三态完整数据见独立附录 `docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md`。
> 12-17 晚按用户要求做 12-18 第四态调整：共享提示词完全移除 `tradability` 规则与字段，仅 `profiles/china-market/analysis.md` 保留有限 tradability 判断（未点名公司的题材/产业链映射可判 1，完全落不到中国股市才判 0）；`GATED_PROFILES` 只保留 `china-market`，其他板块不做这项判断也不拦截；`tradability_strict` 不再要求模型产出。12-18 验收按四状态对照（12-15 前旧状态、12-15～12-17 严格状态、12-17 重跑状态、12-18 新状态），详见附件第十节。
> 12-18 验收除数量判据外，还须并排比对四状态的新闻内容输出优劣（入选价值、漏报/误杀、噪声/误放、板块结构、可读性）；口径与记录表见 `docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md` 第八节 8.1，不能只看入报条数或过线数。
> 12-18 边界样本逐条复盘见 `docs/AUDIT_2026-12-18_news_filter_content.md`：12-18 入报 33 条中保留 21、可留 6、噪声 6；被拦 11 条均低分合理，`H=0`；中国股市 28/108 条缺 `tradability`，列为 12-21 观察项；配额驱动仍暂不上。
> 12-18 晚用户确认后已执行两项：五类噪声写入 rubric 负面清单（不上关键词黑名单）；去重改为「同一事件最多保留 2 个不同角度」（`deduplication.py` 的 `keep_extra` + `merge_topic_duplicates`），重大政策同规则、默认一事件一条，跨板块（profile）不互并。配额驱动继续暂缓到 12-25；`tradability` 维持仅中国股市。自 12-21 早报起生效。

## 九、边界与明确不做

- 不用关键词黑名单约束新闻筛选（先强化 rubric 负面清单）。
- 宁可空着，也不塞落不到标的的新闻；板块从 5/8 掉到 3/8 时不许为填满放宽阈值或补位——那是闸门要挡的东西；若财经要闻稳定下滑，问题在候选池质量，该动信源结构。
- 阈值未动：`C_RESONANCE=0.1`、`C_WATCH=0.05`、`M_FLOOR=8`、`N_MAX_FOR_C=150`（属共振四项，与本专项无关但同属不动项）。
- 观察性改造只落盘不参与决策；新规则留回退开关（`processing.tradability_gate`）。
- 12-14 已发页面不回改。
- 评分机制与共振判断是两条链，评估口径分开。
- 12-11 评估原文未入库，见本文件开头说明。

## 十、相关文档与代码位置

| 文档 / 文件 | 用途 |
|---|---|
| `docs/TODO_2026-12-14.md` 第三节 | 专项二待办与观察项（现行） |
| `docs/ACCEPT_2026-12-14.md` 第二节 | 12-14 首跑验收数据 |
| `docs/AUDIT_2026-12-12_tradability_crosscheck.md` | tradability 交叉校验独立性审计意见与逐条处置 |
| `docs/PROGRESS.md` 12-13 排期二～四、12-12 夜各节、12-12 深夜次日盘面校验 | 落地细节与过程 |
| `docs/LESSONS.md` 第四十三～四十八条 | 该轮沉淀的教训 |
| `docs/FIX_2026-12-10_pm_feedback.md` | 前序：`classify_news` 类型闸门 |
| `docs/FIX_2026-12-11_news_recall_watch.md` | 前序：新闻召回补口、观察档透出与回验 |
| `src/processing/tradability.py` | 闸门：`CAP`、`GATED_PROFILES`、`capped_score`、`gated` |
| `src/processing/analysis_log.py` | 埋点：`_theme_matcher()`、G/H/T、两端退化提示、对照行 |
| `src/processing/theme_next_day.py`、`scripts/check_theme_next_day.py` | 次日盘面硬校验 |
| `tests/test_tradability_gate.py`、`tests/test_us_movers_log.py` | 本专项测试 |
| `docs/NEWS_FILTER_MODEL_ATTACH_2026-12-17.md` | 附件：12-17 早报 0 条事件与数据存档（供 12-18 回验验收） |
| `docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md` | 附录：12-17 第二份早报（第三态）状态、漏斗、过线与入报明细、两字段交叉及 12-18 验收用法 |
| `docs/AUDIT_2026-12-18_news_filter_content.md` | 12-18 边界样本逐条复盘：33 条入报、11 条被拦、四状态 H/T 与 12-17 重跑 9 条；含优化建议、12-21 续看与第九节「已执行」 |
| `src/ai/prompting/analysis.py`、`profiles/*/analysis.md` | 共享低优先句与各板块 rubric 负面清单（12-18 晚补五类噪声） |
| `src/ai/prompting/deduplication.py`、`src/orchestrator.py::merge_topic_duplicates` | 同事件去重提示词与合并逻辑（`keep_extra` 最多保留 1 个第二角度） |
| `tests/test_news_filter_rubric_1218.py`、`tests/test_topic_dedup.py` | 五类噪声条目与去重多角度例外测试 |
| `src/processing/digest_rules.py::_collapse_same_event`、`_event_key_of` | 同事件去重前置折叠与事件键规范化（12-27 优化 1） |
| `tests/test_event_dedup_1227.py` | 优化 1+2 测试（9 项：事件键规范化、跨/同板块折叠、前置让位、补位跳同键、跨板块回填、prompt 契约、配置供给） |
| `data/config.github.json` | 财经要闻信源（12-27 优化 2：RSS 45 条、google_news 44 条） |

## 十一、附件

| 附件 | 内容 | 用途 |
|---|---|---|
| `docs/NEWS_FILTER_MODEL_ATTACH_2026-12-17.md` | 12-17 早报 0 条事件时间线、12-14～12-17 漏斗与 G/H/T 对照、12-17 过线 5 条与高分被拦 5 条明细、日志摘录、12-18 回验使用说明 | 12-18 回验验收评估参考；主文档第八节判据的当日数据依据 |
| `docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md` | 12-17 第二份早报（第三态）状态定义、漏斗总表、分板块与 tradability 交叉、10 条过线/9 条入报明细、高分被拦代表条目、12-18 验收用法 | 四状态对照的第三态样本；供 12-18 验收评估下一步方向 |

## 十二、12-18 复盘结论与后续（12-18 晚）

### 1. 埋点数据是否足够

- 够做机制诊断和内容抽检，不够做稳定统计结论。
- `data/analysis` 已有 16 个交易日（12-01～12-18）共 9,075 条评分埋点；12-14 起带 `tradability / gated / score_gated / evidence` 的 5 个交易日共 2,811 条。
- 12-18 第四态：分析 588、过线 75、最终入报 33；`G=11、H=0、T=2`，rumor 过线 `1/75=1.33%`。
- `data/news_pool` 有 10 天数据；12-15～12-18 的 `excerpt` 覆盖率约 95%～96%，12-18 的 33 条入报可按 id 关联到摘要。
- 三个缺口必须标注：12-15 早报实际入报清单未存档（只有过线 52 条）；12-17 第三态重跑原始数据在提交 `bf5054b`，主分支 `20261217.jsonl` 是上午 579 行严格态快照，`morning_history` 9 条重跑清单中 5 条无法匹配当日 `news_pool`；第四态只有 12-18 一天，严格态实际输出只有 12-16 的 5 条和 12-17 上午的 0 条。
- 因此：查「闸门拦了什么、内容有没有误放/误杀」已经够；定阈值、上配额、判断第四态长期更优还不够。

### 2. 是否做正式复盘与优化

- 可以做一轮正式复盘，但优化限于低风险项；四状态（12-15 旧宽口径、12-16/12-17 上午严格态、12-17 重跑第三态、12-18 第四态）按数量漏斗与附录 8.1 七个内容维度并排比对。
- 12-18 第四态闸门收窄有效：其他四板块恢复（财经 31、中国股市 15、其他科技 9、AI 硬件 8、AI 应用 12 条过线，最终入报 7/10/6/5/5）；被拦 11 条均在中国股市，`H=0`，无 8 分以上误杀。
- 内容噪声仍存在：12-18 入报 33 条中仍有 Kindbody、Congress found a guy…、Lovable vibe-code、香港 MPF、小摩三花评级等低价值或券商评级稿。
- 去重样本：12-15 Oracle、OpenAI 同题多篇过线；12-17 重跑 3 条地产债融资同题，最终只留 1 条。

### 3. 本轮已执行与暂缓

- 已执行：五类噪声写入 rubric 负面清单（不上关键词黑名单）；去重改为「同一事件最多保留 2 个不同角度」（`deduplication.py` 的 `keep_extra` + `orchestrator.py::merge_topic_duplicates`），重大政策同规则、默认一事件一条、跨板块（profile）不互并；新增 `tests/test_news_filter_rubric_1218.py` 与 `tests/test_topic_dedup.py` 4 条用例。自 12-21 早报起生效，12-18 已发页面与落盘数据不回改。
- 维持：`tradability` 仅中国股市保留，继续观察 12-21 之后表现。
- 暂缓：配额驱动继续暂缓到 12-25；12-16/17 严格态已使基线周「三条全过」不成立，且第四态仅一天，先积累到 12-25 或 2027-01-02 双周复盘窗口再定。

### 4. 是否调用新闻阅读、股票分析技能

- 不做全量逐条评估。本轮 `news_pool` 已存标题和摘要，95% 以上有 `excerpt`，12-18 的 33 条全部可读；仅摘要缺失、标题歧义或需判断全文语气的少数条目定向取原文。全量 588 条调用成本高，也不改变筛选结论。
- 不用股票分析技能：评分机制评的是「当时这条新闻值不值得读者看、能否传导到 A 股」，不是「个股后来涨没涨、基本面好不好」；调用会引入事后行情与当前基本面，造成前视偏差。次日盘面验证已有 `theme_next_day` 数据。
- 真正逐条评估的是边界样本：12-18 的 33 条入报、四状态代表性噪声/漏报、H/T 高分被拦、12-17 重跑 9 条，约几十到百条；模型直接读标题和 `excerpt` 即可，必要时定向抓原文。

详细逐条记录见 `docs/AUDIT_2026-12-18_news_filter_content.md`。



## 十三、12-27 落地优化 1+2（同事件去重前置 + 财经要闻补源）

- 触发：12-21～24 财经要闻填充率 4/8、4/8、2/8、3/8，12-25 复盘结论为「供给不足 + 同事件重复占位」；用户 12-27 拍板先落地优化 1+2，优化 3、4 下一期。
- 历史回放（12-18～12-25，标题 token 粗聚事件，仅作方向判断）：12-21～23 财经过线 6/7/6＜8（供给不足）；12-24 过线 22 条、同事件集中、入报 3 条；12-25 过线 14 条、入报 5 条。完整表见 `docs/PROGRESS.md` 12-27 节。
- 改动（提交 `ad030385`，自 12-28 早报起生效）：
  1. 分析输出新增 `event_key` 并落盘埋点；去重 prompt 每行带 `Event:` 且同键必并；选满前按事件键折叠（跨板块留最高分主稿，同板块最多 1 主 + 1 角度）。
  2. AI 去重并走的同事件条目不再回填；被 trim 的不同事件条目留在候选池可回填；跨板块去重后回填空出名额；补位跳过已选事件键。
  3. 财经要闻补源：RSS 42→45（国家统计局、东方财富、中新网财经）、google_news 42→44（两条 zh-CN 政策/宏观数据查询）；阈值、配额、外溢上限未动。
- 验收：12-28 早报首验；12-28～01-02 五个交易日观察窗（财经入报/过线条数、同事件重复占比、噪声率对照 12.6%、G/H/T、rumor 占比）；2027-01-02 回验并同轮做配额驱动判定。
- 12-27 补充（用户要求财经要闻尽可能补国外源，不只加国内源）：`data/config.github.json` 财经要闻新增 4 条国外 RSS（CNBC Economy、Economist Finance、FT Markets、Federal Reserve Press）与 4 条英文 google_news 查询（美联储利率、美国通胀/就业/GDP、美股科技七巨头财报与资本开支、日韩台亚股），并把已有 SCMP Business 同时供给财经要闻；RSS 45→49、google_news 44→48。阈值、配额未动。
- 12-27 核实「国外源权重大于国内源」现状：代码里只有一条整份早报层面的规则 `src/processing/source_cap.py::_trim_by_domestic_balance`（最终入报里国内源条目数须少于国外源条目数，否则从国内贡献最多的发布方逐条裁掉、空位由其他条目补；`foreign==0` 时不裁），**没有按板块分别设权重或比例**；各板块的国外源优势来自信源配置——除中国股市外，财经要闻、其他科技行业动态、AI 硬件与算力、AI 应用与智能体四个板块的国外信源数都多于国内信源（新增后财经要闻 RSS 18 外/3 内、google_news 11 外/5 内），中国股市是唯一国内源为主的板块。
- 12-27 补充（回放留痕）：AI 去重原始输出与同事件折叠落盘到 `data/dedup_trace/<YYYYMMDD>.json`（`src/processing/dedup_trace.py::write_dedup_trace`，在 `orchestrator.merge_topic_duplicates` 的普通/跨板块两次调用与 `digest_rules._collapse_same_event` 中写入）。每趟 pass 记输入条目摘要（id、title、profile、score、event_key、source）、模型原始返回 `raw_response`、解析结果 `parsed`、`kept_ids`、`dropped_ids` 及被并走条目明细；解析失败/AI 失败也记 `note`。同一天多次调用按 `passes` 追加；写失败只打 WARNING 不拖垮出报。`daily-summary.yml` 归档路径已加 `data/dedup_trace`（带存在性判断）；测试隔离在临时目录（`tests/conftest.py::isolate_dedup_trace`），新增 `tests/test_dedup_trace_1227.py` 3 项。


## 十四、每日噪声审计与每周复核（2027-01-02 拍板，只记录不改筛选）

- **背景**：12-18 入报噪声 6/33=18.2%、12-21～24 噪声 12/95=12.6%（现行基线）、12-31 人工补算 3/33=9.09%；人工抽检不能连续，故做成每日脚本 + 每周复核两层。
- **每日自动**：`scripts/news_noise_audit.py` 由 `daily-summary.yml` 的 `Audit news noise` 步骤在早报落盘 `data/morning_history/<date>.json` 之后、`Commit daily archives` 之前运行（主路径 09:02 触发、兜底 10:20，正常约 09:30–10:00 完成），结果落盘 `data/news_audit/<date>.json` 并随 archives 提交。字段沿用 12-31 那份（date/source/sample/judged_by/rubric/counts/noise_rate_pct/keep_rate_pct/maybe_rate_pct/generated_at/items），新增 `sample.judged`、`model`、`alert`、`attribution`。
- **口径**：三档同 12-18；分批 ≤12 条/批、`max_tokens=4096`，`finish_reason=length` 或解析失败对半拆批到单条，网络/HTTP 异常不拆批记错误（LESSONS 第七十七条）；未判条目 verdict 留空、计入 `counts.未判`，噪声率分母＝已判条数（全部未判时为 null），不补 0；已有非模型底稿（`judged_by` 不以 `model` 开头，如 12-31 人工版）默认不覆盖（`--force` 才覆盖）。
- **告警**：`alert.level=red` 当且仅当 单日噪声 ≥5 条 或 5 日滚动均值 >12.6%；日志打 `[RED] news audit: …` 与 `::warning::news_noise_alert`，不阻断出报；5 日窗口＝最近 5 个交易日（`market_calendar.is_session` 过滤，休市日档案不进窗口）的噪声率均值，当日用内存值，`noise_rate_pct` 为空的日占窗口但不参与均值。
- **归因草稿**：模型把噪声条目归入类别（优先五类：组织调整/生活人物、海外招聘、泛工具发布、香港本地金融、券商评级复述；可自拟短名）并给 1–3 条只改 rubric 措辞/示例的建议；`attribution.generated_by=model|unavailable|none`，模型不可用时留空不补写；只落盘，不自动上线。
- **校准**：`--calibrate` 回放 12-18（`docs/AUDIT_2026-12-18_news_filter_content.md` 第三节表格 33 条）与 12-21～24（`data/review/news_content_audit_1221_1224.json` 95 条），写 `data/news_audit/calibration.json`（三档一致率、噪声二分类一致率、噪声召回/精确、混淆矩阵、失配清单）。每日步骤带 `--auto-calibrate`：`calibration.json` 不存在时首跑自动做一次，存在则跳过。一致率只作基线记录，不设硬门槛。
- **每周复核（助手）**：每周日 20:00 北京时间（2027-01-02 经用户提议由原拟每周一 16:30 调整；周末无早报晚报，无任务冲突）。读上一自然周（周一至周五）的交易日审计档案 + 同日 `data/analysis` G/H/T、rumor 过线占比、早报板块填充率；出周复核记录与最小改动建议，经用户确认后在下一期验证（周日确认的改动最早赶周一早报，来不及则顺延至下一期）；上一自然周整周休市无档案则本次不做、顺延至下一周日；记录追加进本文件与 `docs/PROGRESS.md`。
- **边界**：不改评分/阈值/配额/提示词，不上关键词黑名单，不自动下线新闻；本机无 `DASHSCOPE_API_KEY`，校准与首跑在 GitHub Actions（有该 Secret）完成。
- **生效与验收**：自 2027-01-04（下一交易日）早报起生效。验收：① `data/news_audit/2027-01-04.json` 生成，`sample.reported` 等于当日入报条数、`counts` 四档合计等于 reported；② 日志出现 `news audit: 2027-01-04 入报 … 噪声率 …；5 日滚动 …；告警 …`；③ 首次运行同时生成 `data/news_audit/calibration.json`（两份底稿的一致率与失配清单）；④ 12-31 人工底稿未被覆盖；⑤ 01-03（周日）20:00 做基线复核（样本仅 12-31 人工底稿 1 天）、01-10（周日）20:00 做第一次正式周复核（覆盖 01-04～01-08 五个交易日）并记入本文件。

- **周复核清单（2027-01-02 用户提议并入，追加）**：把本专项内所有需要定期复核的事项并入每周日 20:00 一次复核，形成「每周一次整体优化」；每日脚本仍只落盘 + 告警 + 归因草稿，不改筛选。周复核逐项：① 噪声（5 个交易日噪声率三档、未判数、告警状态、归因草稿）；② 板块填充（财经要闻 ≥5/8 等五板块入报）；③ G/H/T 与 rumor 过线占比 <5%（含两端退化提示与 H 待查清单）；④ `tradability` 缺失率（应判 china-market 分母）；⑤ 同题重复与去重效果（`data/dedup_trace` 的 topic_dedup、event_key 折叠与去重后回填）；⑥ `score` 旧规则对照（用 `data/analysis` 的 `score` 复算旧规则会选出什么，与现规则入报并排）；⑦ 次日盘面硬校验/回灌闭环（`theme_next_day` 被拦挂题材率 vs 整体；入选新闻次日对应题材异动匹配率按周统计，连续两周低于基线触发复核）；⑧ 配额驱动持续观察（三条判据逐周看，不出现放宽阈值补位；未上之前每周照核三条判据）；⑨ 已生效改动效果回验（五类噪声 rubric 券商评级/高管变动入报数、去重多角度例外第二角度触发数、优化 3/4 生效后的效果）。输出：周复核记录（分项：指标、上周值、基线、判定、是否需动）+ 0–3 条最小改动建议，经用户确认后在下一期验证（周日确认的最早赶周一早报），记录追加进本文件与 `docs/PROGRESS.md`。边界：共振 v3 转正（enr+z）、三态 theme_verify、共振边缘带、推荐票回验等属其他专项/链路，评估口径分开，不并入；01-04 到期的优化 1+2 五日回验与配额驱动判定仍按 01-04 清单当天做，不等周日。

- **周复核数据自动落盘（2027-01-02 追加，用户提议「能加入就加入」）**：每日审计步骤额外落盘 `day_metrics` 字段（同一次运行内只读已落盘文件现算，不调模型、不改筛选）：板块填充（`morning_history` 按 profile 计数与配额、财经是否 ≥5/8）、G/H/T 与两端退化提示（`gated=true` 条数 G、其中 `score>=8` 的 H 清单、有题材的 T；G≥3 且 T=0 或 T=G 记 `degenerate`）、rumor 过线占比（`passed=true` 中 `evidence=rumor` 占比，判据 <5%）、`tradability` 缺失率（应判 `china-market` 分母）、同题去重（`dedup_trace` 同板块/跨板块剔除数、`event_collapse` 折叠数、`keep_extra` 第二角度触发数）、`score` 旧规则对照（`score>=threshold` 条数与现过线条数、旧过线但被拦条数、分 profile 计数）；缺文件对应项留 null 不补 0。周汇总用 `python scripts/news_noise_audit.py --week <周日日期>`：取截至该日最近 5 个交易日（`market_calendar.is_session`），读 `data/news_audit/<date>.json` 的 `day_metrics`（旧档案或人工底稿无该字段时从 `data/morning_history`、`data/analysis`、`data/dedup_trace` 现算，只读不写回，逐日记 `day_metrics_source=audit_file|recomputed`），并读 `data/theme_next_day/<date>.json` 的隔日回验 `themes`/`distribution`，写 `data/news_audit/weekly_<最后交易日>.json`（`days[]` + `summary{noise,fill,gate,rumor,tradability_missing,dedup,score_compare,theme_next_day}` + `missing[]`），日志打 `news audit: 周汇总 …`。对应周复核清单：①–⑧ 项的数据全部取自该档案与周汇总，周日复核不再手工回填或取数；⑨「已生效改动效果回验」与 0–3 条最小改动建议仍由助手人工判断给出。每日步骤调用不变（仍为 `--date … --auto-calibrate`），`--week` 由助手在周日 20:00 复核开始时执行一次。基线产物：`data/news_audit/weekly_2026-12-31.json`（12-25～12-31 五个交易日；噪声 3/33=9.09%、告警红 0 天、财经填充达标 5/5 天、G/H/T 49/0/1、rumor 1/254=0.39%、`tradability` 缺失 142/545=26.06%、旧规则过线 243 / 现 254、缺项见 `missing[]`）。

## 十五、阶段审计（2026-12-16～2027-01-01）与优化建议方案衔接：优化计划 v2（2027-01-02，只追加）

- **依据**：《新闻筛选阶段审计报告_2026-12-16至2027-01-01》（13 期早报 323 条、逐条复核 6 期 161 条）与《新闻筛选模块优化建议方案_2027-01-02》（审计方：库库）；两份文档在用户处，本节只记要点与计划调整，原文不改。
- **审计结论**：数量已恢复（12-29 起连续 4 期 33 条；满编 11 期日均 28.09 条），问题在结构——① 噪声集中在 AI应用与智能体 22.2%（6/27）与其他科技动态 21.4%（6/28），财经要闻 10.7%（3/28）、中国股市 7.8%（4/51）、AI硬件与算力 7.4%（2/27），逐条复核整体 13.0%（21/161）、保留率 72.7%；② 热点背后驱动涨跌的新闻没被识别或补足——网络安全 13 期入报 8/323 条（2.5%），12-21 池内仅 3 条板块拉升/涨停潮走势复述（3.0 分正确拦下）无驱动稿，12-29、12-31 有银行网安预算、AI 安全支出、攻击事件等驱动稿，但部分以券商研报形式被压到 4.7–5.0（分析池 68 条命中仅 5 条过线）；③ 根因：分析阶段没有前日晚报热点上下文（`FocusWindow` 只用于选股/题材），且「不参考晚报」把「晚报主导」与「利用晚报已确认的盘面事实」一起排除了。
- **用户 2027-01-02 口径确认（写入 rubric 与 KPI 的边界）**：板块涨跌属于市场走势复述，不是读者要的新闻——板块拉升、涨停潮、收评、异动快讯、ETF 推介、指数涨跌保持 3-4 低分，**不为热点加分**；读者要的是驱动涨跌动能的新闻，定义为政策/预算、订单/中标、业绩、数据公布、公司公告、海外映射、价格/供需变化、攻击事件、技术路线等；券商评级/目标价复述仍压分，含新增产业数据（预算增速、资本开支、订单、价格）的研报要点可 5-7 分并要求标源；热点日池内无驱动稿时优先补源，不降低门槛；KPI 看驱动新闻条数，走势复述稿入报视为失败。
- **建议一（P0）前日晚报热点上下文**：新增落盘 `data/morning_context/<date>.json`（字段 theme、line、streak、limit_up、pct、net、focus_bucket、source_date、is_confirmed；输入 `data/focus_themes/<前日>.json`、`data/market_history/<前日>.json` 的 lines/strength_all/board_flow/lhb、可选 `data/theme_next_day`；只取市场确认热点——满足「连续≥2 日或涨停≥5 家或涨幅/主力净额前 10」之一，不取晚报主观推荐，每项带来源字段可回读）。注入位置：分析阶段 user prompt 附「前日晚报市场确认热点清单」，不改 system prompt 硬规则；`profiles/china-market/analysis.md` 增加「热点题材驱动新闻」5-7 分档；单条加分上限 +2、最终不超过 7 分（独立达 8 分以上不受限）；同一热点每日最多 2 条入报（软上限）；用 `theme_verify_brief.dedup_against_brief` 标题指纹剔除晚报当晚已引用的新闻；连续 3 日未兑现（次日板块/涨停回落）的热点降权或移除；分析输出新增 `hot_theme_match` / `hot_boost` / `hot_reason` 三字段供周复核抽查；开关 `FOCUS_CONTEXT=off|shadow|on` 可按日回滚。**先影子 5 个交易日**（只记录命中与拟加分、不改入报），达标后转 on。验收 KPI：热点日至少 1 条驱动新闻、驱动新闻入报数较 13 期 8 条（2.5%）上升、走势复述稿入报数为 0 或可解释、整体噪声率不高于 12.6% 基线且两高噪声板块不升、财经填充 ≥5/8、G/H/T 不恶化、rumor <5%。
- **建议二（P1，与优化 3 合并）分板块质量治理**：优化 3（三类噪声负面清单）与建议二合并，优先治理 AI应用与智能体、其他科技动态——把海外低传导、评论/观点、泛低价值产品（含海外招聘、高管变动、单一创业公司融资）三类噪声写入共享与这两个板块 rubric 负面清单并配 3–5 条近期实例，不上关键词黑名单；财经要闻保留现有五类负面清单，中国股市继续观察 ST/保壳与券商评级复述，AI硬件保持。验收：两板块周噪声率降至 ≤12.6%、整体 ≤10%、保留率不降、不出现为降噪声漏掉国内大模型/算力/应用商业化稿。
- **建议三（P2）分板块填充与供给诊断**：每周按板块统计「分析数 → 过线数 → 去重后 → 入报」，区分供给不足、同题集中、配额/溢出问题，先诊断后补源/去重，不调阈值；01-04 回验同轮起逐板块诊断——AI应用满编期 4.18/5、4 天 <5（12-21 3、12-28 1、12-29 3、12-31 4），其他科技 12-21 0 条、12-28 2 条，中国股市 12-24 仅 4 条、12-30 仅 6 条；配额驱动仍按 01-04 三条判据（财经填充 ≥5/8、G/H/T、rumor <5%）决定，不提前上。
- **建议四（P2）周复核度量增强**：每日 `day_metrics` 与 `weekly_<最后交易日>.json` 增分板块字段（分板块入报数、过线数、噪声率（有审计时）、高分（≥8）数、挂题材率）与热点覆盖字段（前日晚报确认热点数、次日早报热点新增催化条数、纯盘面复述条数、热点相关被拦高分（≥8）条数）；周复核输出仍为分项记录 + 0–3 条最小改动建议，经用户确认后下一期验证，不新增并行流程。
- **排期（与既有计划衔接）**：2027-01-04 不改既有判定（优化 1+2 五日回验、三条判据判定配额驱动、定优化 3/4 开工时点），回验时附分板块填充与驱动新闻覆盖基线（网络安全案例）；优化 3 开工即与建议二合并；优化 4 按原计划；01-04 后 5 个交易日建议一先 shadow、周日 20:00 复核对比，达标后转 on；每周日 20:00 整体周复核 9 项新增分板块与热点覆盖两项读数。
- **风险与边界**：晚报主导风险用护栏（只作上下文、只对驱动新闻加分、单热点每日 ≤2 条、晚报已引新闻剔除、连续 3 日未兑现降权、开关可回滚）约束，热点相关噪声率升或走势复述稿入报即关开关回滚；不引用晚报结论作证据、不因「晚报说它强」给分；样本 13 期/6 期逐条、网络安全为单案例，先影子 5 期再转正；不改阈值/配额/关键词黑名单、不自动下线新闻、不回改已发页面；任何 rubric 改动经用户确认后下一期生效。
- **待用户确认三项（方案第九节，未确认前不生效）**：① 是否同意优化 1+2 五日回验后以 shadow 模式先上「前日晚报热点上下文」5 个交易日；② 是否同意把「热点题材新增催化」写入 china-market rubric（5-7 分档、单条 +2 上限）及「同一热点每日最多 2 条」软上限；③ 是否同意优化 3 与建议二合并、优先处理 AI应用/其他科技三类噪声。影子只记录不改筛选，三项均属口径/规则改动，按既定原则待用户点头后再排实施。

- **v2 落地（2027-01-02 用户拍板直接动手）**：用户意见——①「能不能直接动手」按**直接落地**（不先影子，开关 `FOCUS_CONTEXT` 默认 `on`，保留 `off|shadow|on` 可按日回滚）；②③同意。已实现（代码）：新增 `src/processing/morning_context.py`（`prev_session`、`build`、`ensure`、`prompt_block`、`is_cited`、`mode` 默认 `on`）落盘 `data/morning_context/<date>.json`（只取市场确认热点：主线连续≥2 日或涨停≥5 家或涨幅前 10 或主力净额前 10，带 `confirm_reasons`、`focus_bucket`、`source_date`、`cited_news`）；`src/orchestrator.py` 的 `analyze_items` 分析前 `ensure(今天)` 并把上下文传给 `ContentAnalyzer`；`src/ai/analyzer.py` 仅在上下文非空时把「前日晚报市场确认热点清单」追加到 user prompt 末尾、并给 system 输出契约加 `hot_theme_match`/`hot_boost`/`hot_reason`；`src/models.py` 的 `ContentAnalysis` 增这三个字段（`hot_boost` 0–2）；`src/processing/analysis_log.py` 的 `data/analysis` 行增这三个字段；`daily-summary.yml` 的 `$paths` 增 `data/morning_context`。rubric：`profiles/china-market/analysis.md` 增「热点题材驱动新闻」5-7 分档、单条 +2、最终 ≤7（独立 ≥8 不受限）、走势复述与评级复述不因热点加分、研报含新增产业数据可 5-7 并标源；共享 `ANALYSIS_RULES` 与 `profiles/ai-app/analysis.md`、`profiles/tech-news/analysis.md` 增三类噪声负面清单（海外低传导、评论/观点/预测、泛低价值产品，合并优化 3＝建议二）。真实数据核对（2026-12-31 → 2027-01-04）：确认热点仅「数字经济」（主线连续 7 日、涨停 31 家、涨幅 3.59%），机器人概念、金属锌未确认；`data/morning_context/2027-01-04.json` 已生成作基线。新增 `tests/test_morning_context_0102.py` 5 条。**尚未上**：同一热点每日最多 2 条软上限（属入报选择层，需改闸门/选择逻辑）、连续 3 日未兑现降权（需接 `theme_next_day` 逐日回验）、建议三供给诊断与建议四分板块/热点覆盖周复核字段（`day_metrics` 待加）。自 2027-01-04 早报起生效；本机未调模型，模型侧效果在 Actions 验证。

- **v2 收尾（2027-01-02 夜，四项补齐）**：① 同一热点每日最多 2 条软上限落到入报选择层：`src/processing/digest_rules.py` 新增 `HOT_THEME_CAP=2` 与 `cap_by_hot_theme`，在 `apply_digest_with_rules` 的 `cap_by_subject` 之后执行，只统计 `hot_theme_match` 非空条目（不改分），同热点超限时从候选池按分数次选补位，日志 `Hot-theme cap 2: dropped …`；② 连续 3 日未兑现降权：`src/processing/morning_context.py` 新增 `DEMOTE_MISS_DAYS=3` 与 `_missed_streak`（前日焦点题材、次日 `strength_all` 涨幅 ≤0 记 1 日，连续 3 个交易日即 `is_confirmed=False` 并写 `demote_reason="连续 N 日未兑现（次日回落）"`，每个确认主题写 `missed_streak`）；③ 建议三分板块供给诊断：`scripts/news_noise_audit.py` 的 `collect_day_metrics` 增 `by_profile`（每板块 analyzed/passed/gated/themed/high/themed_pct，即分析→过线→被闸门拦→挂题材→≥8），`--week` 的 `summary.by_profile` 跨日累加，先诊断不调阈值；④ 建议四周复核字段：`day_metrics` 增 `hot`（rows/hot_match/hot_boosted/hot_passed，读 `data/morning_context/<date>.json` 补 `confirmed_themes`，来源记 `sources.morning_context`），周汇总 `summary.hot`（days/confirmed_themes_total/hot_match_total/hot_boosted_total/hot_passed_total）；`data/morning_context/2027-01-04.json` 按新逻辑重生成（数字经济 `missed_streak=0`）。新增 `tests/test_hot_cap_and_metrics_0102.py` 3 条，与 `test_morning_context_0102.py`、`test_news_audit_week_0102.py`、`test_news_noise_audit_0102.py` 及 digest 相关回归全过。本轮未纳入：分板块噪声率（需审计档案按 profile 拆分）与「纯盘面复述条数」（需先定判定口径）。自 2027-01-04 早报起生效。

- **周复核清单⑩：优化建议方案 v2 已落地项的周观察（2027-01-02 用户要求加入，追加）**：本轮按审计方建议落地的全部改动（建议一前日晚报热点上下文、建议二/优化 3 三类噪声负面清单、同热点每日 ≤2 条软上限、连续 3 日未兑现降权、建议三分板块供给诊断、建议四分板块/热点覆盖字段）自 2027-01-04 早报起生效，自 01-10（周日）20:00 第一次正式周复核起（覆盖 01-04～01-08 五个交易日）逐周观察；01-03 基线复核只记基线、不评。逐项：⑩-1 **热点驱动覆盖与质量**——读 `day_metrics.hot` 与周汇总 `summary.hot`（确认热点数 confirmed_themes、命中 hot_match、加分 hot_boosted、命中且过线 hot_passed），结合 `data/analysis` 的 `hot_reason` 抽查 `hot_boost` 加分是否都有新增事实催化（政策/预算、订单/中标、业绩、数据公布、公司公告、海外映射、价格/供需变化、攻击事件、技术路线），热点日应至少 1 条驱动新闻入报；纯盘面复述稿（板块拉升、涨停潮、收评、异动快讯、ETF 推介、指数涨跌）入报数应为 0 或逐条可解释；热点相关被拦高分（≥8）条数列出待查。⑩-2 **同热点 ≤2 条软上限执行**——早报日志 `Hot-theme cap 2: dropped …` 的触发天数、被挤出条数与是否挤掉高分驱动稿（误伤），以及是否影响其他板块名额。⑩-3 **连续 3 日未兑现降权**——读 `data/morning_context/<date>.json` 的 `missed_streak` 与被降权主题（`demote_reason`），看是否误杀后续又走强的持续热点、是否长期零触发；连续多周误杀或零触发则复核口径（次日涨幅 ≤0、连续 3 个交易日）。⑩-4 **热点相关噪声率**——按 `data/news_audit/<date>.json` 条目（带 profile）与 `hot_theme_match` 交叉统计热点命中条目的噪声率，对照整体基线 12.6%；热点相关噪声率上升或走势复述稿入报即按回滚条件处理（`FOCUS_CONTEXT=off`，记录原因并复盘）。⑩-5 **分板块供给诊断**——读 `day_metrics.by_profile` 与周汇总 `summary.by_profile`（analyzed/passed/gated/themed/high/themed_pct，即分析→过线→被闸门拦→挂题材→≥8），逐板块判断是供给不足、同题集中、闸门误拦还是配额/溢出问题，重点看 AI应用与智能体、其他科技动态两板块填充；先诊断后补源/去重，不调阈值、不放宽门槛。⑩-6 **分板块噪声率与三类噪声负面清单效果**——按审计档案 items 的 profile 汇总各板块噪声率（items 已带 profile，由助手现算、不改脚本），重点看 AI应用与智能体、其他科技动态是否降到 ≤12.6%、整体 ≤10%、保留率不降；抽查是否出现为降噪声漏掉国内大模型/算力/应用商业化稿。⑩-7 **回滚与调参判定**——满足任一即提回滚或调口径建议：热点相关噪声率上升、走势复述稿入报、整体噪声率高于 12.6% 或两高噪声板块不降、板块填充/G-H-T/rumor 恶化；调整经用户确认后在下一期验证，不自动上线。数据来源：⑩-1/2/3/5 取 `--week` 周汇总与 `data/morning_context`、早报日志；⑩-4/6 由助手读审计档案 items 现算；⑩-7 人工判断。输出并入周复核记录第⑩项（指标、上周值、基线、判定、是否需动）。

- **审计修复（2027-01-02 夜，针对《新闻筛选开发修改结果审计_2027-01-02》）**：逐项修复——① 主力净额字段：`morning_context.build` 兼容 `main_force_net`/`net` 与 list/dict，12-31 机器人概念 net=112.66 亿、排概念第 8 已确认，`data/morning_context/2027-01-04.json` 重生成（确认热点：数字经济、机器人概念；数字经济 missed_streak=0）；② 同热点软上限：`_hot_theme_of` 只统计 `hot_boost>0` 的驱动稿，`cap_by_hot_theme` 自身补位守板块配额，`apply_digest_with_rules` 补位循环跳过已达上限热点条目，`shadow` 不改选择；③ 晚报已引新闻剔除：根因是 `scripts/focus_themes._cited_news` 读 `title` 而 catalysts 条目字段是 `text`（连续 19 期为 0），已改读 `title/text/content`（历史档案不回改，下一次晚报落盘起恢复）；`morning_context.filter_cited` 接入 `orchestrator.analyze_items`（`on` 分析前剔除并打日志，`shadow` 只记拟剔除数）；④ `shadow` 语义：`on` 注入并改分/改选择，`shadow` 注入仅留痕不改分不改选择，`off` 不注入；⑤ `hot_boost` 代码落分：`apply_hot_boost` 单条 +2 上限、最终 ≤7（独立 ≥8 不受限），仅 `on` 生效；⑥ 三类噪声补 3–5 条近期实例（共享规则与 AI应用/其他科技 rubric，实例取自 12-21～12-31 审计噪声）；⑦ 连续 3 日未兑现口径补涨停家数回落（`lines.today` 下降），主题不在 `strength_all` 时用涨停家数判断；⑧ 建议三补「去重后」「入报」两环节与分板块噪声率（`by_profile` 增 `deduped`/`reported`/`noise_judged`/`noise`/`noise_rate_pct`），建议四补 `hot_reported`、`hot_reported_noboost`（纯盘面复述口径＝入报命中热点但 `hot_boost<=0`）、`gated_high`/`gated_high_items`（热点相关被拦 ≥8）；⑨ ⑩-4 数据缺口：`morning_history` 落 `hot_theme_match`/`hot_boost`/`hot_reason`，审计 `collect_sample`/`build_items` 带 hot 字段（旧档案按 id/标题从 `data/analysis` 补齐）；周汇总 `summary.by_profile` 增累计与噪声率，`summary.hot` 增 `hot_reported_total`/`hot_reported_noboost_total`/`gated_high_total`。测试：新增 `tests/test_audit_fixes_0102.py` 3 条，扩展 `test_morning_context_0102.py`/`test_hot_cap_and_metrics_0102.py`，定向 80 条全过。自 2027-01-04 早报起生效。
## 2027-01-02 复核 6 项残留修复（《新闻筛选开发修改结果复核_2027-01-02》）
- ① `shadow` 严格只留痕：`morning_context.focus_prompt` 仅 `on` 注入 prompt，`shadow` 不注入、不改分、不改筛选（此前 `shadow` 仍注入带热点评分口径的 prompt，模型分数可能被影响）。
- ② `apply_hot_boost` 校验热点名属于当日 `confirmed` 白名单（分析器传入），模型写错或幻觉的热点清空 `hot_theme_match`/`hot_boost`/`hot_boost_applied`，不加分也不占软上限名额。
- ③ 评分口径统一：`score` 为基础分（模型按本板块口径自评、不含热点加分），`hot_boost` 是模型申报加分额（0-2），程序按上限 +2、最终 ≤7 落分（基础分 ≥8 不加分）；prompt 与 china-market rubric 去掉「可评 5-7 分」改为「填基础分、不要自行把热点加分计入 score」；新增 `hot_boost_applied` 记录实际加分差（如 6.5+2 实际 +0.5）。
- ④ 补生成 `data/focus_themes/2026-12-31.json` 的 `cited_news` 8 条（来源 `data/ai_trace/2026-12-31.json` 的 `model_input.catalysts`，即当晚晚报实际拿到的 catalysts）；`focus_themes` 的 title 取正文开头【】内标题（无【】退回全文），便于标题指纹匹配；`data/morning_context/2027-01-04.json` 已重生成（`confirmed`=数字经济、机器人概念，`cited_news` 8 条），01-04 早报起剔除生效。
- ⑤ 纯盘面复述单列字段：`ContentAnalysis.market_recap`（模型输出契约与共享规则新增，纯盘面复盘/板块拉升/涨停潮/收评/ETF 推介/券商评级复述等无新增事实填 true），`morning_history` 落该字段；`day_metrics.hot` 增 `recap_reported`/`recap_judged`（旧档案缺字段时 judged=0）与 `hot_boosted_applied`，周汇总 `summary.hot` 增 `recap_reported_total`/`recap_judged_total`/`hot_boosted_applied_total`；`hot_reported_noboost` 保留为代理指标不再当作纯盘面复述。
- ⑥ `apply_digest_with_rules` 在 `cap_by_subject`/`cap_by_hot_theme` 之后按新 `selected` 重算分组计数，后续补位循环按新计数判断组容量，不再沿用 `base_balance` 旧计数。
- 测试：新增 `tests/test_review_fixes_0102.py` 6 条，扩展相关定向套件 182 条全过；版本表同步。
## 2027-01-02 再核查 2 项修复（《新闻筛选开发修改结果再核查_2027-01-02》）
- ① `analysis_log` 行补写 `hot_boost_applied` 与 `market_recap`（此前 `data/analysis` 行只有 `hot_theme_match`/`hot_boost`/`hot_reason`，导致审计 `hot_boosted_applied` 按 rows 统计恒为 0，也查不到实际加分差与纯盘面复述标记）。
- ② `apply_hot_boost` 清空非 confirmed 热点时一并清空 `hot_reason`，不再出现「命中为空但理由仍有内容」。
- 测试：`tests/test_review_fixes_0102.py` 增 `test_analysis_log_writes_applied_and_recap_then_audit_counts` 并补 `hot_reason` 清空断言；定向 71 条全过。自 2027-01-04 早报落盘起生效。
