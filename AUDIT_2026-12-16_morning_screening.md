# 2026-12-16 早报仅 5 条：筛选漏斗核查与逐条留痕

## 一、结论

- 今天不是抓取塌方：日志 `Counts: 抓取 597 | 去重后 574 | 分析后 574 | 入报 5`，分析量与近期同量级。
- 直接原因有两层：**`tradability=0` 硬闸门拦掉 534/574 条（93.0%）**，只留下 6 条过线；6 条中又有 1 条被 `domestic balance` 平衡规则去掉，最终入报 5 条。
- 这是 12-14～12-18 基线周内按现行规则跑出的观察样本。**今天只查因、留痕，不改阈值、不放行个案、不改选择逻辑**；12-18 汇总时按 `docs/NEWS_FILTER_MODEL.md` 第八节判定。
- 需要带到 12-18 复核的个案：H 里唯一同时挂 A 股题材的 `Apple Intelligence launches in China with Alibaba Qwen integration`（`ai-app`，8.0 分，tradability=0，题材：苹果概念/阿里概念）。它说明模型 tradability 与代码侧题材匹配出现分歧，但单条个案不足以当天改规则。

## 二、漏斗与板块分布

口径：`data/analysis/20261216.jsonl`（574 条评分埋点）；入报数取自 `data/morning_history/2026-12-16.json`（5 条）。

| 板块 | 分析 | 闸门拦(G) | 非闸门未过 | 过线 | 入报 | 阈值 |
|---|---:|---:|---:|---:|---:|---:|
| finance-news | 205 | 204 | 1 | 0 | 0 | 6.0 |
| china-market | 111 | 79 | 28 | 4 | 3 | 6.0 |
| ai-hardware | 73 | 71 | 2 | 0 | 0 | 6.5 |
| ai-app | 62 | 62 | 0 | 0 | 0 | 6.0 |
| tech-news | 123 | 118 | 3 | 2 | 2 | 6.5 |
| 合计 | 574 | 534 | 34 | 6 | 5 | — |

- 过线 6 条中，长鑫科技（7.6）、问界新 M7（7.0）、安克创新（7.0）、GCL 朱共山（6.0）、工业富联（5.7）入报；高盛上调福耀玻璃（6.2）未入报。
- 6 条过线里 4 条来自 `china-market`，2 条来自 `tech-news`；`finance-news`、`ai-hardware`、`ai-app` 均为 0。
- 配额未成为约束：最终各板块为 0/8、3/10、2/5、0/5、0/5，均未打满；`Balanced digest selected 5/5 items` 是当天可用过线条目只有 5 条的结果。

## 三、0 填充板块逐板块查因

| 板块 | 分析 | 闸门拦(G) | 非闸门未过 | 过线 | 阈值 | 0 填充原因 |
|---|---:|---:|---:|---:|---:|---|
| finance-news | 205 | 204 | 1 | 0 | 6.0 | 204/205 被 tradability 闸门拦下；唯一非闸门条 4.0 分，低于 6.0，无过线 |
| ai-hardware | 73 | 71 | 2 | 0 | 6.5 | 71/73 被闸门拦下；2 条非闸门条均 5.0 分，低于 6.5 |
| ai-app | 62 | 62 | 0 | 0 | 6.0 | 62/62 全部 tradability=0，整块被闸门拦下 |
| china-market | 111 | 79 | 28 | 4 | 6.0 | 4 条过线，1 条被 domestic balance 去掉，入报 3 条 |
| tech-news | 123 | 118 | 3 | 2 | 6.5 | 2 条 7.0 分过线入报；3 条非闸门未过（6.0、6.0、4.0）低于 6.5 |

补充：全量 574 条中挂上题材的有 78 条（13.6%）；被闸门拦下且挂题材的 T=65 条（占被拦 534 条的 12.2%）。非闸门未过 34 条中仍有 11 条挂题材，说明“有题材”不等于“过线”，还要过板块分数阈值。

## 四、6 条过线条目逐条

| 板块 | 分 | tradability | 题材 | 标题 | 结果与原因 |
|---|---:|---:|---|---|---|
| china-market | 7.6 | 2 | 算力概念、国产芯片 | 盘前必读丨美股收跌道指重挫近800点；长鑫科技拟回购25亿到50亿元 | 入报；过线且未触发平衡规则 |
| tech-news | 7.0 | 2 | 无 | 超60项配置升级，问界新M7正式上市 | 入报；过线且未触发平衡规则 |
| tech-news | 7.0 | 2 | 无 | 安克创新回应欧洲 8 国无线充电器禁售：正推进专利和解，预计不久恢复上架 | 入报；过线且未触发平衡规则 |
| china-market | 6.2 | 2 | 无 | 高盛上调福耀玻璃A股评级至买进 目标价65元人民币 - 观点网 | 未入报；6 条过线中唯一未出现在最终页面；日志同时显示 domestic balance trimmed 1 domestic item，二者对应（非闸门、非阈值、非配额） |
| china-market | 6.0 | 2 | 光伏发电 | China’s securities regulator launches probe into solar power tycoon Zhu Gongshan | 入报；过线且未触发平衡规则 |
| china-market | 5.7 | 2 | 无 | Earned RMB 403 (100mn), collected just RMB 32 (100mn) in cash: the other ledger behind FII(601138.SH)'s halving | 入报；过线且未触发平衡规则 |

**高盛/福耀这条的说明**：它不是被闸门拦的（tradability=2），也不是没过阈值（6.2≥6.0），而是日志 `01:32:18 domestic balance: trimmed 1 domestic item(s) to keep Chinese sources below foreign sources` 去掉的那 1 条；6 条过线中只有它不在最终页面，二者对应。该规则属于平衡项，今天不改。

## 五、H=5：原始分≥8 被闸门拦下逐条

口径：`gated=true` 且 `score>=8`；5 条均为 `tradability=0`、原始分 8.0、`evidence=hard`。

| 板块 | 分 | tradability | 题材 | 标题 | 逐条判断 |
|---|---:|---:|---|---|---|
| ai-app | 8.0 | 0 | 无 | UK’s CMA orders WhatsApp to allow other AI agents after it blocked Instinct | 海外监管要求，无 A 股承接；闸门合理。 |
| ai-app | 8.0 | 0 | 无 | The New York Times reaches AI licensing deal with Google | 海外版权许可交易，无 A 股承接；闸门合理。 |
| ai-app | 8.0 | 0 | 苹果概念、阿里概念 | Apple Intelligence launches in China with Alibaba Qwen integration | 唯一同时挂 A 股题材（苹果概念、阿里概念）的 H；模型 tradability=0 与代码侧题材匹配分歧，列 12-18 复核个案，今天不改规则。 |
| ai-hardware | 8.0 | 0 | 无 | TSMC Picks Site for $22.6 Billion Chipmaking Plant in Texas | 海外晶圆厂资本开支，未挂 A 股题材；按现行闸门属可拦，12-18 观察 H 是否集中于海外 capex。 |
| finance-news | 8.0 | 0 | 无 | New York Fed President Williams points to more rate hikes, cites AI's impact | 美国利率路径评论，无 A 股公司/产业链主体；按现行闸门属可拦，不列误杀。 |

**H 小结**：5 条中 4 条无 A 股题材，拦下符合现行闸门口径；仅 Apple/阿里 1 条挂 A 股题材，是 H 里唯一值得复核的分歧样本。今天不把它改判放行，带到 12-18 与其他 H 一起看是否集中出现。

## 六、T=65 交叉校验

- 规模：T=65，占被闸门拦下 534 条的 12.2%；全量挂题材 78/574（13.6%）。
- 板块分布：china-market 22、ai-hardware 15、finance-news 12、tech-news 8、ai-app 8。
- 分数分布：<5 分 33 条、5 分 17 条、6 分 13 条、7 分 1 条、≥8 分 1 条。≥7 分仅 2 条：Apple/阿里 8.0（同时是 H）、Renesas 功率半导体/数据中心 7.0（`ai-hardware`，tradability=0，题材：半导体、数据中心）。
- 题材前 20：半导体13、英伟达概念10、证券7、存储芯片5、数据中心5、AI芯片5、苹果概念5、机器人5、黄金4、期货3、阿里概念3、消费电子3、液冷服务器3、国产芯片2、石油石化2、ChatGPT概念2、贵金属2、DeepSeek概念2、房地产2、集成电路封测1。
- 判断：T 里 50/65（76.9%）原分低于 6，多数属于“被拦但词法挂上题材”的低分条目；单凭 T 偏高不能判误杀，需在 12-18 看 H 与两端退化。

### T=65 逐条清单

口径：`gated=true` 且 `themes` 非空；按分数降序排列。标题与链接完整字段见 `data/analysis/20261216.jsonl`。

| # | 板块 | 分 | tradability | 题材 | 标题 |
|---:|---|---:|---:|---|---|
| 1 | ai-app | 8.0 | 0 | 苹果概念、阿里概念 | Apple Intelligence launches in China with Alibaba Qwen integration |
| 2 | ai-hardware | 7.0 | 0 | 半导体、数据中心 | Renesas Announces Fab Purchase Agreement for Power Semiconductors for Data Centers |
| 3 | ai-hardware | 6.5 | 0 | AI芯片、英伟达概念、国产芯片 | 英伟达暂停向中国供应四款符合美国出口管制规定的 AI 芯片 |
| 4 | china-market | 6.3 | 0 | 房地产 | China Eases Bond Issuance Restrictions for Property Developers; Standard Chartered Calls It a Systemic Shift, But Says It Won't Reverse the Housing Downturn - BigGo Finance |
| 5 | china-market | 6.3 | 0 | 房地产 | China’s property investment falls 22.1% in first 11 months, steepest decline since 2022 - 联合早报 |
| 6 | ai-app | 6.0 | 0 | ChatGPT概念 | OpenAI 与中国广告公司合作，在 2027 年上市前提升收入 |
| 7 | ai-hardware | 6.0 | 0 | 半导体 | Navitas Semiconductor Corporation Enters into Long-Term Wafer Supply, Capacity and Supply Chain Creation Agreement - Nasdaq |
| 8 | ai-hardware | 6.0 | 0 | 存储芯片、集成电路封测 | Why SK Hynix chose Malaysia: 50-year OSAT hub holds the key |
| 9 | china-market | 6.0 | 0 | DeepSeek概念、英伟达概念、半导体 | DeepSeek leverages Huawei, Nvidia chips to train upgraded AI model - China Daily |
| 10 | china-market | 6.0 | 0 | AI芯片、英伟达概念、半导体 | Nvidia halts China shipments of US permitted AI chips: Report - electronics.economictimes.indiatimes.com |
| 11 | finance-news | 6.0 | 0 | 存储芯片、消费电子 | Samsung, SK hynix China factory permits expire in 2 weeks amid US pressure - 헤럴드경제 |
| 12 | tech-news | 6.0 | 0 | 抖音概念(字节概念) | Lawmakers Challenge TikTok US on ByteDance Relationship |
| 13 | tech-news | 6.0 | 0 | AI芯片、英伟达概念、半导体 | Nvidia reportedly pauses AI chip shipments to China |
| 14 | tech-news | 6.0 | 0 | 苹果概念 | 苹果推送 iOS 27.3，iPhone 可接收中国公共预警系统的地震、台风警报 |
| 15 | tech-news | 6.0 | 0 | 苹果概念 | 🍎 苹果在中国香港、中国台湾和马来西亚将 Apple TV 等三项服务纳入 iCloud+，不额外收费 |
| 16 | china-market | 5.6 | 0 | 英伟达概念 | Nvidia halts some China AI shipments - Taipei Times |
| 17 | ai-app | 5.0 | 0 | 苹果概念、阿里概念 | Apple Intelligence is embed with Qwen model, but Chinese users question performance, storage - Global Times |
| 18 | ai-app | 5.0 | 0 | DeepSeek概念、华为海思、英伟达概念 | China's DeepSeek trained its newest AI on Huawei’s Ascend 950DT alongside Nvidia GPUs — claims the V4.1 Flash model now writes Ascend kernels that run about 3.57x faster than its predecessor - Tom's Hardware |
| 19 | ai-app | 5.0 | 0 | ChatGPT概念 | OpenAI wants Congress to do something about the US startups helping train Chinese tech companies' AI - Business Insider |
| 20 | ai-hardware | 5.0 | 0 | 数据中心 | Bankers Who Rode Asia Data Center Boom Brace for Sharp Slowdown |
| 21 | ai-hardware | 5.0 | 0 | 半导体材料、芯片概念 | China's Silicon Wafer Cutting Pioneer Under High-Consumption Restrictions: Lowest Enforcement Target Just 1,317 Yuan, Exposing Industry Clearance Behind Aborted 5 Billion-Yuan IPO - 36Kr |
| 22 | ai-hardware | 5.0 | 0 | 半导体、国产芯片 | China-Exposed Japan Chip Gear Stocks at Risk on US Trade Curbs |
| 23 | ai-hardware | 5.0 | 0 | 存储芯片 | Commodity DRAM prices could fall 12% in 2028, Omdia says |
| 24 | ai-hardware | 5.0 | 0 | 液冷服务器 | Global server revenue hits record $228B in Q3 2026 on AI demand - Crypto Briefing |
| 25 | ai-hardware | 5.0 | 0 | CPO概念 | Shanghai-Based Leading Silicon Optical Chip Enterprise with ~63% 2025 Gross Margin for Optical Module Makers Launches IPO Subscription Tomorrow - 36氪 |
| 26 | ai-hardware | 5.0 | 0 | 半导体 | [Universal Microelectronics FY2026 Q3 Earnings Call] Core Profit Up 170% Year-on-Year, but Non-Operating Investment Valuation Losses Lead to NT$0.17 Loss Per Share; PCB and Semiconductor Shortages Emerge as Biggest Bottlenecks - finance.biggo.com |
| 27 | china-market | 5.0 | 0 | 半导体 | China Opposes Expanded U.S. Export Curbs on Quantum, Chip Technology - Caixin Global |
| 28 | china-market | 5.0 | 0 | 黄金、石油石化 | 通胀与信贷压力夹击，道指年内首次转跌！纳指100“死叉”，黄金美债齐涨，原油下挫 |
| 29 | finance-news | 5.0 | 0 | 机器人 | 11月中国工业机器人产量同比增长17.2% - 中国新闻网 |
| 30 | finance-news | 5.0 | 0 | AI芯片、英伟达概念、半导体 | EXCLUSIVE: Nvidia halts China shipments of several AI chips that meet US export rules, sources say - Reuters |
| 31 | finance-news | 5.0 | 0 | 数据中心 | Oracle's data center secret: 70% of new AI capacity came from outside its biggest sites - Yahoo Finance |
| 32 | tech-news | 5.0 | 0 | 机器人 | China's Action Intelligence Launches Duet Robot Deployment System, Tackling Embodied AI's Real-World Deployment Challenge with Human-Machine Co-Piloting - BigGo Finance |
| 33 | china-market | 4.6 | 0 | 数据中心 | 对数据中心征“能源消耗税”！这一想法在民主党内部获得支持 |
| 34 | ai-app | 4.0 | 0 | 阿里概念、物理AI | 阿里发布世界模型HappyOyster 1.5：新增实时文本指令控制，画面1秒响应 |
| 35 | china-market | 4.0 | 0 | 机器人、固态电池、证券 | A股午评\| 三大指数集体下跌，人形机器人、固态电池走强_短线策略 - 证券之星 |
| 36 | china-market | 4.0 | 0 | 半导体设备 | China-based chip equipment makers gained share in six segments - Envanter Medya |
| 37 | china-market | 4.0 | 0 | AI芯片、英伟达概念、半导体 | How the US and Nvidia are tackling AI chip smuggling to China - DW.com |
| 38 | china-market | 4.0 | 0 | 存储芯片、英伟达概念、消费电子 | Samsung and SK hynix face possible scrutiny as Nvidia tightens compliance - Chosunbiz |
| 39 | china-market | 4.0 | 0 | 石油石化 | Trump’s oil-for-fuels swap with China would be a win-win, analysts say |
| 40 | china-market | 4.0 | 0 | 证券 | 深交所：严把融资并购入口关 从源头提高上市公司质量 |
| 41 | finance-news | 4.0 | 0 | 证券 | 外资展望2027年中国资产瑞银预计GDP增速4.6%左右_公司新闻 - 证券之星 |
| 42 | finance-news | 4.0 | 0 | 证券 | 摩根大通将明年末标普500指数目标位下调至7700点为华尔街最低预测_股市直击 - 证券之星 |
| 43 | tech-news | 4.0 | 0 | 机器人 | 人形机器人板块再掀涨停潮！GPT-6.3 Astra催化，具身智能竞争进入执行层 - 财联社 |
| 44 | tech-news | 4.0 | 0 | 证券 | 从无人出租车到本地造车，中国企业加码阿布扎比 - 证券时报 |
| 45 | china-market | 3.6 | 0 | 英伟达概念、期货 | Stock Futures Rise Ahead Of PPI Data — NVDA, ORCL, AZN, ZEC In Focus - TradingView |
| 46 | ai-app | 3.0 | 0 | AI智能体 | 美团企业级 Agent 平台实践：从手脑分离到人机协作 |
| 47 | ai-app | 3.0 | 0 | 苹果概念 | 🍎 苹果发布 iOS 27.3，Apple 智能正式入华，手表 Siri Recap 与 Live Rewind 推迟 |
| 48 | ai-hardware | 3.0 | 0 | 数据中心 | AI Data Centre Cooling: What Britain Can Learn From The US - Luxurious Magazine |
| 49 | ai-hardware | 3.0 | 0 | 消费电子、液冷服务器、半导体 | Memory Diverted to AI Servers: Next Year Ushers in Era of 50 Million Smartphones with 'Recycled Chips' - BigGo Finance |
| 50 | ai-hardware | 3.0 | 0 | 液冷服务器 | Will Expanding Liquid Cooling Demand Drive AAON's Growth in 2027? - Yahoo Finance |
| 51 | china-market | 3.0 | 0 | 半导体 | 2027 Reassessing 30 Years of China's Chip Industry: Nonstop Running Is the Only Way to Stay Ahead - 36氪 |
| 52 | china-market | 3.0 | 0 | 贸易 | China's economy limps towards year-end as trade risks mount - Reuters |
| 53 | china-market | 3.0 | 0 | 半导体 | Why Is Navitas Semiconductor (NVTS) Putting Up To $100 Million Into AI Power? - Simply Wall St |
| 54 | china-market | 3.0 | 0 | 证券 | 两市融资余额减少0.7亿元 |
| 55 | china-market | 3.0 | 0 | 期货 | 国内商品期货开盘涨跌不一 沪锡涨近2% |
| 56 | china-market | 3.0 | 0 | 期货 | 财联社12月16日电，富时中国A50指数期货在上一交易日夜盘收跌0.56%的基础上低开，现跌0.61%。 |
| 57 | finance-news | 3.0 | 0 | 核能核电、电力 | 小摩更新2027中国市场“高确信”名单 中广核电力等多只港股入选 - 财联社 |
| 58 | finance-news | 3.0 | 0 | 证券 | 摩根大通将明年末标普500指数目标位下调至7700点为华尔街最低预测_股市直击 - 证券之星 |
| 59 | finance-news | 3.0 | 0 | 贵金属、黄金 | 瑞银2027年贵金属展望：黄金与白银价格目标一览 提供者 Investing.com - 英为财情 Investing.com |
| 60 | finance-news | 3.0 | 0 | 贵金属 | 高盛2027宏观展望：贵金属，仿佛又到2022年 - PANews |
| 61 | finance-news | 3.0 | 0 | 黄金 | 高盛看好黄金中长期前景 点名唱多中国矿业股 - 财联社 |
| 62 | tech-news | 3.0 | 0 | 机器人 | 中国具身智能产业发展白皮书（2026） - AgeClub |
| 63 | ai-hardware | 2.0 | 0 | 存储芯片 | Critical Official Warning for Memory Chips: Essential Safety, Usage & Compliance Notices for All Users - 36氪 |
| 64 | finance-news | 2.0 | 0 | 黄金 | 摩根大通提示新买入机会：比特币上涨潜力已高过黄金！ - 财联社 |
| 65 | china-market | 1.0 | 0 | 氮化镓 | With GaN—Full Speed Ahead - elektroniknet |

## 七、处置与 12-18 复核清单

- **今天**：只完成查因与留痕，不调整 `tradability` 闸门、分数阈值、配额或 `domestic balance` 规则；已发布页面不回改。
- **12-18 基线周汇总时必看**：
  1. 财经要闻填充率是否达到 5/8（今天 0/8，为本周边界样本）；
  2. G/H/T 与两端退化：今天 G=534（93.0%）、H=5、T=65、rumor 过线 0；
  3. rumor 过线占比是否低于 5%；三条全过才讨论配额驱动。
- **个案复核**：Apple Intelligence 入华/阿里 Qwen 这条（H 且 T，挂苹果概念/阿里概念）列为 12-18 复核项；若同类“海外事件 + A 股题材 + tradability=0”在 H 中重复出现，再评估是否补例外或改提示，不在今天动规则。
- **观察项**：`finance-news` 99.5% 被闸门拦、`ai-app` 100% 被闸门拦，是否连续多日如此；若持续，12-18 汇总时单列原因，不与今天个案混在一起改。

## 八、数据来源

- `data/analysis/20261216.jsonl`：574 条评分埋点（gated/passed/score/tradability/themes/evidence 等）。
- `data/news_pool/2026-12-16.json`：`counts` 为 `analyzed:574, pool:574, with_excerpt:552`。
- `data/morning_history/2026-12-16.json`：最终入报 5 条。
- 12-16 早报运行日志：`12_Run Horizon.txt`（01:32:13 评分埋点与 profile pass-rate；01:32:18 domestic balance trimmed 1；Balanced digest selected 5/5）与 `18_Push long image.txt`。
