# 审计专项长期记忆（Horizon 东财依赖审计与同花顺优先整改）

> 维护者：库库（审计方）｜建立：2026-12-28｜性质：审计专项长期记忆，供未来交接。只追加不重写历史；旧结论作废保留原文并标日期与原因。
> 配套文件：审计规范 `docs/AUDIT_STANDARD_2026-12-29.md`（v2.7，2026-12-29 入库）；审计报告 `outputs/东财依赖审计与同花顺优先整改建议_2026-12-27.md`（v14）；待验收 `docs/AUDIT_ACCEPTANCE_2026-12-29.md`；仓库 `docs/PROGRESS.md`、`docs/OPEN_ITEMS.md`、`docs/TODO_2026-12-29.md`。
> 2026-12-29 隐私修订：按用户要求删除文中明文本机路径与注册表位置，不再保留原值。
> 2026-12-29 分工：审计专项记忆只在本文件维护，不写入 `docs/LONG_TERM_MEMORY.md`（已从主记忆移出）。

## 一、角色与边界

- 审计方是库库，Horizon 是 A 股早晚报系统；开发团队改代码，审计方只读核实、出报告与验收清单，不擅自改仓库代码、工作流、权限或可见性。
- 对外说明隐去产品名与部署位置；密钥不入库、不进日志；连板网是核心信源，每出口 IP 每天约 40 个题材页配额，禁止测试性抓取。
- 用户偏好：修改意见先回复说明再执行；分歧主动回话；拉取用 `--no-rebase merge`，不接受 rebase；保留原行尾；删除类先复核再执行；只追加不重写历史，作废结论保留标日期原因；两份记录冲突取更晚、带提交号的那份。
- 汇报语言：决策、口径、验收语言，不写代码细节；报数带口径（定义、分母、时点、单位）。

## 二、审计规范（必须遵守）

1. 事实与判断分离：日志/落盘/提交是事实，判断另说；区分「日志直接可见」与「开发自报（PROGRESS/TODO）」，后者标来源。
2. 提交说明不等于实现：读 patch/文件逐项核；验收项写「看什么字段、通过标准、失败处置」，未发生写「未触发」。
3. 失败路径合规不等于成功路径通过：例如凭证不可用时 `main_force_net` 留空并写 errors 只能判「失败路径合规」，成功分支须待凭证恢复后验。
4. 报告修订：头部写版本修订说明；正文旧句作废保留原文加删除线并标日期与原因；报告每次修订 `publish_artifact(overwrite=true)` 刷新同一路径。
5. 测试断言覆盖 ≠ 页面/推送渲染覆盖：新增断言后仍要看 HTML 与微信推送实际输出（无 None、无旧口径字样、无 KeyError）。
6. 旧结论引用前先核对最新用户决定；用户质疑口径时先承认并纠正，不辩护。
7. 不把「已写入仓库」说成「已生效」；生效时点、首轮与稳态差异要写明（如凭证恢复要等下一次晚报）。
8. 时间与版本以最新提交号为准；未核实项标「未验证/待实测」，不推测补齐。

## 三、口径红线与已定决定

- **只采用主力净额（2026-12-28 用户定）**：不采用资金净额；`main_force_net` 取不到就留空标「—」或整块不出并写 errors；页面不出资金净额列；`gnzjl` 只供涨跌幅与领涨股，第 7 列资金净额不解析、不落盘、不展示。
- **主力净额来源**：Financial API 与公开接口（data.10jqka）均无板块主力净额；A5/B2/C3 的主力净额只能由凭证 thsdk 板块接口提供；不得用 `gnzjl` 资金净额填 `main_force_net`；不同厂商主力净额不混算、不混排、不相加。
- **两条资金块不保留东财**：连板网 → 同花顺凭证主力净额兜底；同花顺层只有当日，3/5/10 日留空不补 0；自算列后续。
- **连板网内容不动**：题材池、主线追踪、涨停家数、人气榜、B2 `board_flow` 与 C3 `money_flow` 的连板网来源保持原样；本次「只采用主力净额」改动全在同花顺侧。
- 暂缓：B1 主营构成（同花顺无通道，维持东财 F10）；P2 五项（A7 行业分类、A8 股吧取消仅备查、B4 删死模块、C2 亚太开盘、A9 删死代码）；B2 3/5/10 日自算。
- 12-28 前不做 GitHub Actions 凭证预检，改当日实战验收。
- 人气榜不改（同花顺热榜 + 东财人气榜双源合并）；股吧已取消（仅请求头 Referer）。

## 四、审计错误与教训（含被用户/开发纠正）

| 时间 | 错误/偏差 | 纠正与教训 |
|---|---|---|
| 12-27 | 报告第零节第 4 条写「资金净额只能做降级：拿不到主力净额可退回资金净额」，第六节写「A5 主力净额列留空（资金净额照出并标口径）」 | 2026-12-28 用户纠正：决定是只采用主力净额；v13 已作废旧句并标原因；教训：旧口径残留会误导开发，发现即主动作废 |
| 12-28 | 上一轮回复沿用旧句「资金净额照出并标口径」 | 用户当场质疑；先承认、查报告原文、改口 v13；教训：引用旧报告前先核最新决定 |
| 12-27 | 报告称 `lianban_extra._EM_ULIST` 未使用、应删 | 开发复核实为外盘亚太报价在用（`_asia_kline_live`/`fetch_overseas`），事实有误，作废（12-27） |
| 12-27 | 报告称 `kpi_from_pools` 未启用 | 实际 12-22 起已启用为主源，更正 |
| 12-27 | 报告细节偏差 | 开发记录：A3 源标保留 `ths_finance`（未简写 `ths`）；A1 日期闸改「请求日==当日」；A4 新增 `seat_org_ratio`（机构专用席位数÷买卖席位总数）；B2/C3 页面文案未统一；C1 古井贡酒 60 日 +15% 基准待验 |
| 12-28 | 审计提出 C3 无直接单测、A5 无专门断言 | 日志核对确认；教训：测试覆盖缺口要显式写入报告并转人工核对 |
| 12-28 | 审计发现 4 项遗漏（单边为空不写 errors、昨日回顾显示、`theme_streak` 键名仍 `net`、晚报 HTML/推送未断言） | 开发 `caf5c02e` 补修；教训：字段删改要查全部消费端与渲染层 |
| 12-28 | 报告/验收表称「凭证在 Actions 未验证」 | 实际 12-28 晚报凭证 concept/industry 60s 超时、早报 HITHINK key 未配置；教训：验收要按实际分支记录，不写笼统「通过」 |

## 五、过往建议方案与结果

**报告 v14 的 10 项 P0（12-27 提，12-28 生效）**：A1 09:45 涨停/炸板池（Financial API → 公开 dataapi → 东财 push2ex）；A2 交易日（Financial API `calendar/trading-days` + 本地缓存）；A3 宽度 KPI（`limit-up-statistics` + 池对账）；A4 龙虎榜（`dragon-tiger-list` + `dragon-tiger-stock-institution` + `seat_org_ratio`）；A5 概念强度（涨跌列 gnzjl，`main_force_net` 只凭证）；A6 代码搜索（`meta/tickers/search` 名称全等 + 交易所限定）；B2 board_flow（连板网 → 凭证主力净额，仅当日）；B3 实时行情（`fetch_snapshot`）；C1 K 线（腾讯 → Financial API `historical?adjust=forward` → 公开 d.10jqka → 凭证 → 东财 → 新浪）；C3 money_flow（连板网 → 凭证主力净额 Top5，不降东财）。

**提交链**：`313bcf88`（P0 十项）→ `795795fe`（文档）→ `6e781fb7`（概念索引 dict 兼容、龙虎榜席位占比与对账落盘、thsdk 20s 超时+limit 100 重试、早报 HITHINK key 注入）→ `23f98a43`/`a2b30a75`（只采用主力净额，删资金净额降级分支与落盘列）→ `caf5c02e`（4 项补修：errors 按侧、昨日回顾文案、`theme_streak` 键名改 `main_force_net`/`latest_main_force_net`、晚报页面与推送断言）。

**12-28 验收要点**：早报 9 项 8 项通过、资金承载覆盖率仅过 `>0` 门槛且暴露 gate_shadow carrier 与 carry_mark 口径差异；晚报主验收通过但凭证超时致 `main_force_net` 全 null、concepts 0（已修）；A1 实际走 `ths_public`（HITHINK key 已补，待 12-29 09:45 验）；A2 12-29 仍被开盘快照短路，验收改 2027-01-01 元旦休市；C1 古井贡酒未对拍；C3 凭证失败块不出、errors 记 `ths main_force_net`。

**明日关注三档判定优化建议方案（审计方出具）**：2026-12-24 初版《明日关注三档判定优化落地方案_2026-12-24.docx》（针对晚报「明日关注」主线/活跃/蓄势三档，提三层架构：数据落盘＋代码筛查＋提示/约束模型，含评分卡、落盘规范、代码改造清单、自动回验、分期验收）；2026-12-29 更新为 v2《明日关注三档判定优化落地方案_2026-12-29.docx》（文件在 outputs/，未入库代码）：按 12-24 定稿总表、12-25 同花顺主力净额、12-26 复验「蓄势/补涨不调选择逻辑」、12-27 三态定线、12-28「只采用主力净额」与资金承载口径修订；把「现行冻结口径」与「待用户拍板变更」分开（蓄势位置门槛放宽、蓄势自建池/标签拆分、主线主攻混合池、补涨评分排序、活跃成交额硬门槛与 flag、主线观察、容量 3 条 vs 4 条，共 6 项待拍板）；回验改为复用现有 data/verify＋data/focus_ledger＋review_focus.py，不新建 focus_verify；新增实测证据：12-24/25/28 连续 3 期蓄势档为空、12-28 主线 4 条题材。状态：仅为审计建议，未改仓库代码；待用户拍板后方可进入开发。

**12-29 待验收（独立文档 `docs/AUDIT_ACCEPTANCE_2026-12-29.md`，9 项）**：早报开盘快照无 `f`、早盘强度空值只出「主力净额 —」、晚报 `strength_all`/`industry_all` 无 `net`、晚报页面与微信推送无「资金净额」、凭证与 errors（含单边为空按侧记）、昨日回顾板块净额、题材连续强度键名、连板网板块未受影响、全量 pytest 无 FAILED。

## 六、本地环境与工具（Windows）

- 项目根目录在本机（OneDrive 文档目录下；明文路径不入库，已于 2026-12-29 删除；**不是 git 仓库**，云端 bash 不能列目录；仓库写入走 GitHub 连接器）。历史副本目录同样不记录。
- 仓库：`kennyneverland/Horizon`，`main` 分支；连接器 `kuku_github`（`get_commit`/`get_file_contents`/`create_or_update_file`；`search_code` 对该私有仓库返回空或 incomplete，不要依赖）。
- 写仓库文档：`create_or_update_file` 需当前 blob sha，且必须提交全文（无 append API）；新建文档无需 sha。
- 审计报告：`outputs/东财依赖审计与同花顺优先整改建议_2026-12-27.md`，改后 `publish_artifact(overwrite=true)` 刷新同一路径。
- 用户日志：zip 上传到 `uploads/`，解压后 grep；**早报 = daily-summary（约 01:0x UTC 起）**，**晚报 = brief（约 10:30 UTC 起）**；搜 `main_force_net`/`gnzjl`/`source failed`/`strength`/`board_flow`。
- Python：用仓库自带虚拟环境（本机路径不入库）；系统 `python` 指向 sandbox 无 thsdk；`thsdk.auth()` 本地返回 True；cmd 中引号/竖线/`>`/`&`/`=`/反引号会破坏解析，复杂 Python 用 base64 单行 `python -c`。
- fuyao 文档：`web_fetch` 可访问 `fuyao.aicubes.cn`；总览 `log/_llms.txt`，各接口页 `log/_doc_*.txt`。已核实 Financial API 有 `prices/snapshot`、`prices/historical(adjust=forward)`、`historical-batch`、`calendar/trading-days`、`meta/tickers/search`、`limit-up-pool`、`limit-break-pool`、`limit-down-pool`、`limit-up-statistics`、`dragon-tiger-list`、`dragon-tiger-stock-institution`、`a-share-index/constituents/ths-index-list-by-stock`；**无板块主力净额**（`capital-flow` 仅个股、`index-capital-flow` 仅指数）、无海外指数、无主营构成。
- thsdk 实测：`asia_pacific_index_quotes()` 返回 8 条（澳、恒生、韩国综合、日经225、日经主连、新西兰、印度 Sensex、台湾加权）；`daily_capital_flows(['URFI885663'])` 仅当日 1 条。

## 七、Key 与凭证配置（只记名称与位置，不记值）

| 名称 | 用途 | 存放/注入 | 状态与注意 |
|---|---|---|---|
| `HITHINK_FINANCE_API_KEY` | Financial API（fuyao.aicubes.cn，请求头 `X-api-key`）：交易日历、涨停/炸板池、宽度统计、龙虎榜、代码搜索、K 线等 | GitHub secrets；`daily-summary.yml` 的 Run Horizon env 已注入（`6e781fb7`） | 12-28 本机实测可用：`calendar/trading-days` 返回 12 月 23 个交易日、`limit-up-pool` 12-28 53 行、`limit-break-pool` 16 行；12-28 早报曾报未配置，已补 |
| thsdk 凭证 | 同花顺凭证通道：板块主力净额（`concept_block_quotes`/`industry_block_quotes`）、亚太指数、K 线兜底等 | GitHub secrets 留存（不在文档/日志） | 本地 `auth()` 为 True；12-28 Actions 中 concept/industry 各 60s 超时（`main_force_net` 全 null）；`6e781fb7` 已加 20s 显式超时 + limit 100 重试，12-29 复核 |
| LLM / 推送 / 通知等既有 key | 早报选题与模型判断、微信推送、CI 失败通知（Server酱）等 | 仓库既有 secrets/配置 | 不在本审计文档记录，严禁把密钥值写入文档、日志或回复 |

**安全纪律**：密钥值不入库、不进日志、不进对外材料；对外隐去产品名与部署位置；GitHub 仓库可见性未拍板，不得擅自改。

## 八、关键文档索引与未结项

- 审计规范：`docs/AUDIT_STANDARD_2026-12-29.md`（v2.7，2026-12-29 入库；本地 docx 原件同名 v2.7，原 v2.6 保留不覆盖）。
- 建议方案：`outputs/明日关注三档判定优化落地方案_2026-12-29.docx`（v2，2026-12-29；初版 2026-12-24；审计方出具，待拍板项见第五节）。
- 报告：`outputs/东财依赖审计与同花顺优先整改建议_2026-12-27.md`（v14，含第零节红线、P0 清单、第六节验收口径、第七节待实测、第八节核实与偏差）。
- 待验收：`docs/AUDIT_ACCEPTANCE_2026-12-29.md`（独立文档，9 项）。
- 仓库文档：`docs/PROGRESS.md`、`docs/OPEN_ITEMS.md`、`docs/TODO_2026-12-29.md`、`docs/THEME_OPS_COLLAB.md`、`docs/THEME_OPS_MEMORY.md`、`docs/DECISION_2026-12-11_resonance_caliber.md`、`README.md`。
- 未结项/待实测：A1 09:45 盘中实时性；A2 2027-01-01 休市验收；A4 龙虎榜就绪时点与 institution 秒限额；C1 古井贡酒 60 日 +15% 对拍；C3 凭证恢复后的成功路径；thsdk 在 Actions 可达性；B1 主营构成；P2 五项；`is_laggard_broken`；CI 失败通知真实触发。

## 九、审计规范版本记录（2026-12-29 追加）

- v2.7（2026-12-29，入库 `docs/AUDIT_STANDARD_2026-12-29.md`，提交 `f41bedb7`）：第三节新增第 8～13 条（提交说明≠实现、失败路径合规≠成功路径、断言覆盖≠渲染覆盖、「已写入仓库」≠「已生效」、旧结论先核最新决定、时间版本以最新提交号为准）；第九节新增第 18～21 条（只采用主力净额等口径红线）；第十一节新增第 12～17 条（审计侧错误与教训）；新增第十三节「审计专项长期记忆」。v2.6 及以前版本修订说明在文首保留。
- 仓库版为 Markdown，已按隐私要求去除本机路径、注册表位置与密钥存放位置，密钥只记名称。
