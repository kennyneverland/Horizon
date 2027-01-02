# 未结待验收与待办总表（截至 2026-12-21 夜）

> 用途：把 12-20 及之后的待验收、待办集中在一页，避免只翻各日 TODO。时点冲突以更晚、带提交号的记录为准；本表只汇总，不替代专项文档。题材管理优化专项（⑧、#13/#14、theme_keywords、美股映射、回看三项指标等）由协同团队负责，见 `docs/THEME_OPS_MODEL.md` 与 `docs/THEME_OPS_COLLAB.md` 第七节，本表不列。

## 一、时点总表

| 时点 | 类型 | 事项 | 依据/入口 | 验收或备注 |
|---|---|---|---|---|
| 12-20（日） | 预备 | 12-21 验收清单与新闻筛选四态对照表准备（无早晚报） | 本表、`docs/NEWS_FILTER_MODEL.md` 第八、十二节 | 12-21 早报前备好逐条对照表：12-18 晚报 21 条、12-18 早报审计项、新闻筛选三项观察；不改代码、不动阈值 |
| 12-21（一）早报 | 验收 | 12-18 早报审计已改代码项实测 | `docs/TODO_2026-12-17.md` 第三十节、`docs/AUDIT_2026-12-18_morning_quality.md` | 盘面回执、配额补位、要闻去 tone、主体原因二分、首板校正、英文标题等；12-21 早报已验收（见 TODO 第七节）：英文标题未达标、Kaifa 同 URL 双条、300308 未命名，转 12-22 |
| 12-21（一）早报 | 验收 | 方向类提示词约束是否需加硬校验 | `docs/TODO_2026-12-17.md` 第三十节 B | 看真实输出后再定，不先加硬校验；12-21 已记 9/19 条无方向映射、日本芯片条方向错位 |
| 12-21（一）早报 | 验收 | 新闻筛选两项修复生效与覆盖观察（五类噪声入 rubric 负面清单、去重「同一事件最多保留 2 个不同角度」） | `docs/NEWS_FILTER_MODEL.md` 第十二节、`docs/TODO_2026-12-17.md` 第二十八节 | 五类噪声（券商评级/高管变动等）是否下降、同题合并是否保留第二角度、`tradability` 缺失率（12-18 中国股市 28/108）；与 12-18 第四态并排比对，不只看入报条数；12-21 已记：五类噪声 0/19、第二角度未触发、tradability 33/98=33.7% |
| 12-21（一）晚报 | 验收 | 12-18 晚报审计 21 条修复生效（12-19 已全部落地，f526cc5、a951eb7、063d163、4b8217a、b18f8de 等） | `docs/TODO_2026-12-18.md` 第一、三、八、九、十节、`docs/AUDIT_2026-12-18_evening_quality.md` | 12-18 页面不回改；逐条对照：回检方向词、模板「整体结论 1 + 每条观察点/风险各 1」、兑现计数取主线追踪口径、非涨停不写晋级/溢价、成交额字段照抄页头、小结合计等于推荐数、主线强度只列在榜主线、概念段 3 日净额缺说明、全角半角归一、补涨重合并入主线、行业池来源标记、英文标题译中文、领涨股与板块净额分列、资金榜五类剔除 ；**12-21 验收：19 项过 12、未过 7（第 4/8/10/11/13/15/16 条），转 12-22 晚报回看，见 TODO_2026-12-21 7.4** |
| 12-21（一）晚报 | 验收 | 昨日回验模型输入补个股当日行情 | `docs/PRIOR_REVIEW_MODEL.md` 第七、九节、`docs/TODO_2026-12-18.md` 第 3/19 条 | `data/prior_review/2026-12-21.json` 的 `input.items[].stock_today[].pct` 不再全空；`limit_up` 以行情字段为准；通过/拒绝条数与页面回验段一致；失败时页面仍出确定性文案 |
| 12-21（一）晚报 | 验收 | 领涨股涨幅兜底实际命中与留痕 | `docs/API_FALLBACKS.md`、`docs/TODO_2026-12-17.md` 第二十七节 | 若同花顺失败，看 `leader_pct_source=eastmoney/tencent` 与 `fallback_errors` |
| 12-21（一）晚报 | 验收 | 观察点门槛夹取、端侧AI 合成行 | `docs/TODO_2026-12-18.md` 第 9 条、`docs/TODO_2026-12-17.md` 第二十六节 | 门槛按今日成交额 ±10% 夹取；端侧AI 若回主线合成行正常 |
| 12-22（二） | 开发 | 新闻筛选三项未排期事项定夺：strength 三档标注、行业口径条目占比、P1-12 候选数 613 vs 594 对账 | `docs/NEWS_FILTER_MODEL.md` 第八节、`docs/TODO_2026-12-22.md` 末节 | 已办：strength 不做；行业口径占比已测（9 期共振块 68 条：概念 39、行业 16、未标注 13，行业占已标注 29.1%）；P1-12 统计行与推送的 N 改用「分析后」数并写入 morning_history.counts，自 12-23 早报起生效 |
| 12-22（二） | 开发 | 排查全量 pytest 偶发失败 `tests/test_mcp_run_store.py::test_list_runs_returns_desc_order` | 本表持续观察 | 已办：根因为时间戳并列时按目录遍历顺序，list_runs 并列时再按 created_at、run_id 降序；测试改为显式时间戳并加并列用例 |
| 12-22（二）早报 | 验收 | `tradability` 缺失率复核（12-21 新增观察项）；12-21 三项修复生效首验 | `docs/TODO_2026-12-22.md` 第一节、`docs/TODO_2026-12-21.md` 第七节 | 对比 12-18 28/108（25.9%）与 12-21 33/98（33.7%）；连续 3 日观察（12-22～24），仍 >30% 再查模型输出波动或提示词；同轮首验同 URL 去重、纯代码补公司名、英文原文括号；12-22 已验：中国股市缺 25/129=19.4%，闸门 G=12/H=0/T=1，rumor 过线占比 12-23 补记 1/47=2.13%（<5% 通过）；12-23、12-24 继续观察 |
| 12-22（二）早报 | 验收 | 早盘观察（承接昨日晚报）首验：09:45 口径 / 09:50 取数、强度前 5、条件检验 | `docs/TODO_2026-12-22.md` 末节、`docs/TODO_2026-12-21.md` 第八节 | 核 09:45 快照 concepts 完整、无 `gnzjl page short`；信创等净额有值；新晋 3 席按评分取；前 5 与 09:45 盘面对照；收盘回填命中/空转/漏报；12-22 已验通过（首验+收盘回填：命中3/空转2/漏报4）；同日拍板取消新晋 3 席上限与榜外涨停数补源，自 12-23 早报起生效 |
| 12-22（二）晚报 | 修复 | 12-21 晚报验收 3 个内容问题回看：兑现计数 8≠7、海南条件「未提供涨停家数」措辞、不重复计与兑现 6 个冲突 | `docs/TODO_2026-12-22.md` 12-21 晚报验收记录 | 已发 12-21 页面不回改；12-22 晚报核对小结合计等于推荐数、条件检验表述与页面事实一致、不重复计不再与兑现清单冲突；12-22 已回看：2 项通过、1 项同型未复现 |
| 12-22（二） | 待拍板 | 早盘观察两项口径：新晋 3 席是否放宽；榜外板块涨停数缺失封顶「中」是否补源 | `docs/TODO_2026-12-21.md` 第八节发现 3/4 | 12-21 回验：7 分信创排新晋第 4 落选、6 分机器人凭承接进前 5；MLOps 等涨幅前 8 因榜外缺涨停数只给「中」；12-22 已拍板并落地（`b279d2c8`）：新晋取消 3 席上限；榜外涨停数用 09:45 涨停池∩同花顺概念成员表补源，自 12-23 早报起生效 |
| 12-23（三）早报 | 验证 | 12-23 起生效项首次验证：P1-12 统计行 N 用「分析后」数且 `morning_history.counts` 四数齐全；早盘新晋取消 3 席上限 + 榜外涨停数补源；英文标题不再括注原文 | `docs/TODO_2026-12-22.md` 末节 | 统计行 N 与 `counts.analyzed` 一致；新晋按评分取前 5（同分承接在前）；标题无英文原文括注 |
| 12-23（三）晚报 | 验证 | 12-23 起生效项首次验证：P1-6 断档行「（第三方信源口径）」；P1-7 三块不筛/不去重；P1-1 炸板率分项口径、P1-2 分位措辞、P1-3 成交额方向词、P1-5 外盘方向词、P2-2 尾盘Δ缺值「—」、P2-3 资金榜标题加「5日」；外溢票归属与同票一行 | `docs/TODO_2026-12-22.md` 相关节 | 逐条对照页面；已发 12-22 页面不回改 |
| 12-23（三）起 | 验证 | theme-pool 请求预算计数器：日志出现「请求预算：lianban 当日 n/40」、Build theme pool 不再 exit 1、仓库出现 `data/request_budget.json` | `docs/THEME_OPS_MODEL.md` 请求预算计数器节、`docs/THEME_OPS_COLLAB.md` 12-22 补记 | 下一次 theme-pool 定时运行后核（12-22 23:50 或 12-23 22:00）；本机看不到 Actions 日志时看仓库是否出现计数文件 |
| 12-23（三）早报 | 验证 | 早盘强度审计 P0/P0-3/P2 落盘首验：`data/opening/<date>.json` 的 `concepts.all` 367 行全量（含 `lu_source`=block_top/members/missing 与 `built_at`）、`sealed_open_rows` 逐只带 `concepts`；Q6 缺失与 0 家区分（`lu_source=missing`）；`data/opening/20261223_strength.json` 评分明细（因子分/总分/档位/排名/tag）与 `homogeneity` 同质度段 | `docs/TODO_2026-12-22.md` 早盘强度审计处置节、P0-3+P2 落盘节 | 367 行齐全、每行有来源；随机抽 5 只封板股概念归属与 iFinD 一致；页面前 5 每项数字可在明细逐项对应；同质度段含 pairs/max_overlap/high_overlap_pairs/missing |
| 12-24（四） | 开发 | 已办（12-23，自 12-24 早报起生效）：P0-1 补行——`_full_concepts` 末尾补 top 20 中不在 gnzjl 概念表的概念（12-23 缺 3/20：低空经济、数字经济、芯片概念，回放 361→364 行）；早盘强度审计 P1 收盘对照文件（09:45 封板股收盘留存率、前 5 命中收盘主线）+ 回验统计表（滚动 5 期）；P0-3 评分明细与 P2 同质度已于 12-23 凌晨落盘（`data/opening/YYYYMMDD_strength.json`，自 12-23 早报起生效） | 审计报告第六节 P1；`docs/TODO_2026-12-22.md` P0-3+P2 落盘节 | 12-22 回放应得 21→4（19.0%）、主线命中 1/5；统计表滚动 5 期后再谈 Q2/产业链簇/分位分档 |
| 12-24（四） | 开发 | Q3 两个涨幅口径统一（block_top vs gnzjl）、Q4 时点文案改为「09:50 读数（涨停按 09:45 封板截断）」 | 审计报告 Q3/Q4；待 P0 快照先跑一期后改，避免与落盘同批归因不清 | 页面单一涨幅口径并注明时点；自 12-25 早报起生效 |
| 回验满 5 期后（约 12-29～12-30） | 拍板 | Q2 承接保底 2 席或分两栏（与「新晋取消 3 席上限」冲突）；建议 2 产业链簇（重叠率 >50%）合并每簇限 1 席；建议 4 近 20 日分位替代绝对值分档；建议 5 封板质量因子（减分项） | 审计报告第五节建议 2/3/4/5；`docs/TODO_2026-12-22.md` 异议 1～3 | 样本 ≥5 期回验统计后再定；单期不改阈值；未拍板前维持现状 |
| 12-24（四） | 开发 | 新闻筛选复盘数据准备：导出 12-01～12-24 埋点与四态漏斗（12-15 旧宽口径、12-16/17 严格态、12-17 重跑第三态、12-18 及 12-21 起第四态）、次日盘面硬校验（被拦最多前 5 条、被拦挂题材率 vs 整体挂题材率）、`score` 旧规则重算清单 | `docs/NEWS_FILTER_MODEL.md` 第八、十二节、`docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md` 8.1 | 12-25 复盘直接可用；只做汇总与对照，不改阈值、不上配额驱动 |
| 12-25（五） | 复盘 | 新闻筛选配额驱动复盘：三条判据（① 财经要闻填充率 ≥5/8；② 交叉校验只报 G/H/T 与两端退化；③ rumor 过线占比 <5%）+ `score` 对照 + 附录 8.1 七个内容维度并排比对 | `docs/NEWS_FILTER_MODEL.md` 第八、十二节 | 样本够（12-18 起第四态积累约 5 个交易日）则给出是否上配额驱动的结论与依据；样本不足则写明原因延至 2027-01-02 双周窗口，不放宽阈值、不凑数 |
| 12-25（五） | 验收 | 共振 v3 转正判定：跑 `scripts/replay_ths_members.py` 出命中/误报/漏报三张表（含 v3 口径），对照三条判据逐条给数字——① v3 判 resonance 天数 ≥15 且覆盖 ≥3 个概念；② v2 判 resonance 而 v3 判 none 比例 ≤20%；③ v3 判 resonance 样本 5 个交易日内 m 未跌破当日 m 的 50% 比例 ≥60% | `docs/RESONANCE_MODEL.md` 第六节 | 三条同时满足才切，缺一条继续影子；满足则单独一次提交切 `streaks`（可回滚），切换后首个交易日核页面档位与 `theme_streak` 一致；v2 漏报补位样本单列统计不参与门槛 |
| 12-25（五） | 验收 | 共振参数综合回顾（`C_RESONANCE=0.1`、`C_WATCH=0.05`、`M_FLOOR=8`、`N_MAX_FOR_C=150`） | `docs/RESONANCE_MODEL.md` 第五、七节 | 与 v3 判定同轮但分开留痕；不叠加模型层变量，便于归因 |
| 12-25（五） | 验收 | 蓄势/主线低位补涨选股口径回验 | `docs/TODO_2026-12-17.md` 第八节 | 12-18～12-24 样本；两项分开统计不混算 |
| 12-25（五）早报/晚报 | 验收 | 12-24 验收问题修复生效首验：关联个股日线/09:45/主力净额回填；Q3 涨幅口径与 Q4「09:50 读数（涨停按 09:45 封板截断）」；蓄势过滤后补位；signal 缺主语兜底；缩量日「放量修复」改「缩量修复」；量比 501、海外 502、换诗轮换 | `docs/TODO_2026-12-24.md` | 指标不再大面积「—」；蓄势不再整档为空；页面无「则…」开头 signal；缩量日不出现「放量修复」；`data/stock_flow/<日期>.json` 已生成且次日早报净额命中；**12-24 夜核实：提交清单原缺 data/stock_flow，已补（`c9186f99`）；12-24 晚报已跑完，最早 12-25 晚报生成、12-28 早报（周一）读取验命中** |
| 12-26（六） | 开发 | 共振模型层候选 ① 边缘带复核（v3 判定出结果后启动）：观察模式落盘 `data/resonance_shadow/<date>.json`（字段 date、concept、C、m、N、threshold_verdict、model_verdict、model_reason），不改阈值、不改档位，只记录「阈值判否 vs 模型判升级」分歧，攒满 10 个交易日再定是否转拦截（转拦截须留开关可回退） | `docs/RESONANCE_MODEL.md` 5.8 | ② 召回语义化、③ 8 个名额分配按顺序逐项上线、独立回验，③ 最后做（见第三节） |
| 12-26（六） | 开发 | **已办（12-24 晚，`b8bbe0d9`）：第 14 项 theme_aliases 补写方（原逾期自 12-24，单独一轮）**：给 `data/theme_aliases.json` 补写方（只收有据可查的别名：人工显式条目 + 成员表反推，不做自动同义合并）；不与共振/新闻筛选同日 | `docs/THEME_OPS_COLLAB.md` 12-24 行、`docs/THEME_OPS_MODEL.md` #14 | 写方落盘，读方一致；与第 13 项同段候选归一链路，单独提交便于归因 |
| 12-26（六） | 开发 | CI 失败通知；`backfill.py`（D+1/D+3/D+10 宽表）+ `verify_watchlist.py` 接 workflow；「资金承载」标注上版式；三态判据定线（按 3–5 天均值） | `docs/THEME_OPS_MODEL.md` 2026-12-19 下一步计划 #7/#8/#10/#14、`docs/ROADMAP_AND_OPS.md` | workflow 失败有通知；回填与校验入 workflow；版式变更自下一期生效；定线有数据依据 |
| 12-26（六） | 开发 | 共振 5.9 四阶段整合同期启动前置：iFinD 取 `theme_pool` 成员 60 日线缓存并落盘；缓存到位后再做 `is_laggard_broken` | `docs/RESONANCE_MODEL.md` 5.9、`docs/OPEN_ITEMS.md` 长期待办 | 缓存覆盖 `theme_pool` 成员；未到位前不做 `is_laggard_broken`；量比/上影线/板块内涨跌分布随后再算 |
| 12-27（日） | 运维 | 落盘容量月检（`data/size_log.jsonl` 与阈值）；月度全量桥接属题材专项，见协同文档；文档收敛收口（原则与口径 + 当前状态自动生成，原 12-19 计划第 13 项） | `docs/DATA_SIZE.md`、`docs/THEME_OPS_COLLAB.md` 12-27 行 | 月检记录写入进度；文档收敛收口按协同文档口径验收 |
| 12-28 起 | 开发 | #17 同花顺官方 Financial-API 接入（12-19 用户定）：① 东财涨停池 `zt_pool` → 同花顺涨停池主源切换（已于 12-23 提前完成，东财留兜底）；② 东财行情/财务影子比对 5～10 个交易日一致后切换；③ 东财人气榜/行业分类只作兜底不混用；F10 概念页与 lianban 题材/复盘页保留共存；Key 入仓库 Secrets、不入库不写日志 | `docs/THEME_OPS_MODEL.md` 新增待办 #17 | ① 已上线；② 比对一致；③ 不混用不同榜单/分类口径 |
| 12-24（四）早报 | 验证 | 12-24 起生效项首验：P0-1 补行（top 独有概念入 `all`，12-23 回放 361→364）；删「盘面回执」「盘面（晚报关注）」；题材行下板块数据行（昨日涨跌/09:45 涨跌/主线为同花顺口径；昨日与 5 日主力净额读晚报落盘 board_flow 的 net/net_5d，未命中 5 日标「—」） | `docs/TODO_2026-12-23.md` | `all` 行数 = 当日概念资金流概念数 + top 独有数且 top 20 全在 `all`；页面无上述两行；题材行下有板块行；命中 board_flow 的题材昨日与 5 日主力净额均有值，未命中 5 日显示「—」且不补 0 |
| 12-24（四） | 开发 | 早报关联个股区方案第 3 条：关联个股每行一只（名称+代码）+ 指标行（同花顺个股昨日涨跌、09:45 涨跌、昨日及 5 日主力净额、60 日涨幅与距高点、模型一句话总结） | `docs/TODO_2026-12-23.md` | 取不到标「—」；模型失败留空；自下一期早报生效；09:45 个股涨跌幅已于 12-24 凌晨接入（`opening.stock_quotes`），自 12-24 早报起生效 |
| 12-24（四）早报 | 验收 | 关联个股区与一句话总结（自 12-24 早报生效）：① 关联个股每行一只（名称+代码）+ 指标行（昨日/今日 09:45 涨跌、60 日涨幅与距高点、一句话总结）；② 一句话总结是否贴合新闻题材理由 + 题材/个股盘面指标提示机会与风险，备注「近 10 日走弱」是否被写进总结；③ 是否出现编造数字、标「—」指标被提及或荐股词；④ 模型失败/缺失是否留空不挡出报；⑤ 题材盘面输入是否含昨日与过去 5 日主力净额 | `docs/TODO_2026-12-23.md`、`src/ai/prompting/stock_summary.py` | 每项逐条勾选并抽样核对总结数字与页面指标一致；不通过项当日修正、自下一期生效 |
| 12-24（四）早报 | 验收 | 关联个股「今日 09:45」涨跌幅落盘与展示（12-24 起生效）：`data/opening/20261224.json` 有 `stock_quotes` 且含当日关联个股代码；页面指标行「今日 09:45」非「—」；取不到仍为「—」并打 WARNING | `docs/TODO_2026-12-23.md`、`src/processing/ths_stock_metrics.py` | 抽查 5 只与同花顺 realhead 一致；`stock_quotes_at` 有值；不通过项当日修正、自下一期生效 |
| 2027-01-02～03 | 复盘 | 昨日回验模型每两周复盘（首次）：覆盖 12-18～12-31 共 10 个交易日 | `docs/PRIOR_REVIEW_MODEL.md` 第八节、`docs/TODO_2026-12-17.md` 第二十四节 | 逻辑错误率与观点命中率分开记录；最多提炼 3–5 条教训回灌 prompt；不自动改阈值；之后每两周顺延 |
| 12-31（四）早报/晚报 | 验收 | thsdk 安装修复生效首验（12-30 因 `thsdk==2.0.4` 从 PyPI 消失两期安装失败）：早报主力净额恢复；晚报 `stock_flow` 落盘 `status==ok`、成交额主源 `ths`、`main_force` 恢复 | `docs/TODO_2026-12-31.md`、`docs/TODO_2027-01-02.md` 第四节 | 安装日志 `Successfully installed ... thsdk-2.0.5`（或 2.x 回退成功），无 `No module named 'thsdk'`；`data/stock_flow/2026-12-31.json` 生成且 `market_history.stock_flow.status==ok`；12-31 的 5 日窗口仍含 12-29/12-30 缺档，`d5_net` 为 null 属预期；12-29/12-30 缺档不补算、12-30 已发页面不重跑 |

## 二、三个重点专项的先后顺序

原则：先判定后改造；同一变量不叠加；每项单独上线、独立回验、留痕可回滚；样本不足就延后，不放宽阈值、不凑数。

**第 1 步（12-21，三专项同日不同时段）**
1. **早报（新闻筛选评级）**：两项修复生效首验——五类噪声入 rubric 负面清单、去重「同一事件最多保留 2 个不同角度」；同步看 `tradability` 缺失率，与 12-18 第四态并排比对；方向类硬校验看真实输出后再定。
2. **晚报（昨日回验模型）**：首验——`stock_today[].pct` 不再全空、`limit_up` 以行情字段为准、成交额/量比取数失败写明「取数失败（已重试）」并告警；方向词、模板切分、主线口径兑现计数随 12-18 晚报 21 条一并验收。
3. **共振捕捉**：只观察不动手（v3 影子期至 12-25）。

**第 2 步（12-22～12-24，备料不动判断层）**
4. 新闻筛选：12-22 定三项未排期事做/不做；12-24 备齐四态漏斗、次日盘面硬校验、`score` 重算。
5. 共振：影子期继续，不开发、不调阈值。
6. 回验模型：按日积累 `data/prior_review/<date>.json` 输入快照。

**第 3 步（12-25，两个专项同日定案，分开留痕）**
7. **新闻筛选**：配额驱动复盘，三条判据 + `score` 对照；样本不足则延至 2027-01-02，期间维持现行阈值与「仅中国股市 `tradability`」。
8. **共振**：先 v3 转正判定（三条判据同时满足才切，满足则单独提交切 `streaks` 可回滚），再参数综合回顾；同日另做蓄势/主线低位补涨选股口径回验。

**第 4 步（12-26 起，共振专项内部顺序）**
9. 模型层按性价比逐项：**① 边缘带复核**（观察模式落盘、攒 10 个交易日再定是否转拦截）→ **② 召回语义化** → **③ 8 个名额分配**（改变下游题材块结构，最后做）；每项单独上线、独立回验，不合并做。
10. 5.9 四阶段整合同期启动：先做个股 60 日线缓存（iFinD 取 `theme_pool` 成员），缓存到位前 `is_laggard_broken` 不做；第四轮「规则布尔 + 落盘留痕 + 模型解释状态」采纳，前三轮加权打分不采纳，状态机只作标记与模型输入、不下结论。

**第 5 步（2027-01-02～03 起，回验模型与新闻筛选的第二个窗口）**
11. **回验模型**：首次双周复盘（覆盖 12-18～12-31 共 10 个交易日），逻辑错误率与观点命中率分开记，最多提炼 3–5 条教训回灌 prompt，不自动改阈值；之后每两周顺延。
12. **新闻筛选**：若 12-25 因样本不足暂缓，则在此窗口按同一套判据定配额驱动。

**三专项之间的硬边界**
- 共振：v3 定案前不叠模型层；不新增第四个阈值型指标；不做盘中轮询/实时告警。
- 新闻筛选：12-25 前不上配额驱动；不用关键词黑名单；不为填满放宽阈值；阈值四项（`C_RESONANCE`、`C_WATCH`、`M_FLOOR`、`N_MAX_FOR_C`）不动。
- 回验模型：失败或校验不过时回退确定性文案，不阻断出报；不自动改阈值。

## 三、长期待办（不设日期，按触发条件推进）

| 事项 | 触发条件/前置 | 验收或备注 |
|---|---|---|
| 回验模型每两周复盘与回灌 | 首次 2027-01-02～03，之后每两周顺延；样本来自 `data/prior_review/<date>.json` | 每次最多 3–5 条教训回灌 prompt；逻辑错误率与命中率分开记；不自动改阈值 |
| 新闻筛选三项未排期事（strength 三档标注、行业口径条目占比、P1-12 候选数 613 vs 594 对账） | 12-22 已定夺：strength 不做（列长期观察，有强度需求再启动）；行业口径占比已测；P1-12 已落地（自 12-23 早报起） | 见 `docs/TODO_2026-12-22.md` 末节 |
| 早盘强度评分口径回验（审计异议 1～3） | 回验统计表满 5 期（约 12-29～12-30） | 评估承接保底席位、产业链簇合并、分位替代绝对值分档、封板质量因子；未拍板前维持现状，不单日改阈值 |
| 新闻筛选配额驱动后的持续观察 | 12-25 或 2027-01-02 判定上配额驱动后 | 继续按三条判据与 `score` 对照逐周看，不出现放宽阈值补位 |
| 早报方向类硬校验 | 12-21 早报真实输出验收后定 | 优先提示词；确需硬校验再单独立项，先小样本回测拦截条数与误伤率 |
| 共振模型层 ② 召回语义化、③ 8 个名额分配 | ① 边缘带复核观察满 10 个交易日并定是否转拦截后，逐项启动 | 各自单独上线、独立回验；③ 改变下游题材块结构，最后做，转拦截须留开关可回退 |
| 共振 5.9 个股 60 日线缓存与 `is_laggard_broken` | iFinD 取 `theme_pool` 成员 60 日线落盘（数百至一千只），之后每日增量 | 缓存到位前 `is_laggard_broken` 不做；量比/上影线/板块内个股涨跌分布等规则才可算 |
| 共振成员表继续补 | 按同花顺热榜 fresh / warming 档补 | 不看 `member_count` 宽度卡；已不是瓶颈 |
| 冰雪产业 × 旅游概念观测 | 再累积 3 个交易日仍高重合则提合并，否则关闭这条候选 | 样本不足不下结论 |
| #17 同花顺 Financial-API 三层推进 | 12-28 起；① 涨停池主源切换（连续 ≥5 交易日对照）→ ② 行情/财务影子比对 5–10 交易日 → ③ 人气榜/行业分类只兜底 | Key 入 Secrets、不入库不写日志；F10 与 lianban 保留共存；不混用不同榜单/分类口径 |
| 资金承载标注与三态判据定线后的跟踪 | 12-26 版式上线、三态判据定线后 | 按 3–5 天均值持续看覆盖率与分布，不按单日下结论 |
| 落盘容量月检 | 每月 27 日（随月度全量桥接） | 看 `data/size_log.jsonl` 与阈值，记录写入进度 |
| CI 分层不串行阻塞 | 版本表排在第一个 blocking step，一红后续全 skipped（`docs/ROADMAP_AND_OPS.md` 优先级总表 P2） | 失败通知 12-26 先做；分层改造另行排期 |
| 主线映射覆盖率（长期跟踪） | 每周随新行建映射、每周复核；改映射须过三源校验 | 目标 ≥70%；12-24 实跑 `check_mainline_map.py`：在册 **211/759=27.8%**（12-19 为 207/759=27.3%）、当日可达 84/759=11.1%、实际使用 97/759=12.8%、矩阵 15 行（12-19 为 14 行）；天花板受矩阵当日行数约束，见 `docs/MAINLINE_MAP_GAP.md` |
| 规则版本标记纪律 | 改闸门四档参数或主导行业覆盖比例时 | `rule_version` 同步 +1，commit message 写明改了什么，避免回填混版本 |
| 全量 pytest 偶发排序失败 | 12-22 已修复：list_runs 并列时按 created_at、run_id 降序，测试改显式时间戳 | 已闭环 |

## 四、持续观察（不单独排期）

- 12-18 晚报 21 条已全部落地，12-21 验收未过项按 `docs/TODO_2026-12-18.md` 继续推进；已发页面不回改。
- 新闻筛选自 12-21 起观察五类噪声、同题合并第二角度、`tradability` 缺失率；阈值四项（`C_RESONANCE`、`C_WATCH`、`M_FLOOR`、`N_MAX_FOR_C`）未动。
- 共振 v3 影子期至 12-25；模型层与四阶段整合都排在 v3 转正判定之后，不同时动两个变量。
- 昨日回验模型失败或校验不过时回退确定性文案，不阻断出报；每两周复盘不自动改阈值。
- 全量 pytest 的 `tests/test_mcp_run_store.py::test_list_runs_returns_desc_order` 偶发失败已于 12-22 修复（时间戳并列排序抖动，list_runs 并列时按 created_at、run_id 降序）。

## 五、相关入口

- 交接总入口：`docs/HANDOFF_2026-12-18.md`
- 12-18 待办：`docs/TODO_2026-12-18.md`
- 12-19 待办：`docs/TODO_2026-12-19.md`
- 12-21 待办：`docs/TODO_2026-12-21.md`
- 12-22 待办：`docs/TODO_2026-12-22.md`
- 新闻筛选：`docs/NEWS_FILTER_MODEL.md`（附件 `docs/AUDIT_2026-12-18_news_filter_content.md`、`docs/NEWS_FILTER_MODEL_APPENDIX_2026-12-17_RERUN.md`）
- 昨日回验：`docs/PRIOR_REVIEW_MODEL.md`
- 共振捕捉：`docs/RESONANCE_MODEL.md`、`docs/RESONANCE_ADVISOR_SYNTHESIS.md`
- 优化路线与运维手册：`docs/ROADMAP_AND_OPS.md`
- 题材管理优化专项（本表不列）：`docs/THEME_OPS_MODEL.md`、`docs/THEME_OPS_COLLAB.md`


## 12-22 夜排期更新

- 12-22 应办事项已全部有结果（见上表与 `docs/TODO_2026-12-22.md` 末节），新增 12-23 早报/晚报验证行与 theme-pool 请求预算验证行。
- 12-23 早报重点验：P1-12 统计行 N 用「分析后」数且 `morning_history.counts` 四数齐全；早盘新晋取消 3 席上限 + 榜外涨停数补源；英文标题不再括注原文；`tradability` 连续第 2 日观察并补记 12-22 rumor 过线占比。
- 12-23 晚报重点验：P1-6 断档行「（第三方信源口径）」；P1-7 三块不筛/不去重；P1-1/P1-2/P1-3/P1-5/P2-2/P2-3 与外部票归属。
- theme-pool 请求预算：下一次定时运行后核日志计数行、Build theme pool 不再 exit 1、仓库出现 `data/request_budget.json`。
- 12-24～12-27 原排期不变（新闻筛选复盘数据准备 12-24、配额驱动复盘与共振 v3 转正判定 12-25、CI 通知等 12-26、月度桥接 12-27）。


## 早盘强度审计待办入排期（12-22 夜）

- 已落盘：P0-1 09:50 全量概念快照 + P0-2 封板股概念归属（`1056f845`，自 12-23 早报起）。
- 12-23 早报验 P0 落盘（`concepts.all` 367 行、`lu_source`、`sealed_open_rows.concepts`）与 Q6。
- 12-24 开发：P0-3 评分明细、P1 收盘对照文件与 5 期回验统计表；Q3/Q4 口径与文案统一（自 12-25 早报起生效）。
- 回验满 5 期后（约 12-29～12-30）拍板：Q2 承接保底席位、产业链簇合并限 1 席、近 20 日分位替代绝对值分档、封板质量因子；未拍板前维持现状。

## theme-pool 预算修复待验收（12-24）

- 下一趟 theme-pool 日志：预算计数从 1/40 起（不再开局 40/40）；同一北京日内第二趟同样从 1/40 起。
- 若列表页就撞预算：日志出现 `::warning::pool: ... 列表页未取，保留现有 N 个题材，本轮收工`，该步骤不标红（exit 0）、池子不变。
- **12-25 已验收通过**：12-25 三趟（03:58/04:26/04:58）run_id 各不同，每趟从 0 记到 40/40 并提交（`6b4e793c`/`182bacf7`/`cd659ed0`），同日不再被上一趟拦住。


## 12-25 夜核对：今日遗留转 12-26 待办

- 今日到期未完成 4 项：新闻筛选配额驱动复盘、共振 v3 转正判定、共振参数综合回顾、蓄势/主线低位补涨选股口径回验。
- 部分验收 1 项：12-24 修复生效首验；剩余 12-28 早报关联个股主力净额命中、12-28 晚报蓄势补位字段、`verify_opening_close.py 20261225` 补跑。
- 跨日挂账：12-28 晚报核 `data/stock_flow/2026-12-28.json`、12-29 早报核昨日净额命中；5 日净额预计 2027-01-04 晚攒满；12-25 `market_history` 无 `main_force_net` 的过渡口径待拍板。
- 全部转入 `docs/TODO_2026-12-26.md`；原有 12-26 排期不重复抄录。


## 12-28 三态入库待验收与待办（2026-12-27 定）

| 时点 | 类型 | 事项 | 验收/备注 |
|---|---|---|---|
| 12-28（一）早报 | 验收 | `data/theme_verify/2026-12-28.json` 是否随早报归档入库 | 仓库 main 可见该文件，`distribution` 含 new/none/adverse 三数；对应提交 `224e38bb` 已把 `data/theme_verify` 纳入 `daily-summary.yml` 归档路径 |
| 12-28（一）早报 | 待办 | 若未入库，排查早报是否正常跑完、是否提前失败、归档步骤是否提交 | 按原因补跑；三态 5 日观察起点从实际第一份正式 `theme_verify` 入库日重新起算 |
| 12-28（一）盘后 | 验收 | theme_pool 成员 60 日线缓存中 1039 只旧腾讯来源是否换回同花顺 | 看 `data/theme_pool/members_60d.json` 的 `sources` 分布：`tencent_qfq` 应从 1039 降到 0；若仍为腾讯来源，再查跳过逻辑与刷新日期；对应提交 `37711919` 已把预算降到 660 秒并改为每趟提交 |
| 12-28～01-04 | 待办 | 攒 5 个交易日正式三态样本（12-28、12-29、12-30、12-31、01-04；01-01 休市顺延） | 5 份 `data/theme_verify` 文件齐全 |
| 01-05（二） | 待办 | 按 5 日均值复核三态定线，更新 `data/gate_metrics/three_state_lines.json` | 5 日均值落在 new 20%–50%、none 40%–70%、adverse 5%–20%，否则写明偏离与处理 |
| 01-06（三） | 待办 | 接消费端：早报读取阈值文件，先只记录/提示，不改推荐与判断 | 单独提交，页面与日志可见 |
| 01-06～01-12 | 待办 | 观察 5 个交易日 | 无异常告警、三态分布可解释 |
| 01-13（三） | 待办 | 打开 `enabled=true` 正式启用 | 单独提交并回验，生效时点写明 01-14 起；最晚 01-20 前完成，否则说明顺延原因 |
| 12-28（一） | 验收 | 早报渲染后核对 `data/gate_metrics/2026-12-28.json` 资金承载覆盖率：`labeled_rows > 0`、按 carrier 行计算；不到 100% 先查画像缺失；回写 PROGRESS §18 与专项文档 | 12-27 已接入早报固定步骤并完成 12-25 自检；详见 `docs/TODO_2026-12-28.md` |
| 12-28（一）或提前 | 开发 | `is_laggard_broken` 规则与回放可提前开工：60 日线缓存 5388/5388（`short=20` 不参与），但 1039 只旧腾讯来源需标 stale；12-28 盘后核是否换回同花顺后再定是否重跑 | 结果中写明 stale 口径；不改变现有阈值/选择逻辑；详见 `docs/TODO_2026-12-28.md` |


## 12-27 新闻筛选排期修订（优化 1+2 已落地）

> 本节修订第一节时点表 12-25 配额驱动行与第 5 步（2027-01-02 配额驱动）中「继续等待/回填」的安排：优化 1+2 已于 12-27 落地（提交 `ad030385`），自 12-28 早报起生效；原「12-25 顺延 2027-01-02」的空等安排由下表替代。

| 时点 | 类型 | 事项 | 验收/备注 |
|---|---|---|---|
| 12-28（一）早报 | 首验 | 新闻筛选优化 1+2 生效首验（提交 `ad030385`） | 财经要闻入报条数（对照 12-21～24 的 4/8、4/8、2/8、3/8）；同事件不再跨板块/同板块重复占位；去重后空名额由不同事件补位；`data/analysis/20261228.jsonl` 含 `event_key` 字段；G/H/T 与 rumor 过线占比 <5%；阈值与配额未动 |
| 12-28～01-02 | 观察 | 五个交易日观察窗（12-28、12-29、12-30、12-31、01-02） | 每日记财经入报/过线条数、同事件重复占位占比、入报噪声率（对照 12-21～24 的 12/95=12.6%）、G/H/T、rumor 过线占比 |
| 2027-01-02 | 回验/拍板 | 优化 1+2 回验 + 配额驱动判定（同轮） | 三条判据（财经填充 ≥5/8、交叉校验只报 G/H/T、rumor <5%）逐条给数并给是否上配额驱动的结论；同步定优化 3、4 的开工时点 |
| 下一期 | 待办 | 优化 3 三类噪声负面清单；优化 4 `tradability` 缺失重试 | 未排具体日期，2027-01-02 拍板后定 |

## 12-27 复核：12-26 六项完成情况、遗留与 12-28 待验收

| # | 事项 | 状态 | 证据（提交/落盘） | 待验收 / 缺口 |
|---|---|---|---|---|
| 1 | CI 失败通知 | 已完成 | `8c4fbd42`；`scripts/notify_ci_failure.py`；`ci.yml` 增加 `notify-failure` job，任一检查 job 失败时推送 Server酱、不阻断主流程 | 离线 pytest + 本地假 webhook 已补（tests/test_ops_scripts_1227.py）；真实失败触发的通知到达记录仍未验证 |
| 2 | `backfill.py` + `verify_watchlist.py` 接 workflow | 已完成接入 | `bbc82e1f`；`post-market.yml` 增加 `Backfill and verify watchlist` 步骤；`data/backfill/2026-12-24.json` 首份 742 行/106 只，D+1 有值 143/742 | 步骤 12-27 才合入，首个自动运行日为 12-28 晚报；需核 `data/backfill/2026-12-28.json` 入库与 `verify_watchlist` 输出；离线 pytest 已补（tests/test_ops_scripts_1227.py） |
| 3 | 「资金承载」标注上版式 + 覆盖率 | 版式已完成；覆盖率待 12-28 | `93e2913a`（`summarizer._stock_lines` 加「（主营无对应，属资金承载）」，只展示不改排序）；`5d065469` 覆盖率按日自动计算；12-25 自检 `carrier_rows_total=43`、`labeled_rows=0`、`scan_files=2` | 12-28 早报后核 `data/gate_metrics/2026-12-28.json`：`labeled_rows > 0`、按 carrier 行计算；不到 100% 先查画像缺失（enricher「画像缺 N 只」）；核对后回写 `PROGRESS §18` 与专项文档。旧 `0/2801` 保留为全池历史基线 |
| 4 | 三态判据定线 | 已完成定线，未启用 | `8f29b89a`；`data/gate_metrics/three_state_lines.json`；12 个交易日样本，`last_5d_mean_pct` new 21.38%、none 65.76%、adverse 12.86%（12-27 修正：取 `rolling[-1]`，原 22.02/62.54/15.44 作废），`enabled=false` | `data/theme_verify` 当前 0 份；12-28 早报首份入库，12-28～01-04 攒 5 日，01-05 复核，01-13 目标启用；口径已于 12-27 修正为取 `rolling[-1]`；`last_5d_mean_pct` 与 `rolling[-1]` 一致（21.38/65.76/12.86），均在区间内 |
| 5 | `theme_pool` 成员 60 日线缓存 | 已全量覆盖；1039 只旧来源待换 | `1beff59d`、`1bba8b44`、`2c14ae3e`、`e674d423`、`d69fc236`、`37711919`；`covered=5388/5388`、`missing=0`、`short=20`、`ths_financial=4349`、`tencent_qfq=1039`、`429=0`；002689 补抓后 `stock_concepts=5383`、`pair_count=19,166` | 12-28 盘后核 `tencent_qfq` 1039→0；`is_laggard_broken` 仍未开工；20 只 short 不参与；5 只无概念标签（002936/300984/301088/605166/688129）保留在池与缓存、不参与依赖概念标签的统计 |
| 6 | 共振边缘带观察落盘 | 已真实运行；10 日观察第 1 日 | `61c7ceba`、审计整改 `cf38edba`、12-25 重跑 `eee52e5d`；`data/resonance_shadow/2026-12-25.json` `model_called=true`，7 条，云办公「升级」、其余 6 条「维持」；独立 step 注入 `DASHSCOPE_API_KEY` | 12-28 晚报首个自动运行日，核 `model_called=true` 与逐日落盘；攒满 10 个交易日再定是否转拦截，当前不转 |
| 7 | `tradability` 12-24 补记 | 已完成 | `10be0bb6`；`docs/AUDIT_2026-12-26_news_content_1221_1224.md`、`PROGRESS` 7312：12-21～24 中国股市 459 条缺 88 条=19.2%，6 条入报仍缺失 | 未收敛，继续观察；不用 `tradability_strict` 替代 |
| 8 | 三项复验 | 已完成 | `docs/REVIEW_2026-12-26.md`：v3 不转正（27/468=5.8%）、四项参数不改（5 日延续 0/11）、蓄势/补涨不调选择逻辑；`focus_themes` 落盘 schema 只有 `{theme, role, stocks}`，无 `reason` 字段，主团队「有 reason 字段」表述与仓库事实不符 | 文档旧表述以本次更正为准；不切代码、不调参 |

**遗留风险/待补**：① 4 个脚本的离线 pytest 已补（`tests/test_ops_scripts_1227.py`）；② workflow 契约已补锁 `Backfill and verify watchlist`、`Record resonance shadow` 两步；③ `is_laggard_broken` 仍未开工；④ `data/resonance_shadow` 仅 12-25 一份，仍需后续 9 个交易日样本。

**12-28 待验收/待办汇总**：早报核 `data/theme_verify/2026-12-28.json` 入库、资金承载覆盖率并回写、新闻筛选优化 1+2 首验、关联个股主力净额命中；晚报核 `Backfill and verify watchlist` 首次自动产出与提交、`Record resonance shadow` 自动运行 `model_called=true`、`data/stock_flow/2026-12-28.json` 仍为 `source=ths`、蓄势补位 `from_high`；盘后核 60 日线缓存 1039 只旧腾讯来源是否换回同花顺。


## 12-27 东财依赖审计 P0 整改完成，12-29 待办已建档

| 时点 | 类型 | 事项 | 口径/验收 |
|---|---|---|---|
| 12-28（一）早报/晚报 | 首验 | 东财依赖审计 P0 十项（A1–A6、B2、B3、C1、C3）生效首验，提交 `313bcf88` | 逐项核 `source`/errors/对账差异；thsdk 凭证在 Actions 可达性由当日产物判定；验收清单见 `docs/TODO_2026-12-29.md` 第二节 |
| 12-29（二） | 待办 | 本轮不做项：暂缓 B1 主营构成、P2 五项（A7、A8 取消备查、B4、C2、A9）、B2 3/5/10 日自算 | 详见 `docs/TODO_2026-12-29.md` 第一节 |
| 12-29（二） | 复核 | 全量 pytest 8 条历史遗留失败（与本轮无关） | 见 `docs/TODO_2026-12-29.md` 第四节 |


## 12-28 验收与结转（12-28 夜）

> 本节只追加 12-28 实测与结转，不重写前文历史。早报数据截至 12-28 早报；晚报数据截至 12-28 晚报。

| 事项 | 12-28 结果 | 证据 | 结转 |
|---|---|---|---|
| 三态 `theme_verify` 首份入库 | 通过 | `a118b7ab`；`data/theme_verify/2026-12-28.json` 3 行，new 0/none 3/adverse 0；source_date=12-25 | 12-29 第 2 日；攒满 5 份，01-05 复核，01-13 目标启用；`enabled=false` 不变 |
| 资金承载覆盖率 | `labeled_rows>0` 通过；覆盖率 3.45%（1/29）未达 95% | CI 原始 `data/gate_metrics/2026-12-28.json`：carrier_rows_total 29、labeled_rows 1、coverage 3.45%、scan_files 4；日志 25 个题材「画像缺 0 只」，半导体设备 1/5；分母 gate_shadow carrier 与版式 carry_mark 口径不一致；`6e781fb7` 并列落盘两套口径；本地重跑曾覆盖为 0/29，已恢复 CI 值 | 12-29 裁决统一口径；统一前不改展示/排序；不把口径差异写成数据缺失 |
| 新闻筛选优化 1+2 首验 | 通过 | 财经 7/8；22 条入报；同题去重 14、跨板块 4、URL 1；event_key 字段 539/539（471 非空）；G=14/H=0/T=0；rumor 0/40=0% | 12-28～01-02 五日观察；12-29 记第 2 日财经入报、重复、噪声、G/H/T、rumor；T=0 仅记录不判误杀 |
| 关联个股昨日主力净额 | 通过 | 12-28 正文 38 只，昨日主力净额 38/38 有值；5 日 38/38 为「—」 | 12-29 早报继续核；5 日待 2027-01-04 晚报后 |
| 60 日线缓存换源 | 通过（1039→3） | `data/theme_pool/members_60d.json`：covered 5388/5388、missing 0、short 18、ths_financial 5385、tencent_qfq 3（920021/920022/920026）；`cc6f4f0d`/`88e8ca12` | 剩余 3 只北交所旧源保留；`is_laggard_broken` 未开工 |
| 晚报回填与校验 | 通过 | `data/backfill/2026-12-28.json` 12482 行/707 只；`data/verify/2026-12-28.json` 15 只（行情 15、业绩 15、龙虎榜 4）；seat_kind 4/4、seat_buy_pct 0/4 | 12-29 继续自动产出；`seat_org_ratio` 等字段自 `6e781fb7` 后写入 market_history，12-29 核 |
| 共振边缘带观察 | 通过 | `data/resonance_shadow/2026-12-28.json` 8 条，model_called=true、model_error 空；阈值全否、模型全维持；10 日观察第 2 日 | 12-29 第 3 日；攒满 10 日再定是否转拦截 |
| 晚报 `stock_flow` / `from_high` | 通过 | `data/stock_flow/2026-12-28.json` 5573 只 source=ths；日志 from_high 面板 15/15 本地收盘口径、其余留空 | 无 |
| 晚报异常 | 记录并已定位 | concepts 0（dict 兼容 bug）、main_force 概念/行业 60s 超时、凭证板块主力净额不可用、KPI reconcile diff 三项、东财 push2 海外 502 | `6e781fb7` 已修 dict 兼容、thsdk 20s 超时+limit 100 重试、reconcile 落盘、LHB 席位字段、早报 HITHINK key 注入；12-29 晚报核 concepts/凭证/对账/席位；push2 不重试 |

**12-29 重点核**：① `6e781fb7` 修复在 12-29 早晚报是否生效（concepts>0、main_force_net 是否恢复、KPI reconcile 明细、LHB seat_org_ratio、早报 HITHINK 注入）；② 三态第 2 日与新闻筛选优化 1+2 第 2 日；③ 资金承载口径统一裁决；④ A1 源标、A2 缓存归档、C1 古井 60 日、C3 money_flow；⑤ 60 日缓存剩余 3 只北交所旧源与 18 只 short，是否启动 `is_laggard_broken`。


## 2026-12-28 补记（追加）

- 已修并推送：`6e781fb7`（concepts dict 兼容、lhb 席位占比落盘、KPI 对账落盘带数值、thsdk 板块净额超时重试、daily-summary 注入 HITHINK key、资金承载两套口径并列）、`37ed6a9e`（60 日线同日续跑）、`5b9e50ea`（回归测试+文档）、`ddff9186`（5 条过期断言）。
- 待 12-29 实跑验收：concepts 挂载、席位占比、对账数值、板块主力净额、早报开盘池走 Financial API、60 日线 tencent_qfq=0。
- 待裁决：资金承载口径统一（carry_mark vs gate_shadow carrier）。
- 未确认：全量 pytest 总通过数（输出无 FAILED 行，汇总行未捕获）。
- 调度：Theme Pool 60D 12-28 两次 cron 未触发（仅 12-27 手动 3 次），12-28 手动 run 4 成功；需 12-29 15:30 观察是否自动触发。

**12-28 晚补记：资金承载口径统一已落地（提交 `9bf7fba8`）**：用户裁决采纳建议——标注口径统一到 gate_shadow 四档（carrier 档才标），分母维持现状不动，carry_mark 只保留参考字段、不再驱动标签。改动：`src/ai/gate_shadow.py`（top_of/tiers_of/annotate、record 支持 ctx）、`src/orchestrator.py`（记档时写 `theme['carry_tier']`）、`src/ai/summarizer.py`（`_carry_suffix` 读 carry_tier 并按六位代码匹配）、`scripts/compute_gate_metrics.py`（注释/note 同步）、测试 `tests/test_carry_gate_label.py` 新增与 `tests/test_member_carry.py` 更新。12-28 回放：84 对中 carrier 29 行（与分母一致），103 渲染行带后缀 34 行、错标 0。自 12-29 早报起生效，验收看 `data/gate_metrics/2026-12-29.json`：`labeled_rows > 0`、carrier 行均带后缀；若 coverage >100% 是分子（文本出现次数）与分母（去重对）口径差异，按去重对复算应为 29/29。原「待裁决：资金承载口径统一（carry_mark vs gate_shadow carrier）」销项。

**12-28 晚更正（HITHINK_FINANCE_API_KEY 与 A1/A2 的关系，按代码核实）**：key 是 Financial-API 的 X-api-key，A1/A2 代码也走该 API 端点，但「补 key 下期即可取到 A1、A2」不成立。A1：`limit-up-pool` 同端点 post-market 自 12-22 起已验证可取，09:45 实时性与 `limit-break-pool` 未实测，失败降级 ths_public→东财并标源，12-29 09:45 看 `today.sources`。A2：12-28 未触发是快照短路不是缺 key（`session.opened` 先看 `data/opening/<date>.json`；`summarizer` 在 `opening_snapshot` 存在时 `trading=True`），交易日早报不会调日历，只有无快照的日子才走 `calendar/trading-days`（端点未实测）；且 `data/ths_trading_days.json` 不在 daily-summary.yml / post-market.yml 提交清单，生成也不归档（加路径属 workflow 改动，待确认）。A3/A4 12-28 已取到数据（差异/落盘问题已修）；A5、C3 走 thsdk 不靠这把 key。

**12-28 晚本机实测 HITHINK_FINANCE_API_KEY**：用户环境变量中的 HITHINK_FINANCE_API_KEY 本机实测通过——A2 `calendar/trading-days` 返回 23 个交易日（含 12-28、12-29，不含 12-26 周六，格式匹配）；A1 `limit-up-pool` 53 行、`limit-break-pool` 16 行（字段可解析）。A2 仍因快照短路不会在交易日早报触发、缓存不在提交清单；A1 仅剩 09:45 盘中实时性待 12-29 验。

**12-28 晚 A2 缓存归档落地（提交 `5380505a`）**：按用户确认，`data/ths_trading_days.json` 已加入 `.github/workflows/daily-summary.yml` 提交清单（第 219 行 for 循环）与 `.github/workflows/post-market.yml` 提交清单（第 426 行 for 循环），各加一个路径，无其他改动。A2 代码不改：正常交易日开盘快照存在即短路判开市，属设计；日历路径只在开盘快照缺席时触发（工作日休市或开盘抓取失败）。验收窗口改为 2027-01-01（周五，元旦休市）：看早报休市提示是否走日历判出、`data/ths_trading_days.json` 是否生成并随 daily-summary 归档。12-29（周二，交易日）A2 不触发属预期，不再作为 A2 验收点。

**12-28 晚 main_force 空返回告警文案修正（提交 `54dfc5c9`）**：`src/processing/ths_stock_metrics.py` `fetch_board_main_force` 空返回告警原为「main_force 概念与行业均为空，将降级为资金净额」，与实际行为不符（`main_force_net` 留空、errors 记「main_force_net 留空」、资金净额列照出并标口径），且与 A5 口径「不得回退为资金净额」字面冲突，易被误读为允许降级。已改为「main_force 概念与行业均为空：main_force_net 留空标源，资金净额列照出并标口径」；`tests/test_board_main_force.py` 新增 `test_empty_main_force_log_states_blank_not_degrade`，断言新文案出现且不含「降级为资金净额」，防回归。行为不变，仅文案与断言；相关 6 个测试文件 36 条全过。

**12-28 夜口径落地：只采用主力净额（不用资金净额替代）**：用户裁决（审计报告 v13 第零节第 4 条、第六节、验收勾选与 8.3 第 5 条、8.4）：只采用主力净额，不用资金净额替代；主力净额取不到就留空标源或整块不出，页面不出资金净额列；gnzjl 只供涨跌幅列。已改：`src/processing/opening.py`（gnzjl 不再解析第 7 列资金净额，concepts.boards/top/all 去 `f`；新增 `_main_force_errors`，凭证主力净额为空时写 `errors` 与告警，随 `data/opening/<date>.json` 的 concepts.errors 落盘）、`src/processing/next_day.py`（早报「早盘强度」删「资金净额（含中单小单，降级）」分支与文案，主力净额为空显示「主力净额 —」；`_watch_board_metrics`/`_watch_ranked`/`watch_strength_detail` 不再产出 `net`）、`src/ai/summarizer.py`（`_watch_focus` 喂模型去「资金净额降级」括注）、`scripts/post_market.py`（`_parse_ths_block_rows` 不解析资金净额，`strength_all`/`industry_all` 行去 `net`；`_prior_review_context` 的 theme_net/net_yi 改取 `main_force_net`；errors 文案加「页面不出资金净额列」）、`src/processing/theme_streak.py`（`_strength_map` 的 net 只取 `main_force_net`）、`src/processing/ths_stock_metrics.py`（空返回告警改为「main_force_net 留空标源，页面不出资金净额列（不采用资金净额）」）。B2/C3 走连板网的 board_flow（`source=ths` 行 `net/net_5d`）是连板网主力净额，不受影响。新增断言 `tests/test_main_force_only_1228.py`（主力净额为空时页面只出「主力净额 —」、无「资金净额（」/「降级」；strength detail 候选无 `net`；模型输入无资金净额降级；opening errors helper；theme_streak 不取资金净额）与 `tests/test_board_main_force.py` 两条（strength_all/industry_all 无 `net` 且 errors 含「main_force_net 留空」「页面不出资金净额列」；`_parse_ths_block_rows` 无 `net`）；同步更新 5 处按旧口径写的断言。全量 pytest 仅余 1 条 workflow 提交清单断言过期（A2 加路径所致），已改为逐项断言并通过。12-29 晚报验收：凭证是否恢复 → `main_force_net` 是否恢复有值、errors 是否无 `ths main_force_net` 条目；若仍不可用，页面该列显示「—」、`strength_all` 无 `net` 键、errors 有记录。

**12-28 深夜补修（主力净额口径 4 项遗漏）**：① errors 按概念/行业分别记录：早报 `_main_force_errors` 概念空记概念、行业空记行业；晚报 `_ths_main_force_maps` 拆分概念/行业映射，`_concept_strength` 分别写 errors（新增「只有概念为空、行业有值」断言）。② 昨日回顾：模板不渲染板块净额列，`theme_net`/`net_yi` 只进「昨日观点回验」模型输入；已补 prompt 规则：`net_yi` 为 null 时提及主力净额写「主力净额 —」，并加 HTML 渲染断言（无 None、无资金净额、正常出「主力净额 —」）。③ theme_streak 键名去含糊：`net` → `main_force_net`、`latest_net` → `latest_main_force_net`（resonance 透传同步）。④ 补晚报页面与推送渲染断言：`render_html` 与 `data_markdown` 在 `strength_all`/`industry_all` 无 net 键、昨日回顾 `net_yi=None` 时正常出页面与推送、无 KeyError、无「资金净额」字样。另修一条日期写死的过期用例（`test_cache_theme_pool_60d` 同日续跑用动态北京今天），此前全量唯一失败项。验证：相关 7 个测试文件全过 + 日期用例与主力净额用例定向通过；全量 pytest 未重跑（设备回执超时）。12-29 晚报仍需实跑确认页面与微信推送正常出列、无「资金净额」字样。


**2026-12-29 验收与修复（提交 d041891e）**：12-29 早晚报日志与落盘逐项核对见 `docs/TODO_2026-12-29.md` 第八节。通过：A1 开盘池源 `ths_finance`（sealed 22/broken 3）、晚报 concepts 5384、60 日线缓存 `tencent_qfq→0`（5388 全 `ths_financial`、short 18）、gate_metrics `labeled_rows 35/51=68.63%`（`labeled_rows>0` 达标）、theme_verify 第 2 日（new 0/none 7/adverse 0）、resonance_shadow 第 3 日（23 条 `model_called=true`）、A4 主源 `ths_finance` 席位 14/15。未通过/未恢复：A5 主力净额凭证仍超时（按 12-28 口径留空标源，`strength_all` 250 行全 null、无 `net` 键、errors 分记两条）；A3 对账两键 null（晚报同花顺涨停池 SSL 握手超时 → `zt_source=eastmoney`）；stock_flow 未落盘（同花顺行情超时）；早报推送三端点 400（Server酱 30001 瞬时，2 分钟后长图推送同端点 ok）。修复：`ths_finance._open_json` 瞬时网络错误重试 2 次（4xx 不重试）；主力净额单次等待 60s→25s、超时不再重复等（早晚报最坏 240s→50s）；stock_flow 失败后 3s 重试一次；daily-summary.yml thsdk 安装失败告警文案改「留空标源（不采用资金净额）」。测试：新增 `tests/test_ths_retry_1229.py` 5 条，定向 41 条 + 全量 pytest 通过。待复验：A3/A4 席位/stock_flow 于 12-30 晚报；资金承载分母含去重未重印行的口径差异待裁决；A2 改 2027-01-01 验。
**2026-12-29 夜 A5 整改（用户同意主力净额不参与开盘块同步等待）**：① 小页诊断本机 limit=20/50 均 0.18–0.41s 正常返回，CI 2.0.4 与本地 2.0.5 的 `timeout_ms` 透传一致，判定 12-29 CI 超时属环境挂起而非参数问题（CI 同环境实跑仍缺一次 Actions 触发通道）。② `ths_stock_metrics.fetch_board_main_force` 概念/行业并行、总等待上限 15s。③ 连续 3 个交易日失败熔断、7 天后复测，状态 `data/ths_main_force_state.json` 已加入两份 workflow 提交清单。④ `opening.fetch_opening` 不再同步等主力净额：`main_force_net` 留空、`concepts.errors` 记两条「开盘块不同步取同花顺凭证…留空（页面不出资金净额列）」、`main_force_source` 同步改文案；晚报仍取数并带熔断。测试新增 6 条、定向 76 条与全量 pytest 通过。生效：12-30 早报起开盘块不等主力净额；晚报 12-30 起单次 ≤15s，约 2027-01-05 起可观察熔断状态文件与「熔断中」日志。
**2026-12-29 夜 gnzjl/hyzjl 分页重试（用户同意按建议改）**：12-29 晚报 gnzjl 第 6 页、hyzjl 第 2 页 SSL 握手超时导致只拿到 250/387、50/90。`scripts/post_market.py::_ths_block_all` 改为单页失败隔 1s 重试一次、仍失败才停，最坏多等约 20s/类；早报 `opening._ths_concept_flow` 原本已有单页失败重试一次，未改。新增 2 条测试，定向 36 条与全量 pytest 通过。自 12-30 晚报起生效，验收看 `strength: 同花顺gnzjl`/`hyzjl` 页数与「重试一次/重试仍失败」日志。
**2026-12-29 夜早报推送 400 处置**：用户决定暂不改代码，12-30 继续观察。若再次出现 Server酱 30001（HTTP 400 且返回体 `code=30001`），再按「判为可重试、重试 1 次间隔 5s、仍失败只告警不阻断，长图推送兜底」修改共用推送通道（早晚报共用）。
**2026-12-29 夜 晚报提示词三块 0 命中加引用约束（提交 4698baea）**：`data/ai_trace/2026-12-29.json` 输入 26 块中 `strength_trend`、`overseas`、`external_macro` 三块 0 命中、`macro_hits` 7 项全否。根因在 `SUMMARY_PROMPT`：overseas 无任何口径说明；external_macro 写「用不用、写不写、写进哪一段，你自己判断」；strength_trend 只讲口径无引用要求。改法：`scripts/post_market.py` 为三块各加一条引用要求（非空时趋势展望/盘面总结至少点名并带具体数字；overseas 补整句口径：键结构、亚太同日/美股前夜/期指发报时点、不许混成同一天、不许解释今日涨跌），删除 external_macro 的「自己判断」句，保留原三条边界与空对象不提；属约束而非校验。新增 `tests/test_post_market.py::test_prompt_requires_citing_the_three_silent_blocks`，定向 18 条与全量 pytest 通过。自 2026-12-30 晚报起生效；验收看 `data/ai_trace/2026-12-30.json` 三块命中率 > 0、0 命中块数由 3 降为 0、`macro_hits` 至少 1 项 named 或 value_hit 为是。
**2026-12-29 夜 龙虎榜整块切东财当日榜（用户同意）**：查实同花顺 `dragon-tiger-stock-institution` 席位只有名称与 department_id、无买入额，`seat_buy_pct` 给不了；东财 `TOTAL_BUYRIO` 能给，且买卖前五明细可复算 `seat_org_ratio`。改法：`src/processing/eastmoney.py` 龙虎榜只取当日榜（EXPLANATION 含「连续／期间／内」为多日榜，剔除；同票多条当日榜原因按代码去重），席位按当日榜同一 `TRADE_ID` 取买卖前五，买一=买入额最大者，`seat_buy_pct`=买一买入额÷当日总成交额，`seat_org_ratio`=机构专用席位数÷买卖席位总数（口径不变）；`scripts/post_market.py` 主源改东财（≥10 只）、同花顺兜底、站点最末，`market_history.lhb` 增落 `seat_buy_pct`，提示词与页面提示改「当日榜净买额前 15 只」。12-29 回放：东财 15 只全为当日榜、`seat_buy_pct` 15/15；与同花顺重合 11 只的净额／涨跌幅／买一席位／机构席位占比逐只一致；差异 4 只是同花顺旧路径混入只有 3 日榜的票（通鼎互联、日发精机、启明星辰、兰石重装），新口径剔除并补入 4 只当日榜票（峨眉山A、永信至诚、英洛华、爱司凯）。新增 `tests/test_lhb_eastmoney_1230.py` 4 条与 `seat_buy_pct` 落盘断言，定向 22 条与全量 pytest 通过。自 2026-12-30 晚报起生效（提交 `8c2358b3`）；验收看 `market_history` 的 `lhb_source=eastmoney`、`reason` 无「连续」、`seat_org_ratio`／`seat_buy_pct` 覆盖率与 `verify` 的 `seat_buy_pct` 是否不再为空。
**2026-12-29 夜 stock_flow 先实测再改两批 3000×2 + 失败留痕（用户要求先测后修）**：实测本机 thsdk 全市场快照 5589 只、覆盖 stock_codes 5583/5583，单次 6000 三轮 6.0–6.5s、两批 3000×2 三轮 6.3–6.6s、四批 1500×4 6.9–8.0s，三者结果一致、0 失败；offset 分页有效（offset=0/10 代码不同）。结论：12-29 晚报超时属瞬时抖动，不是 6000 只过重。改法：`fetch_stock_flow_ths` 改两批（0/3000）每批独立超时 60s、失败 3s 后重试一次，一批失败另一批仍落盘（部分落盘，缺失个股次日标「—」不补 0），两批都成功与单次结果一致；`scripts/post_market.py` 抽出 `_stock_flow_post_market`，部分落盘/未落盘打印 `::warning::`、写进 `payload["errors"]` 并补写 `data/market_history/<date>.json` 的 `stock_flow` 字段（status=ok/partial/missing）。新增 `tests/test_stock_flow_split_1230.py` 6 条，`test_ths_retry_1229.py` 重试断言按分批更新为 3 次；定向 17 条与全量 pytest 通过。自 2026-12-30 晚报起生效（提交 `bb9ba34d`）；验收看 `stock_flow/2026-12-30.json` 生成、`market_history.stock_flow.status=="ok"` 且 `n` 约 5570+，12-31 早报关联个股「昨日主力净额」有值。
**2026-12-29 夜 早报新闻关联个股去掉主力净额数值（用户要求）**：早报「今日建议关注题材／新闻关联个股」的个股指标行不再放「昨日主力净额」「5 日主力净额」（`_stock_metric_rows` 删去 load_stock_flow 读取与两项 bits，文本与一句话总结模型输入同步不含）；题材「板块：」行的板块主力净额保留不动；`data/stock_flow` 盘后落盘与两批重试保留备查（未停采）。`stock_summary.py` 个股盘面说明去掉「昨日与 5 日主力净额」，题材盘面句保留。`test_stock_lines_1223.py` 两条改为断言不含「主力净额」、`test_stock_summary_prompt_1223.py` 改断言个股盘面不含「昨日与 5 日主力净额」；定向 15 条与全量 pytest 通过。自 2026-12-30 早报起生效（提交 `77a73016`）；验收看早报关联个股指标行无「主力净额」、板块行仍保留板块主力净额。

**2026-12-29 夜 资金承载覆盖率分母改为实际渲染成员行（用户「按你建议修」）**：分母由 morning_history 全部 (题材, 代码) 对改为早报正文实际渲染成员行（`rendered_pairs`，渲染时由 `_stock_lines` 收集，同题材去重不重印、neutral 方向不渲染的成员不计；索引行与「新增：…」名单不加后缀、不计入分母），原分母并列保留 `carrier_rows_all_pairs` / `coverage_all_pairs_pct` / `rendered_pairs_all`，字段缺失回退并在 `denominator` 标 `morning_history_all_pairs_fallback`。改动 `src/ai/summarizer.py`、`src/processing/morning_history.py`（`write_rendered_pairs`）、`src/orchestrator.py`、`scripts/compute_gate_metrics.py`；新增 `tests/test_gate_metrics_rendered_1229.py` 6 条，定向 35 条与全量 pytest 通过（0 失败）。自 2026-12-30 早报起生效；验收看 `data/gate_metrics/2026-12-30.json` 的 `denominator=="rendered_member_rows"`、`carrier_rows_total <= carrier_rows_all_pairs`、`rendered_pairs` 字段在 `data/morning_history/2026-12-30.json` 落盘。详见 `docs/TODO_2026-12-29.md` 第十六节（提交 `5e8b2cfe`）。

**2026-12-30 stock_flow 5 日净额改严格交易日窗口、缺日留空（用户要求）**：`save_stock_flow_ths` 的 `d5_net` 改为「当日 + 前 4 个交易日（同花顺交易日历）」窗口内 5 份同花顺落盘齐全才累加，缺任一日（含 12-29 型缺失）留空 `None`，不再用更早文件顶替；交易日历先读 `<root>/ths_trading_days.json` 缓存，否则调 `ths_finance.trading_days`，仍不可用则全留空并 warning。落盘新增 `d5_window` 字段（`[]` 表示日历不可用）。改动 `src/processing/ths_stock_metrics.py` 与 `tests/test_stock_flow_ths.py`（新增 3 条、原 3 条补日历 mock）；定向 41 条与全量 pytest 通过（0 失败）。自 2026-12-30 晚报起生效；验收看 `data/stock_flow/2026-12-30.json` 的 `d5_window` 与 `d5_net`（12-29 缺失期间应全为 null，约 2027-01-06 起恢复）。详见 `docs/TODO_2026-12-29.md` 第十七节（提交 `b9c8dfca`）。

**2026-12-30 暂缓项处置 A9/B4/A7/C2（用户「按顺序改，全量测试后推送」）**：A9 删 `eastmoney.calendar()` 及仅它用的 `_cap`/`_bonus`；B4 删 `src/processing/concept_source.py` 及唯一引用者 `scripts/build_theme_from_limitup.py`；A7 `scripts/fetch_industry_em.py` 保留为离线脚本不接 workflow 不换源（顶部加决定说明）；C2 亚太开盘实测 thsdk `asia_pacific_index_quotes()` 无报价日期字段，不能独立过「今日开盘」闸门，改为日经225/韩国KOSPI 首选 thsdk 但须新浪报价日期（`session_days`）也报今天才收（旁证缺失整源跳过），东财降第二源、新浪末位，thsdk 仅第 1 次尝试调用并设 10s 超时上限；台湾 TWSE、港股 rt_hk 不变。改动 `src/processing/asia_open.py`，新增 `tests/test_asia_open_thsdk_1230.py` 4 条；定向 80 条与全量 pytest 通过（0 失败）。12-30 盘中真网络实测：新浪日期全为今天，thsdk 0.69s 放行 2 行（日经开 60564.52 较前收 -0.31%，韩国开 5160.62 较前收 -1.49%）。自 2026-12-31 早报起生效；验收看日志 `2 rows via thsdk` 与 2027-01-01 休市日 thsdk 被拒进 closed。详见 `docs/TODO_2026-12-29.md` 第十八节。

**2026-12-30 行业表自动维护接入晚报（用户要求全自动）**：新增 `scripts/refresh_industry_em.py`，接入 `post-market.yml`「Record the market history」步骤（该步已提交 stock_codes.json）：在册代码 em 覆盖无缺口直接退出（本机实跑 5583/5583、缺口 0）；有缺口自动重抓东财行业分类并重建 `data/industry_theme_map.json`，抓后仍缺只告警不挡晚报、次晚自动再试；`log/industry_em.json`、`data/industry_theme_map.json` 已加入该步提交清单。新增 `tests/test_refresh_industry_em_1230.py` 4 条，定向 26 条与全量 pytest 通过（0 失败）。自 2026-12-30 晚报起生效，验收看晚报日志 `industry_em: 在册 … 缺口 …`。详见 `docs/TODO_2026-12-29.md` 第十九节。

**2026-12-30 夜 thsdk 版本修复与 12-31 待验收（用户要求记入 12-31 待验收）**：12-30 早报/晚报两期因 `thsdk==2.0.4` 从 PyPI 消失（现存 1.7.18、2.0.5）安装失败，晚报 `stock_flow` 未落盘、主力净额留空、成交额主源退化；修复提交 `3b174181`（主钉 `thsdk==2.0.5`，失败回退 `thsdk>=2.0.5,<3`，均失败打 `::error::`；两个 workflow 同步，补契约测试 `test_thsdk_install_pin_has_fallback`）。12-30 晚报不重跑、12-29/12-30 缺档不补算；12-31 早报/晚报按 `docs/TODO_2026-12-31.md` 逐项验收。


**2026-12-30 验收与未闭环（12-30 夜，只追加）**：12-30 早晚报逐项验收见 `docs/TODO_2026-12-29.md` 第二十节。通过：早报开盘块 09:50:03/elapsed 3.83s（不再等主力净额）、关联个股去主力净额、资金承载新分母 `rendered_member_rows` 生效（carrier 57 行、labeled 59 次、coverage 103.51%）；晚报 gnzjl 387 板块 8 页、hyzjl 90 板块 2 页、龙虎榜 `lhb_source=eastmoney` 席位 15/15、A3 对账落盘（zt_source=ths_finance）、行业表自动维护 `在册 5583、em 覆盖 5583、缺口 0`、推送 3/3 ok。未通过/未闭环：① thsdk 未装（`thsdk==2.0.4` 从 PyPI 消失）致 12-30 两期主力净额 0/387、成交额主源退东财、晚报 `stock_flow` 未落盘——修复 `3b174181`，12-31 按 `docs/TODO_2026-12-31.md` 验；② 早报推送 400/30001 复现（长图兜底成功）——按 12-29 决定已改共用推送通道（`5f0fb711`：重试 1 次间隔 5s、仍失败只告警不阻断），效果待下次同类故障验证；③ 晚报提示词三块引用约束首验未达标（`ai_trace/2026-12-30.json`：overseas names 0/10、numbers 0/10；strength_trend 0/16、1/48；external_macro 1/10、1/16）；④ 资金承载分子口径（coverage 103.51%>100%，分子按文本出现次数、分母按去重对）仍待用户裁决；⑤ 其余结转见 `docs/TODO_2027-01-02.md`（B1、B2 后续、`is_laggard_broken`、A6 20 题材名、A2 改 2027-01-01 验）。

**2026-12-30 夜 晚报三块引用约束首验未达标 → block_refs 结构化落位 + 度量修正（用户「你给最优方案修复」）**：`ai_trace/2026-12-30.json` 三块仍近全静默（overseas 0/10、0/10；strength_trend 0/16、1/48 假命中；external_macro 1/10、1/16；macro_hits 仅费城半导体 named=1、value_hit 0/7，正文「费城半导体前夜下跌1.94%」因旧口径不认 pct 被漏判）。改法：提示词把三块引用改为输出 JSON 的 `block_refs` 必填字段（模型措辞）+ 代码 `_apply_block_refs` 原样接在盘面总结/趋势展望末尾（未填用模板句兜底，已在正文引用不重复）；度量修正数字独立匹配、overseas 名称取指数名、`_macro_hits` 认 pct；trace 新增 `block_refs` 记来源（model_body/model_field/fallback）。12-30 回放：overseas、strength_trend 拼入模板句，external_macro 判 model_body 且费城半导体 value_hit=["1.94"]。新口径自 12-31 晚报起，历史 trace 不回改、与历史覆盖率不可直接比。详见 `docs/TODO_2026-12-29.md` 第二十一节；12-31 验收见 `docs/TODO_2026-12-31.md` 第 7 项。


**2026-12-30 夜 资金承载覆盖率分子改按去重 (题材, 代码) 对计 + 分母不再依赖日志写全（用户「继续由你给最优方案来修」）**：12-30 旧记录 103.51%（分子 59 次文本出现 / 分母 57 行）根因是 `gate_shadow.record()` 只按代码反查题材池成员表，漏记正文实际渲染但不在该题材池成员表内的 2 对（`网络安全/920171`、`贸易/000626`），日志只记到 57 对；渲染时 `annotate` 实际判 carrier 59 对，与正文 59 行逐对一致、零漏标。改法：① `record(..., pairs=...)` 新增显式渲染 (code, theme) 对入档，`orchestrator._record_gate_shadow` 传入，自 12-31 早报起日志不再漏记；② `scripts/compute_gate_metrics.py` 分母对 `rendered_pairs` 按与渲染同一套 `classify`/`tops` 复算 carrier 对（日志口径并列 `carrier_rows_logged`/`carrier_rows_log_gap` 对照），分子改为从当日 markdown 正文解析的去重 (题材, 代码) 对 ∩ 分母（上限 100%），新增 `labeled_pairs`/`labeled_pairs_extra`/`carrier_pairs_unlabeled`/`label_files`，旧分子口径 `labeled_occurrences`/`coverage_occurrences_pct` 并列，未扫到 md 时按对口径留空。12-30 重算：`carrier_rows_total=59`、`labeled_pairs=59`、`coverage_pct=100.0`、`carrier_rows_logged=57`、gap 2 对、`carrier_rows_all_pairs=69`（85.51%）；旧 103.51% 作废。测试定向 17 条通过。自 2026-12-31 早报起生效，验收看 `data/gate_metrics/2026-12-31.json`。详见 `docs/TODO_2026-12-29.md` 第二十二节。


**2026-12-30 夜 晚报资金流向近期趋势四张表分别标注排序口径（用户要求）**：页面 `lianban_extra._board_flow_html` 每张表表头下加小字「按5日主力净流入排序」/「按5日主力净流出排序」（行业、概念 × 流入、流出共 4 处，新增 `.bfn` 样式）；文字版 `post_market._board_flow_lines` 每组标题补「（按5日主力净流入/净流出排序）」。无近 5 日基数（如 source=ths 仅当日）时自动写「当日」，不谎称 5 日。测试 `tests/test_board_flow_1216.py` 更新并新增 1 条，定向 9 条与 `test_render_snapshots.py`+`test_post_market.py` 31 条通过。已发 12-30 页面不回改，自 2026-12-31 晚报起生效；验收看 `post-market/2026-12-31.html` 与文字版。详见 `docs/TODO_2026-12-29.md` 第二十三节。

**2026-12-31 核对补记（12-29/12-30 遗漏结转，只追加）**：① 三态 `theme_verify` 12-30 第3日 4 行 new1/none3/adverse0、12-31 第4日 4 行 none4；01-04 第5日、01-05 复核、01-13 目标启用。② 共振边缘带 12-30 第4日 10 条 `model_called=true`；10 日观察至约 01-08 第10日。③ 新闻筛选 1+2 12-30 第3日未记数；01-02 回验+配额驱动判定未入 `docs/TODO_2027-01-02.md`，且 01-01 休市、01-02 周六，实际第5个交易日为 01-04。④ C2 亚太开盘 12-31 首验与 01-01 休市验证、A5 熔断约 01-05 观察、30001 重试效果均未入 12-31/01-02 清单；CI 失败通知到达复验已记在 `docs/TODO_2027-01-02.md` 第二节，未入结转表。⑤ 关联个股昨日主力净额观察项因 12-29 用户要求取消早报个股主力净额而失效，销项。

**2026-12-31 日志核对补记**：12-29、12-30 晚报日志显示主源 `extra.flows` 已存在，无 `ths flow`、无 `flows_source`，C3 同花顺兜底分支未触发，仍待主源 flows 缺失日验证；12-30 早报新闻筛选第 3 日：抓取 650、去重后 631、入报 33（33/33），财经要闻 8/8，rumor 过线 0，tradability 拦 10（落题材 0）、缺失 30/631，同题去重 25、跨板块 11，交叉校验被拦 10 条落题材 0 条（0%），日志未给 G/H/T 分项。（上条③「12-30 第3日未记数」已由本条补齐。）

## 2026-12-31 修复与复验（事项 1/2/4，只追加）

- **事项 1 资金承载覆盖率括号转义匹配（提交 `2aa44a46`）**：根因确认——正文题材标题经 `summarizer._escape_markdown` 输出（`html.escape` + 反斜杠转义 ASCII 标点），`compute_gate_metrics.extract_labeled_pairs` 直接取标题原文未反转义；`morning_history.rendered_pairs` 为未转义题材名。修复：`scripts/compute_gate_metrics.py` 新增 `normalize_theme_label`（先 `html.unescape`，再去反斜杠转义 ASCII 标点，全/半角括号保留原样），`extract_labeled_pairs` 标题解析后归一化。回归：`tests/test_gate_metrics_rendered_1229.py` 新增 1 条归一化用例 + 4 条参数化用例（`飞行汽车(eVTOL)`、`智算中心（AIDC）`、`车联网(车路云)`、`A&B(eVTOL)`），覆盖全/半角括号与 `&amp;` 实体；定向 37 条通过。用 12-31 `rendered_pairs` 按当前 `gate_shadow.build` 复算 carrier 39 对，归一化后 39/39 命中、extra 0、unlabeled 0（与 16:47 指标文件 40 对差 1 对，为当前复算口径差异，不回改历史指标）。12-31 指标文件旧值 `37/40=92.5%` 为修复前口径；修复自下一期（2027-01-04 早报）起生效，已生成指标与页面不回改。
- **事项 2 60 日线缓存 10 只腾讯前复权**：12-31 强制重抓同花顺 Financial API（`cache_theme_pool_60d._fetch_ths_batch`，10 只一批，窗口对齐 2026-09-30～2026-12-29）10/10 均返回 60 根完整日线；已将 `data/theme_pool/members_60d.json` 中 301221、301222、301223、301225、301226、301227、301228、301229、301230、301231 的 `bars` 与 `sources` 换为 `ths_financial`，`built_at` 更新为 `2026-12-31T19:18:59+08:00`；落盘复核 `covered 5388/5388`、`ths_financial 5388`、`tencent_qfq 0`、`short 17`、`stale 0`、`stats.ths_ok 5388`。原因表述更正：10 只并非新上市或缺历史（均有 60 根完整日线，不在 short 名单），12-30 00:36 那趟同花顺 Financial API 无返回、腾讯兜底成功（`tencent_fallback=10`、`tencent_ok=10`），之后同日续跑视为当日已刷新跳过；12-31 强制重抓同花顺已恢复，故「只能走腾讯」证据不足，现全部换回同花顺。`docs/TODO_2027-01-02.md` 第 26 行「全部 ths_financial」与当时落盘不符的原文保留，以本更正与第 63 行为准。
- **事项 4 C3 兜底分支补离线验证**：`scripts/post_market.py` 将 `main()` 内联 C3 分支抽为 `_resolve_ths_flows(payload, fetch=None)`（主源 `extra.flows` 存在直接返回；缺失时调 `fetch_board_main_force`，行业为空回落概念；成功写 `extra.flows` 与 `extra.flows_source="ths"`；空结果/异常写 `errors` 含 `ths flow:`），`main()` 改为一行调用。`tests/test_post_market.py` 新增 5 条离线用例：主源存在不调用、成功写 `flows_source=ths` 与流入/流出、行业空回落概念、空结果报错、异常报错；定向 37 条通过。12-29/12-30 主源 flows 均在、C3 未触发，真实主源缺失样本仍待下一次出现时验收。

**2026-12-31 验收回填（事项 3/5，只追加）**：12-31 早晚报 17 项逐项判定见 `docs/TODO_2026-12-31.md` 末节：通过 9 项（1/3/4/5/7/9/11/13/15；第 7、9 项按 `origin/gh-pages:post-market/2026-12-31.html` 补页面证据，四张表 2+2 处标注、趋势展望末尾两句均已渲染）；未通过 3 项（2 主力净额 0/387、0/22，凭证接口超时；8 资金承载 37/40=92.5%，修复 `2aa44a46` 自 01-04 生效；10 C2 亚太 thsdk 失败降级，未出现 `2 rows via thsdk`）；符合预期/异常/待验 5 项（6 预期留空、12 共振模型调用失败按维持记录、14 C3 未触发、16 熔断第 2 日、17 CI 通知待真实失败样本；17 的 30001 重试已真实触发，重试 1 次仍失败后只告警不阻断，长图兜底 3/3 成功）。新闻筛选 G/H/T：12-30 G=10/H=0/T=0、12-31 G=6/H=0/T=0；`tradability` 缺失分母更正为应判 china-market：12-30 30/112、12-31 39/112；提交 `ae4b0b40` 已把 `G=/H=/T=` 与应判板块分母写入日志（自 01-04 生效）；01-02 回验+配额驱动判定与交易日窗口（4 日样本、第5日 01-04）已写入 `docs/TODO_2027-01-02.md` 第六、八节。


**2027-01-02 夜：移交四项完成 + 长期跟踪三项回验（只追加）**：用户指示「这些可以立即动手完成」，B1、B2、`is_laggard_broken`、A6 四项当晚完成并落盘（`is_laggard_broken` 759 题材 True 2/False 698/数据不足 59；A6 20/20 一致、仅「机器人」300024；B1 20 只覆盖 18/20=90.0% 已换同花顺主源；B2 已回填 12-28～12-31 的 `main_force_net_3d/5d/10d`，有值全 0）；长期跟踪三项同轮回验：theme_aliases 168 组中生效 143 组/525 词（25 组因题材名不在索引被跳过、13 词与另一题材同名、词级冲突 0）、主线映射 219/759=28.85%（12-24 为 211/759=27.8%）、12-27 月度桥接 built_at 晚于当时池且落盘月检无越线（仓库 94.0 MB、`data/` 74.3 MB）。上文「无回验记录 / 仍未开工」原文保留，以本条为准；详见 `docs/TODO_2027-01-02.md` 第十一节。

**2027-01-02 夜（续）：别名表对齐与去重完成 + 周日 20:00 复核登记（只追加）**：

- **已关**：`theme_aliases` 失效组对齐 + 同名词去重已落地（`data/theme_aliases.json` 168 组/550 词 → 117 组/511 词，生效 117/117；新闻池 3478 条命中 1960 条不变，仅 4 条新闻题材列表变化）。口径：同名词去重不降权；归一化函数下沉到 `src/processing/theme_alias.py`（`normalize_groups`），写方 `scripts/build_theme_aliases.py` 调用，后续共振自举可复用。处置明细落盘在 `generated.normalized`。
- **已定待接线**：`is_laggard_broken` 定为**每日落盘、只观察**（不进模型输入、不上页面、不进推送；三态 True/False/数据不足 均落盘）；观察期到 2027-01-31 月检同日复盘阈值。**接线（晚报后置一步调用）本轮未做**，下轮先做。
- **下轮候选（同源问题，本轮不动）**：`scripts/post_market.py` 共振同义表用的 `theme_alias.combined_mapping(build_from_members(...))` 仍会带出失效名与同名对：39 键中 25 键不在索引（如 IT服务Ⅱ/Ⅲ、昨日涨停…、增发募集指数、定增股）、14 个值是另一题材正名（芯片→半导体、房地产↔房地产开发、汽车↔汽车零部件 等）。它属共振口径（四阀值冻结），需单独一期、用同一归一化处理 mapping 并回验共振强度前后差异。
- **已登记**：题材长期跟踪事项每周日 20:00 复核写入 `docs/THEME_OPS_MEMORY.md`（专项长期记忆，非主文档），首跑 2027-01-03 20:00，六项清单见该文。

**2027-01-02 夜（续二）：共振同义表归一 + is_laggard_broken 每日落盘均已关（只追加）**

- **已关**：共振同义表已用同一归一化函数处理（`theme_alias.normalize_mapping`）：39 键 → 1 键（半导体→芯片）；当期 12-31 共振结论不变（resonated 2 / strong_only 8 / dropped_by_flow 0）；全池 759 题材 full 标题命中 342→296（汽车零部件 45→2 是唯一实质变化）；四阀值未动。
- **已关**：`is_laggard_broken` 已接入每日流程（`post_market.py` 在 `theme_next_day` 之后调 `laggard_broken.save_day(date)`；`post-market.yml` 提交路径新增 `data/laggard_broken`）；只观察，不进模型/页面/推送；当日 K 线未覆盖则不写并告警；12-31 产物字节一致；自 2027-01-04 晚报起每日落盘。
- **仍待验**：① 01-04 起日志应出现 `laggard_broken: 题材 759，{...}`（若 60 日线缓存未覆盖当日会打跳过告警）；② 01-04 起共振日志应为「同义表 1 个题材名（对齐去重前 39）」；③ 观察期到 2027-01-31 月检同日复盘阀值。
