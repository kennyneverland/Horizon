# 新闻筛选评级优化 · 附录：2026-12-17 第二份早报（第三态）状态与数据

- 用途：作为「新闻筛选评级优化」专项的四状态样本存档，供 2026-12-18 验收评估下一步方向时直接引用。
- 范围：只记录 2026-12-17 11:32 手动触发（`skip_push`）的第二份早报状态与数据；不改变上午第一份早报的原始快照，也不把本次重跑当作正式早报口径或 12-18 的同比基线。
- 一句话结论：第三态是「新闻仍偏少、模型仍执行严格口径、严格口径未移出系统提示或分字段判定」。`13bdd05` 修复已让入报从 0 条恢复到 9 条，但 `tradability=0` 仍有 539/591（91.2%），且 535/591（90.5%）与 `tradability_strict=0` 同判，宽口径没有真正恢复。

## 一、第三态的状态定义

| 项 | 记录 |
|---|---|
| 时间 | 2026-12-17 11:32～12:08（北京时间） |
| 触发方式 | 手动触发 `daily-summary`，勾选 `skip_push` |
| 推送 | 跳过微信文字推送与长图；页面照常部署（gh-pages 提交 `3a678b2`，为重跑版 9 条） |
| 提示词状态 | 12-15 加严的严格口径原文仍在共享系统提示中，只是改名为 `tradability_strict`；模型仍可把严格标准同时套到 `tradability` |
| 筛选修复 | `13bdd05` 已生效：`foreign=0` 不再清空国内源；入报 0 条会抛错；`tradability_strict` 已落盘 |
| 新闻窗口 | 12-16 11:32～12-17 11:32，与 09:45 早报口径不同 |
| 开盘异动 | 11:32 起跑，日志报 `Opening block read 6459s after 09:45; board moves ... dropped`，实时板块表被丢弃 |
| 数据位置 | 重跑原始数据在 `bf5054b`；主分支的 `data/analysis/20261217.jsonl`、`data/news_pool/2026-12-17.json`、`data/opening/20261217.json` 已还原为上午原始快照 `c3e35f6`；页面保留重跑版 |

## 二、漏斗总表（第三态）

| 指标 | 12-17 上午第一份（严格态） | 12-17 第二份（第三态） | 说明 |
|---|---:|---:|---|
| 分析条数 | 579 | 591 | 第二份新闻窗口整体后移 11 小时 32 分 |
| 原始分达阈值（`score + penalty >= threshold`） | — | 60 | 含落标扣分还原 |
| 其中被 `tradability=0` 封顶 4.0 拦掉 | — | 50 | 占原始分达阈值 60 条的 83.3% |
| 过线 | 5 | 10 | 50 条被拦后只剩 10 条 |
| 跨组去重后 | 4 | 9 | 10 条中同题去重去掉 1 条 |
| 均衡配比后 | 0/0 | 9/9 | 上午因 `foreign=0` 清空国内源落到 0；第二份修复后未再清空 |
| 入报 | 0 | 9 | 财经要闻 1/8、中国股市 4/10、其他科技 0/5、AI 硬件 3/5、AI 应用 1/5 |
| G / H / T | 546 / 5 / 72 | 539 / 4 / 73 | 整体落题材 92/591 |

- 第二份 `data/morning_history/2026-12-17.json` 记录：`analyzed=591`、`reported=9`、`themed=8`、`stocks=44`。
- `tradability` 拦截 539 条，比上午的 546 条少 7 条，但相对 591 条分析总量仍占 91.2%，不是宽口径恢复。

## 三、分板块漏斗与 `tradability`

| 板块 | 分析 | 原始分达阈值 | 其中被闸门拦 | 过线 | 入报 | `tradability=0` |
|---|---:|---:|---:|---:|---:|---:|
| 财经要闻（finance-news） | 204 | 16 | 15 | 1 | 1 | 200 |
| 中国股市（china-market） | 116 | 7 | 2 | 5 | 4 | 81 |
| 其他科技（tech-news） | 116 | 9 | 9 | 0 | 0 | 114 |
| AI 硬件（ai-hardware） | 81 | 8 | 5 | 3 | 3 | 71 |
| AI 应用（ai-app） | 74 | 20 | 19 | 1 | 1 | 73 |
| 合计 | 591 | 60 | 50 | 10 | 9 | 539 |

- 中国股市过线 5 条，跨组去重去掉 1 条同题房企债券融资稿，入报 4 条。
- 其他科技 116 条全被 `tradability=0` 拦在 9 条原始分达阈值之外；AI 应用 20 条原始分达阈值中 19 条被拦，是过线偏少的主要来源。

## 四、`tradability` 与 `tradability_strict` 交叉

### 4.1 两个字段的分布

| 字段 | 0 | 1 | 2 | 缺失 |
|---|---:|---:|---:|---:|
| `tradability` | 539（91.2%） | 27（4.6%） | 25（4.2%） | 0 |
| `tradability_strict` | 555（93.9%） | 8 | 27 | 1 |

### 4.2 两字段交叉计数

| `tradability` \ `tradability_strict` | strict=0 | strict=1 | strict=2 | strict 缺失 | 合计 |
|---|---:|---:|---:|---:|---:|
| tradability=0 | 535 | 1 | 3 | 0 | 539 |
| tradability=1 | 19 | 7 | 0 | 1 | 27 |
| tradability=2 | 1 | 0 | 24 | 0 | 25 |
| 合计 | 555 | 8 | 27 | 1 | 591 |

- 535/591（90.5%）两个字段同为 0；`tradability=0` 的 539 条里，只有 4 条 `tradability_strict` 非 0。
- 与 12-15 宽口径对照：12-15 `tradability=0` 为 355/582（61.0%）、过线 52 条；本次为 539/591（91.2%）、过线 10 条。
- 从分布看，模型很可能把严格标准同时套用到了 `tradability`；这是基于落盘分布的机制判断，不是已经证实的因果。

## 五、10 条过线与 9 条入报明细

### 5.1 10 条过线

| # | 板块 | 标题 | 判定用原始分 | 落标扣分 | 落盘最终分 | 阈值 | tradability | strict | 结果 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 | ai-hardware | STMicroelectronics signs second multi-billion-dollar deal to supply AWS with AI data center lasers | 8.0 | 0.0 | 8.0 | 6.5 | 1 | 0 | 入报 |
| 2 | ai-hardware | US MATCH Act faces 90% passage odds as Netherlands seeks ASML repair exemption | 7.0 | 0.0 | 7.0 | 6.5 | 1 | 0 | 入报 |
| 3 | ai-hardware | Nexchip to take 27% of CNY550 million Hefei venture for 2.5D and 3D chip packaging | 7.0 | 0.0 | 7.0 | 6.5 | 2 | 2 | 入报 |
| 4 | china-market | 高盛上调中国工商银行A股评级至买进，下调邮储银行A股至中性 - 新浪网 | 6.5 | 0.0 | 6.5 | 6.0 | 2 | 2 | 入报 |
| 5 | ai-app | ByteDance launches Seedance 2.6 with improved video editing and extension | 6.0 | 0.0 | 6.0 | 6.0 | 1 | 0 | 入报 |
| 6 | finance-news | US Retail Sales Flat as Cheaper Gasoline Offsets Broad Gains - Bloomberg.com | 6.0 | 0.0 | 6.0 | 6.0 | 1 | 缺失 | 入报 |
| 7 | china-market | Scaling a ‘crown jewel’: China pushes cruise ship serial production with Shanghai base | 6.0 | 0.3 | 5.7 | 6.0 | 1 | 1 | 入报 |
| 8 | china-market | 新华时评｜努力稳住房地产市场，这个“稳”字怎么看 | 6.0 | 0.3 | 5.7 | 6.0 | 1 | 0 | 入报 |
| 9 | china-market | China Eases Property Developers’ Bond Financing Rules as Debt Issuance Shrinks - Caixin Global | 6.0 | 0.3 | 5.7 | 6.0 | 1 | 0 | 入报 |
| 10 | china-market | China Allows Developers to Use Corporate Bond Financing for New Projects, Other Purposes Than Just Repaying Debt - Yicai Global | 6.0 | 0.3 | 5.7 | 6.0 | 1 | 0 | 过线，同题去重未入报 |

> 口径说明：`analysis_log` 中 `score` 是落标扣分后的最终分；阈值判定会把 `penalty` 加回去再比较，因此「判定用原始分」=`score + penalty`。`score_gated` 是闸门封顶后的分，过线条目与 `score` 相同。

### 5.2 9 条入报及题材方向

| # | 板块 | 标题 | 分 | 题材与方向 |
|---:|---|---|---:|---|
| 1 | ai-hardware | STMicroelectronics signs second multi-billion-dollar deal to supply AWS with AI data center lasers | 8.0 | 光通信模块（正面）、CPO概念（正面） |
| 2 | ai-hardware | US MATCH Act faces 90% passage odds as Netherlands seeks ASML repair exemption | 7.0 | 半导体材料（负面） |
| 3 | ai-hardware | Nexchip to take 27% of CNY550 million Hefei venture for 2.5D and 3D chip packaging | 7.0 | 先进封装（中性）、集成电路制造（中性） |
| 4 | china-market | 高盛上调中国工商银行A股评级至买进，下调邮储银行A股至中性 - 新浪网 | 6.5 | 银行（正面） |
| 5 | ai-app | ByteDance launches Seedance 2.6 with improved video editing and extension | 6.0 | AI视频（正面）、抖音概念（字节概念）（正面） |
| 6 | finance-news | US Retail Sales Flat as Cheaper Gasoline Offsets Broad Gains - Bloomberg.com | 6.0 | 汽车（负面） |
| 7 | china-market | Scaling a ‘crown jewel’: China pushes cruise ship serial production with Shanghai base | 5.7 | 无 |
| 8 | china-market | 新华时评｜努力稳住房地产市场，这个“稳”字怎么看 | 5.7 | 房地产开发（正面）、银行（正面） |
| 9 | china-market | China Eases Property Developers’ Bond Financing Rules as Debt Issuance Shrinks - Caixin Global | 5.7 | 房地产开发（正面） |

## 六、高分被 `tradability=0` 拦掉的代表条目

原始分达阈值 60 条中有 50 条被闸门封顶拦掉；以下为其中原始分最高的代表条目（均为 `tradability=0`）：

| 板块 | 判定用原始分 | 标题 |
|---|---:|---|
| ai-hardware | 8.0 | Micron and Apple Expand Partnership with American-made Memory |
| ai-hardware | 8.0 | Samsung to Spend Up to $133 Billion to Expand US Chipmaking Operations |
| ai-hardware | 8.0 | Anthropic Seeks $17 Billion For Nvidia Chips: Sources |
| ai-app | 8.0 | 梁汝波：豆包工作日活破 1200 万，豆包工作和飞书企业客户 ARR 超过 65 亿元 |
| china-market | 7.5 | 刚收购恒大物业的太盟再出手，这一次目标是雅居乐 |
| tech-news | 7.0 | Micron and Apple expand partnership with American-made memory |
| ai-hardware | 7.0 | High NA EUV Arrives in Albany: The Ecosystem Behind 2 nm and Beyond |
| ai-app | 7.0 | Cyera, a cybersecurity startup focused on agent safety, raises $1B |
| ai-app | 7.0 | Cognition acquires Zellic, its second cyber acquisition in as many months |
| tech-news | 7.0 | Ramp’s valuation nearly doubles in 6 months with $3B raise |

## 七、数据落盘与日志要点

- 重跑原始数据归档在 `bf5054b`：`data/analysis/20261217.jsonl`（591 行）、`data/morning_history/2026-12-17.json`（9 条入报）、`data/news_pool/2026-12-17.json`、`data/opening/20261217.json`、`log/gate_shadow.jsonl`。
- 主分支当前保留的是上午原始快照 `c3e35f6`：`data/analysis/20261217.jsonl` 579 行、过线 5；`data/opening/20261217.json` 为 09:45 快照（`sealed_open=24`、`broken_open=6`）。
- 运行日志要点：`skip_push` 已执行（未推微信文字、未跑长图）；页面部署为 gh-pages `3a678b2`；11:32 起跑导致 `Opening block read 6459s after 09:45; board moves ... dropped`。
- 本次重跑的「9 条入报」是修复 `13bdd05` 后的页面结果，不能反向当作 09:45 正式早报的入报数；上午正式快照仍是 0 条入报。

## 八、对 12-18 验收与下一步方向的用法

1. **第三态只作对照，不作基线**：12-18 是第四态（共享提示词不含 `tradability`，仅中国股市 profile 保留有限判断），不能拿 12-17 重跑的过线 10 条当同比基线；应按四状态分别归因：12-15 前旧宽口径、12-15～12-17 严格态、12-17 重跑第三态、12-18 新状态。
2. **先看作用域是否收窄**：12-18 `data/analysis/20261218.jsonl` 中应只有 `china-market` 行有 `tradability`，其他板块该字段为空且不参与闸门；`tradability_strict` 预期为空/缺失。`analysis_log` 的缺失统计只统计 `china-market`，其他板块全缺不再报「tradability 全部缺失」。
3. **再看中国股市是否恢复**：若中国股市仍只有个位数过线，先查其 `tradability=0` 占比，以及原始分达阈值但被闸门拦掉的数量；其他板块过线少则看分数与阈值，不看 `tradability`。
4. **按主文档第八节三条判据验收**：① 财经要闻填充率 ≥5/8；② 交叉校验只报 G/H/T 与两端退化，不设效果阈值；③ rumor 过线占比 <5%。同时记录各板块填充率、过线数、G/H/T 与两字段分布。
5. **下一步方向待 12-18 数据出来再定**：若第四态下中国股市仍被大面积拦、或其他板块未恢复，再评估是否恢复多板块 `tradability`、或调整中国股市 profile 的提示词措辞；任何此类调整需先经确认，不在本附录中预设结论。

### 8.1 四状态新闻内容输出优劣比对（12-18 必做）

- **目的**：数量漏斗只回答「放进来多少」，12-18 验收还要回答「放进来的是不是更值得看的内容」。四状态必须并排比对实际新闻内容输出，不能只看入报条数、过线率或板块填充率。
- **比对对象**：各状态实际页面入报新闻（标题 + 板块 + 分数 + 题材/方向），以及同状态 `data/analysis/<date>.jsonl` 中原始分达阈值但未入报或被闸门拦掉的条目。历史状态取：① 12-15 早报（12-15 前旧宽口径代表）；② 12-16 严格态早报 + 12-17 上午空报及其 5 条过线（严格态代表）；③ 12-17 11:32 重跑 9 条（本附录）；④ 12-18 新状态早报。12-17 上午 0 条入报不能只记「0」，要用其 5 条过线说明「有候选但未输出」。
- **内容优劣维度**：
  1. **重要性**：是否当天值得看的核心新闻，还是泛泛快讯、旧闻、低信息量稿。
  2. **A 股可投性与传导清晰度**：是否落到 A 股/港股公司、题材或产业链，传导链是否讲得清；不是要求每条都能买，而是看是否与投资者有关。
  3. **板块覆盖与结构**：五个板块是否有的空、有的被低价值稿占位；财经要闻达到 ≥5/8 还要看内容是否不是凑数。
  4. **题材与方向质量**：是否贴合当日主线或潜在发酵方向，方向是否明确（正面/负面/中性），是否出现方向含糊或硬凑题材。
  5. **误杀与漏报**：原始分达阈值却被 `tradability=0` 拦掉的高分条目，逐条看是否本该进；尤其 8 分及以上被拦条目。
  6. **误放与噪声**：已入报但明显不该进早报的条目（重复、软文、无传导、低价值、旧闻、纯海外无关），逐条记标题与原因。
  7. **可读性与信息量**：标题是否给出主体 + 事件，是否只是一句口号或泛泛评论。
- **记录表（12-18 验收时填写）**：

| 状态 | 日期/时点 | 入报数 | 代表性入选（3-5 条，含板块/分） | 代表性漏报/被拦（3-5 条） | 代表性噪声/不该进（3-5 条） | 内容质量结论 |
|---|---|---:|---|---|---|---|
| ① 旧宽口径 | 12-15 早报 | 未存档（过线 52） | 盘前必读丨事关股市，中央财办、证监会重磅发声；璞泰来拟投资超百亿元建设四大项目（中国股市 8.3）；财经早知道｜证监会：加力发挥“国家队”稳市作用（中国股市 7.7）；Perplexity raises at $35B valuation with participation from Nvidia（AI 应用 8.0）；Apple 正式面向中国用户推出 Apple 智能功能，部分体验接入阿里巴巴千问（AI 应用 8.0）；甲骨文电话会：提前交付OpenAI超级数据中心（中国股市 5.7） | H=0（无原分≥8 被拦）；7 条 7 分被拦：Trump Media Shareholders Approve Nuclear Fusion Deal（其他科技 7.0）、Google overhauls its Gemini AI agent（AI 应用 7.0）、Baker Hughes agrees to sell subsea unit to Expro（财经要闻 7.0） | 同一 Oracle 财报事件多篇同时过线（Oracle beats on earnings… / Oracle’s shares jump… / Why Oracle’s earnings beat…）；OpenAI 操控电脑两篇同题（OpenAI claims… / OpenAI rolls out…） | 覆盖广、核心中国政策稿在报，但同事件重复多、泛科技稿占位；财经要闻 17 条过线未去重。 |
| ② 严格态 | 12-16 早报、12-17 上午空报 | 12-16 为 5；12-17 上午 0（过线 5，去重后 4 条被 domestic balance 清空） | 12-16：盘前必读丨美股收跌道指重挫近800点；长鑫科技拟回购25亿到50亿元（中国股市 7.6）；超60项配置升级，问界新M7正式上市（其他科技 7.0）；安克创新回应欧洲8国无线充电器禁售（其他科技 7.0）；China’s securities regulator launches probe into solar power tycoon Zhu Gongshan（中国股市 6.0）。12-17 上午 5 条过线未入报（芯片股大反攻 8.5、盘前必读 7.0、Vision Pro 6.2、高盛调整汽车目标价 5.7、兆易创新增持 5.7） | 12-16 H=5：New York Fed Williams 8.0、TSMC Picks Site for $22.6B Texas plant 8.0、UK CMA orders WhatsApp… 8.0、NYT reaches AI licensing deal with Google 8.0、Apple Intelligence launches in China with Alibaba Qwen 8.0，均因 tradability=0 被拦 | 12-16 入选的 Earned RMB 403… FII(601138.SH) 偏财务细节；12-17 上午无入报 | 严格态把多板块一并拦掉，财经要闻 0/8；出现明确 A 股/中国主题（Apple Intelligence+阿里、TSMC、NYT+Google）被误杀，属闸门作用域过宽。 |
| ③ 第三态 | 12-17 11:32 重跑 | 9 | STMicroelectronics signs second multi-billion-dollar deal to supply AWS with AI data center lasers（AI 硬件 8.0）；US MATCH Act faces 90% passage odds…（AI 硬件 7.0）；Nexchip to take 27% of CNY550 million Hefei venture…（AI 硬件 7.0）；高盛上调中国工商银行A股评级至买进（中国股市 6.5）；ByteDance launches Seedance 2.6（AI 应用 6.0）；US Retail Sales Flat…（财经要闻 6.0） | Micron and Apple Expand Partnership with American-made Memory（AI 硬件 8.0）；Samsung to Spend Up to $133 Billion to Expand US Chipmaking Operations（AI 硬件 8.0）；Anthropic Seeks $17 Billion For Nvidia Chips（AI 硬件 8.0）；梁汝波：豆包工作日活破 1200 万…（AI 应用 8.0）；刚收购恒大物业的太盟再出手，目标雅居乐（中国股市 7.5） | 高盛上调工行评级（券商评级）；新华时评/财新/财联社 3 条地产债融资同题；US Retail Sales 与中国市场传导弱 | 仍是严格口径，AI/存储/中国科技被大面积拦；入报 9 条里券商评级与地产债融资同题占位，结构偏窄。 |
| ④ 第四态 | 12-18 早报 | 33（财经要闻 7、中国股市 10、其他科技 6、AI 硬件 5、AI 应用 5） | 欧洲央行年内第三次加息25个基点（财经要闻 9.0）；欧盟委员会因成瘾性对 TikTok 处以 19.1 亿欧元罚款（AI 应用 9.0）；Micron's record quarter rides on memory prices（AI 硬件 8.0）；工信部等九部门印发《国家人形机器人产业标准体系建设指南（2026版）》（中国股市 8.0）；盘前必读丨美股大涨纳指劲升4.14%；宁德时代注销超12万份股票期权（中国股市 7.0）；美光电话会：部分客户需求退潮…（中国股市 7.0） | G=11、H=0、T=2；11 条被拦最高分仅 3.0（Nvidia and 3 US Chip Stocks for the New China Export Rules 3.0、韩国 KOSPI 2.7、日本 10 年国债 2.7 等），无 8 分以上误杀 | Fertility Startup Kindbody Divesting Clinics, Pivoting Business（其他科技 7.0）；Congress found a guy they’re madder at than Jensen Huang（其他科技 7.0）；Lovable now lets you vibe-code native iOS and Android apps（AI 应用 6.0）；香港 MPF 收费下调（中国股市 5.7）；小摩维持三花智控“增持”评级（中国股市 5.7，券商评级） | 数量三条判据全过（财经 7/8、G=11/H=0/T=2 无两端退化、rumor 1/75=1.3%）；多板块恢复，核心宏观/产业稿在报，8 分以上无误杀；仍有生活/人物类低价值稿与 1 条券商评级，33 条触顶需继续压噪声。 |

- **口径提醒**：不同状态的新闻窗口不同（12-15、12-16、12-17 上午 09:45、12-17 重跑 11:32、12-18），内容比对要按各自候选池看「该进的有没有进、不该进的有没有进」，不要把不同日期的新闻绝对数量直接同比；若同一条新闻跨状态出现，单独记「同一新闻在四状态下的去留」。
- **结论口径**：内容质量判断只陈述可点名的标题、板块、分数与去留，不做「明显更好/更差」的空泛结论；下一步方向（仅中国股市保留、恢复多板块、调整提示词）要同时满足数量判据与内容比对结论，不能只看过线数。


## 九、关联提交与文件

| 项 | 位置 |
|---|---|
| 主文档 | `docs/NEWS_FILTER_MODEL.md` |
| 12-17 事件附件 | `docs/NEWS_FILTER_MODEL_ATTACH_2026-12-17.md` |
| 上午原始快照 | `c3e35f6` |
| 修复提交 | `13bdd05` |
| 手动触发跳过推送开关 | `a856179` |
| 重跑原始数据 | `bf5054b` |
| 主分支数据还原 | `7a599d7` |
| 第四态提示词调整 | `afced3e`、`4f5bba0` |
| 12-17 页面版本 | gh-pages `3a678b2`（9 条重跑版） |

## 十、重跑副作用：开盘快照被写脏（12-17 晚补记）

- 12-17 11:32 手动重跑（skip_push）在 09:45 后约 6,459 秒调用 `opening.fetch_opening(at=(9,45))`。旧逻辑只丢弃板块表，仍把当时的实时封板/炸板计数写入 `data/opening/20261217.json`，得到 `sealed_open=17、broken_open=13`（`bf5054b`）；上午正式快照为 24/6（`fetched_at 09:45:01`）。
- 主分支随后还原为 24/6（`7a599d7`），但重跑 job 的 Actions 缓存 `opening-49968393177` 仍保存 17/13；18:30 晚报恢复缓存后覆盖工作区，导致「开盘异动盘后对比」、`data/ai_trace/2026-12-17.json` 的 `morning_today.opening` 与 `prior_watch.morning` 都使用 17/13。
- 修复：`src/processing/opening.py` 的 `fetch_opening` 在 `late > LATE_BOARDS_SECONDS`（900 秒）时记录 WARNING 并直接返回 None，不请求、不落盘；删除原「延迟仍保留封板计数、只丢板块表」分支。`tests/test_opening_window.py` 新增延迟重跑不写快照用例。12-18 起生效。
- 验收：12-18 `data/opening/20261218.json` 的 `fetched_at` 应在 09:45 左右，且与 `data/ai_trace/20261218.json` 的 `morning_today.opening` 一致；若 12-18 再发生延迟重跑，不得改写该文件。今日已发页面不回改。
