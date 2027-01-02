# 题材管理优化团队长期记忆（交接版）

> 建立 2026-12-26。用途：本专项换人、换会话时，读完本文件即可接手。
> 规则：只追加不重写；作废结论保留并标日期与原因；冲突以更晚、带提交号者为准；已发页面不回改。
> 配套必读：`docs/THEME_OPS_PLAN_2026-12-26.md`、`docs/HANDOFF_THEME_OPS_2026-12-26.md`、`docs/THEME_OPS_MODEL.md`、`docs/THEME_OPS_COLLAB.md`、`docs/REVIEW_2026-12-26.md`、`docs/OPEN_ITEMS.md`、`docs/TODO_2026-12-26.md`。主团队通用准则见 `docs/LONG_TERM_MEMORY.md`，本文件是专项版，不替代它。

## 一、专项定位

### 1.1 目标与范围
- 目标：题材「有哪些、叫什么、属于谁、能不能用、值多少」。
- 范围（六块）：`theme_pool` 轮转与请求预算；`theme_keywords` / `theme_aliases`；主线映射与覆盖率；同花顺概念桥接；回看指标与闸门影子；落盘月检。
- 不做（红线）：不为宽泛题材做合并口径；不自动改名（只靠 alias 承接）；未标注 strength 不参与权重；已批量豁免的 692 个非题材分类标签不逐条补；不改仓库可见性。

### 1.2 分工与文档
- 本专项由题材管理优化协同团队负责；Horizon 主团队（日常早报 / 晚报 / 共振 / 新闻筛选 / 回验模型）只知会。
- 跨专项改动（`gate_shadow`、`theme_picker`、候选链路、共振块、已发早晚报、工作流）先经用户确认；工作流默认不擅自改，确需改先出最小 diff 经确认。
- 文档双写：`THEME_OPS_COLLAB.md`（跨团队协同对齐）+ `THEME_OPS_MODEL.md`（统一记录，口径 / 进度 / 待办编号 / 验收以 MODEL 为准）。同一轮同步、分别提交；主团队补记须注明。
- 记账约定：成果写「二、成果/进展」，写清做了什么、提交号、生效时点与验收方式；待验收 / 待办 / 待拍板只在第四节维护。

### 1.3 汇报与表达
- 用决策 / 口径 / 验收语言，不写代码细节；报数必须带口径、分母与上限。
- 覆盖率三条口径不得混报，必须同时报分母与上限；「在册 / 可达 / 实际用到」不混。
- 判断与事实分离；结论先行；审计第一原则是事实与观点分离（ST 领涨、负净额领涨属市场事实，不得要求删除）。
- 用户给定措辞逐字保留；对修改意见有疑问必须先回复说明再动手；审计意见逐条表态，认可与不认可分别说明。
- 面向读者的文案不暴露设计逻辑，不用「台账」等读者看不懂的词。

## 二、环境与操作（踩坑最多）

### 2.1 仓库与拉码
- 真实 git 仓库：`<仓库根>`（Horizon 仓库本机目录，路径不入库，以 `git rev-parse --show-toplevel` 为准）（main 分支，已推送）。
- 会话绑定的 `<会话目录>`（本机 OneDrive 资料目录）**不是仓库**，不要在里面改代码。
- 拉码：`git fetch origin && git merge origin/main`；本机 git 旧版无 `--no-rebase` 选项，**严禁 rebase**。

### 2.2 本机执行（Windows cmd）
- `local_exec_command` 对面是 cmd：列目录 `dir`、看文件 `type`、串联 `&&`、删文件 `del`；不要写 `ls` / `cat` / `$(...)` / 反引号 / `ForEach`。
- 管道 `|`、括号、重定向 `>`、`&` 在 cmd 里会被拆；多行逻辑一律落成 `_kuku_*.py`（`local_write_file` 写），用 `.venv\Scripts\python.exe` 跑，跑完 `del`。
- 看中文用 `type` 或 PowerShell `Get-Content -Encoding UTF8`；`for %c in (...) do ...` 可用。
- `local_device_no_reply` 表示设备未回执、结果未知：先核实状态再决定是否重试；重试一次通常成功。

### 2.3 文件与校验
- **后续改文件必须保留原行尾**，避免把 CRLF 整体换成 LF 造成整文件 diff；仓库统一 LF 与 `.gitattributes`。
- 改代码后：`scripts/version_table.py --write` 再 `--check`。
- 常用测试：`tests\test_workflow_contract.py`、`tests\test_request_budget.py`、`tests\test_request_budget_run.py`、`tests\test_theme_picker_ths.py`、`tests\test_theme_pool_names.py`、`tests\test_theme_aliases_writer.py`。

### 2.4 Secrets（不入库、不写日志）
- `HITHINK_FINANCE_API_KEY`（同花顺 Financial-API，涨停池主源）、`THS_USERNAME` / `THS_PASSWORD`（thsdk）、`DASHSCOPE_API_KEY`、`HORIZON_WEBHOOK_URL`、`GITHUB_TOKEN`、`OSS_*`、`TAVILY_API_KEY`、`LWN_KEY`、`OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY` / `DEEPSEEK_API_KEY`。
- 本地无 Key 时不要强行联网验证。

## 三、数据源与落盘

### 3.1 抓取纪律
- lianban（连板网）为主源、专有不可替代；每趟（新 runner / 新出口 IP）预算 40 次（含列表页 1 次）；计数 `data/request_budget.json` 按 `GITHUB_RUN_ID` 分趟，换趟从 0 起。
- 不许测试性抓取，抓前严禁试探配额。
- 列表页撞预算按正常收工 `exit 0`，不得报错退出。
- 抓题材页按文本定位排序，不假设每页 12 只成员；脚本拿到数据才写，并与旧缓存合并，避免误删已抓题材。
- 缓存超 7 天不降级，直接留空并打 WARNING；不补 0、不用旧数据凑数。
- 东财尽量替代；push2 不重试；同花顺失败 → 东财 / 腾讯兜底；取不到留空标「—」并打 WARNING。
- 轮转协作：用户换 IP 后说「开始」→ 抓取 → 等用户说已打开 Clash 再推送 → 推送完提示换 IP；长时间被封须告知用户。

### 3.2 关键落盘文件

| 文件 | 内容 / 口径 | 写方与说明 |
|---|---|---|
| `data/theme_pool/pool.json` | lianban 题材池 759 题材 | 轮转抓取写入，含人工补丁 |
| `data/theme_keywords.json` | 主题词表，带 `data_as_of`（北京日期） | `scripts/mine_theme_terms.py`，每周日步骤重算 |
| `data/theme_aliases.json` | 168 组 = 英文 overlay 129 + 自举 36 + 显式 3 | `scripts/build_theme_aliases.py --apply`（12-24 补写方） |
| `data/concept_cache.json` | 成员反推概念 | — |
| `data/ths_concept_members.json` | 同花顺 488 块成员（含 90 个行业） | 概念桥接底表 |
| `data/stock_flow/<日期>.json` | 主力净额（东财 → 同花顺） | `post-market.yml` 提交清单已含该目录 |
| `data/request_budget.json` | 请求预算计数，按 `GITHUB_RUN_ID` 分趟 | 40/趟 |
| `data/mainline_map.json`、`data/mainline_alias.json` | 主线映射与人工确认边 | 主线覆盖率分母 759 |
| `data/resonance_shadow/<date>.json` | 共振边缘带观察落盘 | 待建（12-26 待办第 6 项） |
| `data/theme_pool/_patches.md` | 人工补丁登记 | `_code_supplement.tsv` 7 条待独立复核；`_pcb_full.tsv` 仅留档不进判定层 |

## 四、已拍板口径与结论（按时间，只追加）

| 日期 | 事项 | 口径 / 结论 | 提交 |
|---|---|---|---|
| 2026-12-17 | 蓄势 / 主线低位补涨筛选 | 只保留 60 日涨幅 ≤30% 等条件；`from_high` 只回填展示、不筛选 | — |
| 2026-12-19 | 双文档分工 | COLLAB 协同对齐、MODEL 统一记录，同步分别提交 | — |
| 2026-12-21/22 | 物理AI 合成口径 | 并集「多模态AI + 无人驾驶」，reference 档，见 4.1 | `4bf589c` |
| 2026-12-24 | 第 14 项 theme_aliases 补写方 | 168 组 = 英文 129 + 自举 36 + 显式 3 | `b8bbe0d9` |
| 2026-12-24/25 | theme-pool 请求预算 | 按 `GITHUB_RUN_ID` 分趟；12-25 三趟 03:58 / 04:26 / 04:58 各独立 run_id、各自 0→40/40 已验收 | `0134c139` |
| 2026-12-26 | 共振 v3 转正判定 | 判据③ 5 日延续 27/468=5.8% < 60%，不转正，继续影子观察，不切 `streaks` | 无代码改动 |
| 2026-12-26 | 共振参数回顾 | 基线 5 日延续 0/11；维持 `C_RESONANCE=0.1`、`C_WATCH=0.05`、`M_FLOOR=8`、`N_MAX_FOR_C=150` | 无代码改动 |
| 2026-12-26 | 蓄势 / 主线低位补涨回验 | 样本 6 / 7 只，次日涨停率 0%，平均 -0.83% / +1.66%；`verify` 未落盘中高低点，最大回撤无法按原口径算；不调选择逻辑 | 无代码改动 |
| 2026-12-26 | 新闻筛选配额驱动 | 判据① 财经要闻填充率 ≥5/8 未过（5 天仅 12-18 达 7/8），不启用，顺延 2027-01-02 双周复盘；阈值不放宽、不凑数 | 无代码改动 |

### 4.1 物理AI 合成口径（`4bf589c`，自 12-22 盘面回验起生效）
- 前因：同花顺没有「物理AI」独立概念板块，新闻与盘面常提物理AI，lianban 物理AI 题材池仅 89 只、覆盖不了该概念，故用同花顺并集口径代表。
- 口径：同花顺并集「多模态AI + 无人驾驶」531 只；物理AI 题材池 89 只；覆盖率 52.8%、倍数 5.97x；近 3 个交易日涨停反查命中 17/130，其中 13 家不在物理AI池内。
- 定位：宽度超过 main 的 2.45x 上限，按 reference（参考档）使用，不进入主读数排名，不合并进主口径、不改主线。
- 验收：实际解析结果 `concept=多模态AI+无人驾驶`、`board_members=531`、`ratio=5.97`、`tier=reference`；相关测试与映射键校验通过。
- 端侧AI：暂不写入；等 lianban 抓到成员后再计算覆盖率与涨停反查。

### 4.2 覆盖率三口径（报数必带）
1. 晚报主线强度：矩阵行 → 同花顺概念 / 行业（概念池命中 10/13，12-18 复算 6/9，缺海南、电力，地产链靠行业池）。
2. 题材池 × 同花顺成员表：同名命中与映射合计口径，分母 759。
3. 主线映射 `mainline_map.json`：在册 / 当日可达 / 实际使用三值分列，上限 = 矩阵当天行数。

## 五、踩过的坑（团队共同记忆）
1. 请求预算按自然日累计 → 同日第二趟被拦；已改按 `GITHUB_RUN_ID` 分趟（`0134c139`）。
2. 列表页撞预算曾 `exit 1` → 已改正常收工 `exit 0`。
3. `theme_aliases` 读活写死 → 已补写方（`b8bbe0d9`）。
4. workflow 提交清单漏 `data/stock_flow` → 已补（`c9186f99`）。
5. 本机旧版 git 无 `--no-rebase` → 用 `git fetch origin && git merge origin/main`。
6. CRLF 整体转 LF 造成整文件 diff → 改文件必须保留原行尾，仓库统一 LF 与 `.gitattributes`。
7. cmd 里管道 / 括号 / 重定向 / 反引号破坏解析、`python -c` 多行失败 → 多行逻辑落 `_kuku_*.py`。

## 六、提交账（12-24 ~ 12-26）

| 提交 | 内容 | 日期 |
|---|---|---|
| `4bf589c` | 物理AI 并集口径（reference 档） | 12-21/22 |
| `0134c139` | theme-pool 预算按 `GITHUB_RUN_ID` 分趟、列表页撞预算 exit 0 | 12-24/25 |
| `b8bbe0d9` | 第 14 项 theme_aliases 写方（168 组） | 12-24 |
| `c9186f99` | `post-market.yml` 提交清单加 `data/stock_flow` | 12-24 |
| `f520c3e6`、`d8e78490`、`82c8ee09`、`6d8e428b`、`3eed0b74` | 排期与文档 | 12-24 |
| `0aa548c0` | 补 12-24 承接项 | 12-25/26 |
| `930e609d`、`a73ca5f2`、`7c6d9e06` | 两份专项文档补记 | 12-26 |
| （本文件） | 新增 `THEME_OPS_PLAN_2026-12-26.md`、`HANDOFF_THEME_OPS_2026-12-26.md`、`REVIEW_2026-12-26.md`、`THEME_OPS_MEMORY.md` | 12-26 |

## 七、未完成与下一步

### 7.1 12-26 待办（截至本文件建立时均未完成）

| # | 事项 | 口径 / 验收 | 状态 |
|---|---|---|---|
| 1 | CI 失败通知 | workflow 失败时推送；不阻断主流程 | 待做 |
| 2 | `backfill.py`（D+1/D+3/D+10 宽表）+ `verify_watchlist.py` 接 workflow | 脚本产出宽表；workflow 内定期跑 | 待做 |
| 3 | 「资金承载」标注上版式 | 上版式后复算覆盖率并回写 PROGRESS §18 | 待做 |
| 4 | 三态判据定线（new 20%–50%、none 40%–70%、adverse 5%–20%） | 按 3–5 天均值定线，先落盘再启用 | 待做 |
| 5 | `theme_pool` 成员 60 日线缓存（iFinD 取数落盘） | 缓存到位后才做 `is_laggard_broken`；覆盖 `theme_pool` 成员 | 待做 |
| 6 | 共振边缘带复核观察模式落盘 `data/resonance_shadow/<date>.json` | 字段 date / concept / C / m / N / threshold_verdict / model_verdict / model_reason；不改阈值不改档位，攒 10 个交易日再定 | 待做 |
| 7 | `tradability` 12-24 读数补记或说明未取数原因 | 观察项，不开发 | 待做 |
| 8 | 12-25 未完成四项（新闻筛选配额驱动复盘、共振 v3 判定、参数回顾、蓄势/补涨回验） | 已由协同团队复验并写结论，无代码改动 | 已完成（复验） |

### 7.2 跨日验收与待拍板
- 12-28（周一）早报：关联个股昨日主力净额命中；12-28 晚报：蓄势补位 `from_high` 生效；12-28 晚报后核 `data/stock_flow/2026-12-28.json` 仍为 `source=ths`；12-29 早报核昨日净额命中；5 日净额约 2027-01-04 晚攒满。
- `data/market_history/2026-12-25.json` 的 `strength_all.main_force_net` 是否回填：12-26 已拍板不回填，以 10.1 为准。
- 待补项：12-21～24 早报逐条七维度内容评分；`focus_themes.reason` 逐条语义有效性抽检。

### 7.3 12-27（周日）排期
- 月度全量桥接（theme-crosswalk 10:00）+ 落盘月检（`data/size_log.jsonl`）+ 文档收敛收口（原则与口径 + 当前状态自动生成）。
- 每周日 9:00 题材库索引更新（自动）。

### 7.4 长期跟踪
- 主线映射覆盖率：目标 ≥70%；12-24 实跑在册 211/759=27.8%、当日可达 84/759=11.1%、实际使用 97/759=12.8%，矩阵 15 行；每周新行建映射、每周复核。
- `theme_aliases` 新表观察一周（早报召回 + 晚报共振别名匹配），看是否误并。
- 月度维护：每两周刷成员表与桥接、每月清下架残留、每月 27 日落盘月检。
- 三项复验（共振 v3、共振参数、蓄势/补涨）继续攒窗口，样本足够再回看；端侧AI 等 lianban 抓到成员后再算覆盖率与涨停反查。

## 八、新接手五步
1. 读本文件与 7 份配套文档（见文首清单）。
2. 核对真实仓库路径与 `git log` 最新提交，确认本地 main 与 `origin/main` 同步。
3. 跑 `scripts/version_table.py --check` 与常用测试，确认环境可用。
4. 按 7.1 待办 1→6 顺序逐项做，每项单独提交；动判断层项单独一轮；工作流改动先出最小 diff 经用户确认。
5. 完成后回写 `OPEN_ITEMS.md`、`TODO_2026-12-26.md`、`THEME_OPS_COLLAB.md`、`THEME_OPS_MODEL.md`，并在本文件「变更记录」追加一行。

## 九、变更记录（只追加）
- 2026-12-26 建立本文件（题材管理优化团队长期记忆交接版）。
- 2026-12-26 修订：删去行尾约定中的责任归属表述，避免新接手方误解无需处理。


## 十、专项台账补编（2026-12-26 按最新进展更新）

> 本节把三条早期长期记忆（未排期挂项与观察项、同花顺热榜/成员口径与依赖边界、结构盘点）按 12-24～12-26 仓库最新记录更新后入档；旧值保留并标日期，冲突以新值为准。

### 10.1 未排期挂项与观察项
- 成员表覆盖 ≥95%：仍卡在扩 `ths_theme_map.json` 映射（有映射但无成员为 0），需单独拍板；12-19 口径概念覆盖 61.8% / 行业 81.1%。
- 题材权重与 lianban heat 合并口径：仍未定，先确认 heat 语义；权重现为十日落地阶梯 `LADDER (6,1.0)/(4,0.6)/(2,0.3)`、`OVERHEAT_WINDOW=2`。
- `complete=False` 的 141 个题材成员不完整：待统计（12-12 口径，未变）。
- 新题材混入分类标签（定增股、控制权变更）：待并入批量豁免（已豁免 692 个分类标签不逐条补）。
- `focus_themes` 蓄势档为空：12-26 已核实——`data/focus_themes` 15 个落盘日（12-07～12-25）中 13 天有「潜伏」桶（每日 1–4 只），仅 12-24、12-25 两日没有；「为空」不是常态，最近两日为空的原因未查（模型当日未选或上游无候选），待核。
- `mainline_map.json` note 写 16 行实为 33 行：12-26 已核实可销项——note 内已自带更正「上文『固定 16 行』…为 12-06 时点记录，已过时」，并记 12-19 更新（39 条线、212 个挂载、207 个有效题材名，分母 759）；当前文件 `lines` 42 条（12-26 实测）；`MAINLINE_MAP_GAP.md` 顶部横幅已于 12-19 更新。
- 结构事实表新鲜度列：随抓取更新，仍在。
- 观察项：热榜 fresh/warming 周对照（`FRESH_MAX_AGE_DAYS=5`、`WARMING_MAX_AGE_DAYS=20`），含冰雪产业×旅游，仍在 12-27 周验收表。
- 明确不做：不调 C 阈值、不加第四个共振指标、不回改历史 `theme_streak`、不用加权打分、不做盘中轮询/实时告警网关/组合映射表；12-26 复验再次确认共振四项参数不改。
- 12-26 用户拍板两条：`data/market_history/2026-12-25.json` 的 `strength_all.main_force_net` 不回填（12-25 保持空值，自 12-28 晚报起按同花顺口径连续记录，5 日窗口预计 2027-01-04 攒满）；12-26 六项开发项（CI 失败通知、`backfill.py`+`verify_watchlist.py` 接 workflow、资金承载上版式、三态判据定线、`theme_pool` 成员 60 日线缓存、边缘带观察落盘）移交题材管理优化协同团队。

### 10.2 同花顺热榜与概念成员口径、依赖边界
- 热榜：接口 `dq.10jqka.com.cn` 需 UA+Referer，固定 20 条，type 只认 concept/industry；`hot_tag` 判「新鲜度」不是「资历」，连续在榜越久越不优先，`age_days` 缺失或 ≤5 为 fresh、6–20 warming、>20 stale；Top N 永远按接口 order 取，不按 presence 重排后再截断；热榜只读成员表不写，取不到不扩容、不用旧快照。
- 成员表：`strength` 一律留空、不自动分档（关键词规则会漏核心票），统计按全量成员。
- 成员表规模（更新）：12-21 按 `ths_block_catalog` 390 个官方概念逐一对 `stock_concepts` 反查，补 143 个缺失概念，共 471 块，官方概念覆盖 387/390（剩沪股通、融资融券、深股通 3 个无个股概念页记录，留空不硬造）；12-23 重抓 90 个行业块，现 `data/ths_concept_members.json` 共 488 块，90 个行业块无重复个股、按 `stock_concepts` 5382 只口径覆盖 5382/5382；智能座舱经个股概念页反查补 174 只，不再依赖 thsdk 在线认证。
- 共振依赖边界：共振块题材归类不依赖 lianban（概念侧遍历成员表，成分股 ∩ 当日涨停代码算 m）；补一个概念成员表次日自动生效、不需要映射表；概念侧自给面 = 成员表概念数。
- zt_pool（更新）：12-22 涨停池主源切同花顺 Financial-API（`f2293af`），东财兜底，`source=ths_finance`，12-23 起生效；每日两源对照写 `data/zt_pool_compare/<date>.json`；切换日之前的旧文件不回填。
- 物理AI 并集写入 `composite` 与 `width_note.cover`，`theme_next_day` 回验按并集成员取数；端侧AI 测试并集（AI眼镜 195 + 智能座舱 174 + 智能音箱 62 + 智能穿戴 242，去重 445 只；12-17 涨停池 48 只命中 9 只），仍缺端侧AI 题材池成员，暂不写合成映射。

### 10.3 题材管理结构盘点
- 题材来源 9 类：lianban 题材库、主线矩阵、同花顺概念库、同花顺热榜、同花顺 F10 个股概念、东财行业、人气榜、涨停反推题材、同花顺全量板块目录。
- 脚本：61 个中 33 个与题材相关，12-12 盘点 17 个零引用；12-20 ⑧ 四模块处置收口——`concept_source`、`theme_alias`、`focus_ledger`、`zt_pool` 均有实际调用方，结论均保留，旧「零导入 / 零引用即删」名单失效，不得照旧名单删。
- 分片不是备份：`theme_index.json.gz.b64` 与 `stock_concepts.json.gz.b64` 各有 `.p2/.p3/.p4` 四片，是切块分片（zlib+base64，不是 gzip），删任一片读坏。
- 人工补丁：`_code_supplement.tsv` 7 条（`build_theme_pool.py` 会读），12-19 已用 `data/stock_codes.json`（5581 只）逐条核对 7/7 一致、无需修改；`_pcb_full.tsv` 179 只，无脚本读、无来源时间，仅留档不进判定层；`data/theme_pool/_patches.md` 已补录 8 行。
- 词表：`theme_keywords.json` 759 题材中 633 个能出词表，126 个属固有覆盖上限；人工文件 `theme_keywords_manual.json` 37 组；12-24 起 `theme_aliases.json` 168 组（英文 129 + 自举 36 + 显式 3）。
- 资金承载：P0-3/P0-4 查证结论是上游题材页把沾边当成员，用户裁决不收紧主营剔除、改为标注「资金承载」；字段只落日志与回填字段（enricher 第 1131 行），上版式待做（12-26 待办第 3 项），只记指标不改排序。
- 主线映射（更新）：`mainline_resolve.py` 现算 + `mainline_alias.json` 人工确认边；`align_mainline_lines.py` 已废弃不要跑。旧值 12-12 RESOLVED 99/759=13.0%；12-19 在册 207/759=27.3%、矩阵 14 行；12-24 在册 211/759=27.8%、当日可达 84/759=11.1%、实际使用 97/759=12.8%、矩阵 15 行；目标 ≥70%，上限受矩阵当天行数约束。
- 概念索引扩容（更新）：12-19 用户裁定扩容，21:24 抓取完成，索引 1411→5382（目标 5387，5 只失败），crosswalk 重建 pair_count 2,144→19,146。

- 2026-12-26 追加第十节：三条早期记忆（未排期挂项与观察项、热榜与成员口径、结构盘点）按最新进展更新入档。
- 2026-12-26 核实并回填 10.1 两项：mainline_map.json note 已自带更正（lines 42 条）；focus_themes 潜伏桶 13/15 日有样本，12-24、12-25 两日为空。


## 十一、与主团队的协作约定（源：`THEME_OPS_COLLAB.md` 第五节，2026-12-26 补全入档）

- 本专项由协同团队负责；主团队只按 `THEME_OPS_COLLAB.md` 了解进展，不主动改动本专项内容。
- 双文档分工：`THEME_OPS_COLLAB.md` 用于跨团队协同和对齐；`THEME_OPS_MODEL.md` 用于 Horizon 项目统一文档记录，两边同步更新；口径、待办编号与验收以 MODEL 为准，两边不一致先改 COLLAB 对齐 MODEL。
- 涉及 `gate_shadow`、`theme_picker`、候选链路、共振块、已发早晚报的改动，先经用户确认，不擅自改。
- 工作流文件默认不擅自改；已排期任务明确要求改时，先出最小 diff 经用户确认，只改目标文件的目标步骤，不改其他工作流、触发条件、权限或分支保护。
- 专项运行出问题时，主团队按用户意见不直接动手，对照 COLLAB 记录、反馈给用户与协同团队。
- 原记在主团队待办的第三批 ⑦、⑨ 以 COLLAB 为准，主团队不再另记一套；专项新进展以双文档为准。
- 主团队补充留痕：两份文档归专项团队维护；主团队补充时在改动处标明「【主团队补记 日期】」及原因，不越权改专项内容；涉及跨专项改动先经用户确认。
- 专项约束：⑦ 只动数据管道不改候选逻辑；`theme_keywords` 生成必须写 `data_as_of` 并打日志记录新增 / 删除组数与词数；`theme_aliases` 只收有据可查的别名、不做自动同义合并；lianban 配额不许测试性全量抓取（配额口径 12-22 已修正为每趟 40 次，见第三节）；一次只改一处、动判断层的项各自单独一轮；阈值不动；只追加不重写历史；不 rebase；不擅自改仓库可见性、分支保护；无法本地核实的（Actions 日志 / 推送）如实说明。
- 2026-12-26 追加第十一节：把 COLLAB 第五节的「与主团队的协作约定」全文口径补入长期记忆文档。


## 十二、两类文档的区别与下一步依据（2026-12-26 用户交代）

- **主团队文档（只读，本专项不动）**：`docs/OPEN_ITEMS.md`、`docs/TODO_2026-12-26.md`、`docs/PROGRESS.md`、`docs/HANDOFF_*.md`。它们记的是主团队（早报 / 晚报 / 共振 / 新闻筛选 / 回验模型）的待验收与待办，用来了解背景与接口，**不得修改**，也不作为本专项排工的依据。
- **本专项文档（下一步工作看这里）**：`docs/THEME_OPS_PLAN_2026-12-26.md`（专项待办与排期）、`docs/THEME_OPS_MODEL.md`、`docs/THEME_OPS_COLLAB.md`、`docs/THEME_OPS_MEMORY.md`（本文件）、`docs/REVIEW_2026-12-26.md`。决定下一步做什么、做到什么程度、怎么验收，一律以本专项文档为准。
- 两类文档内容可能重叠（例如跨日验收、tradability 读数），重叠部分不改主团队文档，本专项只在自己文档里引用或注明「见主团队文档」，不双写两份口径。
- **2026-12-26 晚用户交代（逐字）**：「主团队对共振 v3 转正、共振参数回顾、蓄势/主线补涨回验进行了验收，但我认为这三项应当由你负责，请你重新验收这三项，并完成以下这些未完成工作：12-26 开发项：CI 失败通知、backfill.py+verify_watchlist.py 接 workflow、「资金承载」上版式、三态判据定线、theme_pool 成员 60 日线缓存、边缘带观察落盘。」
- 由此确定：① 三项（共振 v3 转正、共振参数回顾、蓄势/主线低位补涨回验）由本专项**重新独立验收**，主团队已写的结论只作参考，不作为本专项验收结论，冲突时以本专项复验为准并写明差异；② 12-26 六项开发项由本专项完成；③ 两者均记入本专项文档（THEME_OPS_PLAN / REVIEW / MODEL / COLLAB），不回写主团队待办文档。
- 2026-12-26 追加第十二节：区分主团队文档与本专项文档，明确下一步以专项文档为准，并记入用户当晚交代（三项重新验收 + 六项开发）。


## 十三、同花顺 Financial API 与 theme_pool 60 日线缓存（2026-12-27 更正）

- **更正此前表述**：不是 iFinD 连接器没有批量入口，也不是只能走腾讯；仓库 Secrets 已配置 `HITHINK_FINANCE_API_KEY`，`post-market.yml` 的 Build the brief 一步已注入。同花顺优先原则不变：能用同花顺 Financial API 就用同花顺，腾讯只作兜底。
- **接口**：`GET /api/a-share/prices/historical-batch`，请求头 `X-api-key`，`thscodes` 最多 10 只（`.SH/.SZ/.BJ`），`interval=1d`，`start/end` 毫秒时间戳，`adjust=forward` 前复权；返回 `date_ms/open_price/high_price/low_price/close_price/volume/turnover`。前团队 2026-12-27 实测：600 只真实成员分 60 批用时 10.3 秒全部成功；200 只与腾讯前复权最新日期/收盘 200/200 一致。
- **旧缓存失败根因**：不是单纯超时。腾讯主源约 1086 只后被限流，剩余约 4300 只每只仍要空等腾讯 8 秒、同花顺 5 秒，必然拖过命令时限；旧脚本无断点、无分批、无时间预算，只在全部跑完后写一次文件。
- **脚本改造**：`scripts/cache_theme_pool_60d.py` 改为同花顺批量主源（逐条 `source=ths_financial`），仅当同花顺某批失败（非 0 code、429 退避 3 次仍失败、超时）时对该批逐只走腾讯前复权（`source=tencent_qfq`）；每 200 只原子落盘；当日已有 60 根跳过；`--batch` 默认 1200 只、`--budget` 默认 900 秒；429 退避 1.5 秒、连续 3 次停止并落盘；Key 缺失或 code=2001 立即非 0 退出，不静默降级。
- **工作流**：新增 `.github/workflows/theme-pool-60d.yml`，北京时间 15:30 / 16:10 两趟，job 超时 15 分钟；Key 只注入跑脚本那一个 step 的 env；单 job 内按 `--batch 1200` 多趟续跑补齐全量，再提交缓存。版本表与 workflow 契约已同步。
- **统一分母**：以 `theme_pool` 成员去重为唯一分母；当前 pool 去重 5388 只，`stock_concepts` 5382 只，差 6 只：002689 远大智能、002936 郑州银行、300984 金沃股份、301088 戎美股份、605166 聚合顺、688129 东来技术。名单待产品确认后写入口径说明，不自动补数。
- **当前状态**：本地缓存仍为旧版 1089/5388（腾讯来源），待 CI 首跑 `--limit 50` 验证 Key 后全量刷新；首跑日志要求 `source=ths_financial` 计数大于 0，若全是 `tencent_qfq` 即说明 Key 未注入。
- **2026-12-27 19:15 验收更新**：CI 首跑 `--limit 50` 成功（5 批 50 只，`source=ths_financial=50`，无兜底，Key 注入正常）；随后全量跑因 GitHub runner 单批约 1.8 秒，15 分钟超时被取消；改为并发 2 + 超时重试 1 次后全量完成：`covered=5388/5388`、`missing=0`、`short=20`、`ths_financial=4349`、`tencent_qfq=1039`（旧版当日缓存续用）、`429=0`，远端缓存提交 `e674d423`。20 只不足 60 根的新股单列 `short`，不参与 `is_laggard_broken`；次日全量刷新会把 1039 只旧腾讯来源换回同花顺。
- **2026-12-27 19:21 补抓 002689**：远大智能 F10 补抓成功，11 个概念；`stock_concepts` 5382→5383，`theme_crosswalk` 重建后 `pair_count` 19,150→19,166。统一分母仍为 `theme_pool` 5388 只，差异缩为 5 只（002936 郑州银行、300984 金沃股份、301088 戎美股份、605166 聚合顺、688129 东来技术），均为 12-19 F10 重试仍无概念数据；保留在 `theme_pool` 与 60 日线缓存，概念标签留空，不参与依赖概念标签的统计。
- **2026-12-27 19:30 工作流微调**：按提醒把 `--budget` 默认 900→660 秒，低于 job 15 分钟超时；`theme-pool-60d.yml` 改为每趟结束先提交已落盘部分，并保留 `if: always()` 的最终提交步骤，避免后续趟被超时杀掉时丢进度。今日缓存中 1039 只仍为旧腾讯来源（`stale`，占 19.3%），口径已抽样一致；下个交易日核查这 1039 只是否换回同花顺，若仍为腾讯来源再查跳过逻辑与刷新日期。
- **2026-12-27 19:45 边缘带模型判定审计整改**：按审计把 `resonance_shadow.py` 从 `Record the market history` 拆成独立 step `Record resonance shadow`，只在该 step 注入 `DASHSCOPE_API_KEY`；脚本落盘新增 `model_called`/`model_error`（逐条也记 `model_called`），缺 Key 打印 WARNING，不再把假维持混入样本。CI 用 `--date 2026-12-25` 重跑成功：`model_called=true`，7 条均由模型返回，云办公判「升级」，其余 6 条「维持」；12-25 覆盖提交 `eee52e5d`，可作为 10 日观察首日。
- **2026-12-27 资金承载覆盖率自动化与 12-28 截止**：`compute_gate_metrics.py` 支持 `--date`，覆盖率按当日早报实际渲染的题材×个股 carrier 行计算（分母 = 当日 morning_history 对中 gate_shadow 判 carrier 的行；分子 = 当日早报文本标注出现次数）；`scan_files` 含 hits=0 文件。早报 workflow 在 `Run Horizon` 后固定跑 `Compute gate metrics`，只写 `data/gate_metrics/<date>.json`，失败只告警不挡出报，`data/gate_metrics` 纳入 archives 提交。12-27 自检 `--date 2026-12-25`：`carrier_rows_total=43`、`labeled_rows=0`、`scan_files=2`，链路通。**12-28 早报后验收**：`labeled_rows > 0`，覆盖率按 carrier 行；不到 100% 先查画像缺失（enricher「画像缺 N 只」），属数据覆盖问题不算版式缺陷；核对后回写 PROGRESS §18 与专项文档。

## 十四、12-27 复核：12-26 六项完成情况、遗留与 12-28 待验收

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
- **2026-12-27 晚即时补做**：三态 `last_5d_mean_pct` 改取 `rolling[-1]`（21.38/65.76/12.86，原 22.02/62.54/15.44 作废）；4 个脚本离线 pytest 补齐（`tests/test_ops_scripts_1227.py`）；workflow 契约补锁 `Backfill and verify watchlist`、`Record resonance shadow`；版本表同步 `digest_rules.py` 哈希。
- **2026-12-27 夜：theme-crosswalk 自动运行失败已修**：自动任务恢复缓存时命中旧缓存 `stock-concepts-51770813666`（1000 只、0 个概念），覆盖仓库 5383 只索引，`build_theme_crosswalk.py` 以 exit 3 失败；已加 `scripts/validate_concept_cache.py`，theme-crosswalk 与 post-market 恢复缓存后先与 HEAD 比对，缓存更差退回仓库副本。离线模拟 1000 只/0 概念已回退，构建 19166 对、758 个题材；自动运行验收仍待下一次手动/月度运行确认。


## 12-28 验收补记（12-28 夜）

- 三态首份 `data/theme_verify/2026-12-28.json` 入库（`a118b7ab`）：3 行，new 0 / none 3 / adverse 0；5 日观察第 1 日；`enabled=false` 不变。
- 60 日线缓存换源：covered 5388/5388、missing 0、short 18、`ths_financial=5385`、`tencent_qfq=3`（920021/920022/920026）；旧腾讯来源 1039→3；`is_laggard_broken` 未开工。
- 资金承载覆盖率：1/29=3.45%（CI 原始落盘），`labeled_rows>0` 过线但远未达 95%；日志「画像缺 0 只」，口径差异为 gate_shadow carrier 与 `carry_mark` 分母不同；`6e781fb7` 并列落盘两套口径，12-29 裁决；已恢复被本地重跑覆盖的 1/29。


## 2026-12-28 资金承载覆盖率结论（追加）

- `data/gate_metrics/2026-12-28.json` 重算：`carrier_rows_total=29`（gate_shadow 四档 carrier，当日早报实际渲染的 84 对 (theme,code) 中）、`labeled_rows=0`、`coverage_pct=0.0`；并列新增 `carrier_rows_label_rule=0`（按版式标注实际用的 carry_mark：画像最大具名业务占比<30%）。
- 结论：29 行 gate_shadow carrier 的 carry_mark 全部是「主营」，不是画像缺失（enricher 日志「画像缺 0 只」），属两套口径不一致；口径统一待裁决，裁决前两套并列落盘。

## 2026-12-28 补记：资金承载标注口径统一（主团队，提交 `9bf7fba8`）
- 口径：正文「（主营无对应，属资金承载）」只认 gate_shadow 四档 carrier（主营词不中但行业在主导集合）；`carry_mark`（画像最大具名业务占比 <30%）保留为参考字段 `theme['carry']`，不再驱动标签；覆盖率分母不变（gate_shadow carrier 行数）。
- 实现：`gate_shadow.annotate` 在 `orchestrator._record_gate_shadow` 记档时写 `theme['carry_tier']`；`summarizer._carry_suffix` 读 carry_tier 并按六位代码匹配（带「（近 10 日走弱）」后缀也能标）。
- 回放：12-28 早报 84 对中 carrier 29 行，103 渲染行带后缀 34 行（29 个去重 carrier 对），错标 0；12-29 早报起生效。


## 2026-12-28 口径更正（12-28 夜）

- 前文「资金承载覆盖率结论（追加）」中的 `labeled_rows=0` / `coverage_pct=0.0` 是本地无 `docs/_posts` 的重跑值，不是 12-28 早报 CI 原始结果；CI 原始落盘为 `labeled_rows=1`、`coverage_pct=3.45%`（1/29）、`scan_files=4`（含 `docs/_posts/2026-12-28-summary-zh.md` hits=1）。`data/gate_metrics/2026-12-28.json` 已恢复 CI 原值。
- `9bf7fba8` 已把标注口径统一到 gate_shadow 四档 carrier：12-28 回放 84 对中 carrier 29 对、103 渲染行带后缀 34 行、错标 0；自 12-29 早报起生效。12-29 看 `data/gate_metrics/2026-12-29.json` 的 `labeled_rows > 0` 且 carrier 行均带后缀；不再使用 `carry_mark` 作为覆盖率分子。

## 2026-12-31 核对：12-29/12-30 验收补记与未完成清单（只追加）

> 本专项文档此前停在 12-28 验收；12-29、12-30 的逐项验收记在 `docs/TODO_2026-12-29.md` 第八/二十节与 `docs/OPEN_ITEMS.md`，本日核对后补记。报数带分母与时点，未完成不写成已完成。

| 事项 | 12-29/12-30 实测（仓库落盘） | 未完成 / 下一步 |
|---|---|---|
| 资金承载覆盖率 | 12-29 `labeled_rows 35/51=68.63%`；12-30 早报新分母 `rendered_member_rows` 下 `carrier 57 / labeled 59=103.51%`（>100%，旧值作废）；12-30 夜按去重对重算 `59/59=100.0%`（`carrier_rows_logged 57`，gap 2 对：网络安全/920171、贸易/000626） | 12-31 早报新口径首验实测 `37/40=92.5%`：`carrier_pairs_unlabeled` 3 对（飞行汽车(eVTOL) 002085/300752/600862），`labeled_pairs_extra` 3 对题材名带转义括号；待修后复验 |
| 三态 `theme_verify` | 12-28 3 行 none3（第1日）；12-29 7 行 none7（第2日）；12-30 4 行 new1/none3/adverse0（第3日，此前未记）；12-31 4 行 none4（第4日） | 01-04 第5日、01-05 复核、01-13 目标启用；`enabled=false` 不变 |
| 共振边缘带 `resonance_shadow` | 12-28 8 条、12-29 23 条、12-30 10 条，均 `model_called=true`、`model_error` 空；12-30 为 10 日观察第4日（此前未记） | 12-31 第5日；10 日观察至约 01-08 第10日，攒满再定是否转拦截 |
| 新闻筛选优化 1+2 | 12-28 首验、12-29 第2日已记；12-30 第3日未记数 | 12-31 第4日；原定 01-02 回验+配额驱动判定未写入 `TODO_2027-01-02.md`；01-01 休市、01-02 周六，12-28～01-02 实际仅 4 个交易日，第5个交易日为 01-04 |
| 60 日线缓存 | 12-28/29 `tencent_qfq 3`（920021/920022/920026）、short 18；12-30 23:24 重建（`fde24d00` 后 `0ae62cf6` 更新）`covered 5388/5388`、`ths_financial 5378`、`tencent_qfq 10`（301221–301231）、short 17、stale 0 | 旧源清零未持续；`TODO_2027-01-02.md` 写「全部 ths_financial」与落盘不符；10 只新源处置待定；`is_laggard_broken` 仍未开工 |
| C3 `money_flow` | 12-28 凭证失败，errors 记 `ths main_force_net`（非验收要求的 `ths flow`）；12-29/30 未单列验收 | 12-31 随 thsdk 2.0.5 补验 `extra.flows_source=ths` 或 errors 含 `ths flow` |
| C2 亚太开盘 / A5 熔断 / 30001 / CI 通知 | C2 自 12-31 早报生效；A5 熔断状态 `data/ths_main_force_state.json` 约 01-05 观察；30001 重试 `5f0fb711` 待下次同类故障；CI 失败通知 12-30 首次真实触发 404 未送达、已修待复验 | C2 的 12-31 首验与 01-01 休市验证、A5 熔断、30001 未列入 `TODO_2026-12-31.md` / `TODO_2027-01-02.md` 的对应清单；CI 到达复验已记在 `TODO_2027-01-02.md` 第二节，未入结转表 |
| 关联个股昨日主力净额 | 12-29 用户要求早报关联个股去掉主力净额数值，12-30 早报已验（全文 0 次） | 原「5 日净额待 2027-01-04 验」失效，销项 |
| 长期跟踪 | — | `theme_aliases` 新表观察一周（12-24 起）无回验记录；主线映射覆盖率（12-24 在册 211/759=27.8%）每周复核无新记录；12-27 月度桥接/落盘月检无验收记录 |

## 2026-12-29 / 12-30 逐日验收明细（2026-12-31 补记，只追加）

**12-29**：① 晚报 `concepts` 1/54 fetched live、5384 in index；A1 `today.sources` 为 `sealed=ths_finance`、`broken=ths_finance`（sealed 22 / broken 3），开盘块 09:54:02、elapsed 242.42s（主因主力净额超时，12-29 夜已改开盘块不同步取）；② A5 `strength_all` 250 行 `main_force_net` 0/250 有值、无 `net` 键，errors 分记概念/行业两条；③ A3 对账两键为 null，`zt_source=eastmoney`（同花顺涨停池 SSL 握手超时）；④ A4 `lhb_source=ths_finance`、席位 14/15（600271 超时）；⑤ `stock_flow` 未落盘（同花顺行情超时）；`verify` 12 只、`seat_buy_pct` 0/12；⑥ `theme_verify` 7 行 none7；`resonance_shadow` 23 条 `model_called=true`；60 日缓存 `covered 5388/5388`、`tencent_qfq 0`、short 18；⑦ `gate_metrics` `labeled_rows 35/51=68.63%`；⑧ 新闻筛选第 2 日 33 条入报（抓取 637、去重后 613），AI trace 三块 0 命中；早报推送 400/30001，长图兜底成功。

**12-29 夜修复**：A5 并行 15s + 熔断、开盘块退出同步等待；gnzjl/hyzjl 单页失败重试一次；晚报三块引用提示词约束；龙虎榜切东财当日榜；`stock_flow` 改两批 3000×2 + 单批重试；早报关联个股去主力净额；资金承载分母改实际渲染成员行。

**12-30**：① 早报开盘块 09:50:03、elapsed 3.83s；关联个股全文无「主力净额」；资金承载新分母下 `carrier 57 / labeled 59=103.51%`（旧口径，12-30 夜作废）；早报推送 30001 复现，长图兜底成功；② 晚报 gnzjl 387 板块 8 页、hyzjl 90 板块 2 页；龙虎榜 `lhb_source=eastmoney`、15 只、`seat_buy_pct` 与 `seat_org_ratio` 均 15/15；A3 `zt_source=ths_finance`、两对账键落盘（差异为 ST 口径）；行业表自动维护 `在册 5583、em 覆盖 5583、缺口 0`；③ 三块引用首验未达标：overseas 名称 0/10、数字 0/10，strength_trend 名称 0/16、数字 1/48，external_macro 名称 1/10、数字 1/16；④ `thsdk==2.0.4` 从 PyPI 消失致两期安装失败：晚报 `stock_flow` 未落盘、主力净额 0/387、`turnover.source=eastmoney`；⑤ 晚报推送 3/3 ok。

**12-30 夜修复**：thsdk 主钉 2.0.5 + 2.x 回退 + `::error::`（`3b174181`）；三块引用改 `block_refs` 结构化落位 + 模板兜底（`f9591676`）；资金承载按去重 (题材, 代码) 对重算 59/59=100.0%，旧 103.51% 作废（`46492260`）；资金流向四张表排序口径标注（`fde70656`）；CI 失败通知 404 修复；Server酱 30001 重试 1 次间隔 5s（`5f0fb711`）。

## 2026-12-31 日志核对补记（12-29 晚报、12-30 早报/晚报）

- C3 `money_flow`：12-29、12-30 晚报日志均有 `flows: 页面同口径剔除 …`，无 `ths flow`、无 `flows_source`；两晚主源 `extra.flows` 已存在，C3 同花顺兜底分支未触发，仍无实测样本，待主源 flows 缺失日再验。
- 12-30 早报新闻筛选第 3 日：抓取 650、去重后 631、入报 33（33/33）；财经要闻 8/8、中国股市 6/10、其他科技 5/5、AI硬件 5/5、AI应用 5/5；评分埋点 631 条，过线 66，落题材 125，rumor 过线 0，tradability 拦 10（原分≥8 的 0 条、落题材 0 条），tradability 缺失 30/631；去重跨源 15、同题 25、跨板块 11；交叉校验被拦 10 条里落题材 0 条（0%），整体 125/631（20%），空转；日志未给 G/H/T 三项分项计数。（前文「12-30 第 3 日未记数」已由本节补齐。）

## 2026-12-31 修复与复验（事项 1/2/4，只追加）

- **事项 1 资金承载覆盖率括号转义匹配（提交 `2aa44a46`）**：根因确认——正文题材标题经 `summarizer._escape_markdown` 输出（`html.escape` + 反斜杠转义 ASCII 标点），`compute_gate_metrics.extract_labeled_pairs` 直接取标题原文未反转义；`morning_history.rendered_pairs` 为未转义题材名。修复：`scripts/compute_gate_metrics.py` 新增 `normalize_theme_label`（先 `html.unescape`，再去反斜杠转义 ASCII 标点，全/半角括号保留原样），`extract_labeled_pairs` 标题解析后归一化。回归：`tests/test_gate_metrics_rendered_1229.py` 新增 1 条归一化用例 + 4 条参数化用例（`飞行汽车(eVTOL)`、`智算中心（AIDC）`、`车联网(车路云)`、`A&B(eVTOL)`），覆盖全/半角括号与 `&amp;` 实体；定向 37 条通过。用 12-31 `rendered_pairs` 按当前 `gate_shadow.build` 复算 carrier 39 对，归一化后 39/39 命中、extra 0、unlabeled 0（与 16:47 指标文件 40 对差 1 对，为当前复算口径差异，不回改历史指标）。12-31 指标文件旧值 `37/40=92.5%` 为修复前口径；修复自下一期（2027-01-04 早报）起生效，已生成指标与页面不回改。
- **事项 2 60 日线缓存 10 只腾讯前复权**：12-31 强制重抓同花顺 Financial API（`cache_theme_pool_60d._fetch_ths_batch`，10 只一批，窗口对齐 2026-09-30～2026-12-29）10/10 均返回 60 根完整日线；已将 `data/theme_pool/members_60d.json` 中 301221、301222、301223、301225、301226、301227、301228、301229、301230、301231 的 `bars` 与 `sources` 换为 `ths_financial`，`built_at` 更新为 `2026-12-31T19:18:59+08:00`；落盘复核 `covered 5388/5388`、`ths_financial 5388`、`tencent_qfq 0`、`short 17`、`stale 0`、`stats.ths_ok 5388`。原因表述更正：10 只并非新上市或缺历史（均有 60 根完整日线，不在 short 名单），12-30 00:36 那趟同花顺 Financial API 无返回、腾讯兜底成功（`tencent_fallback=10`、`tencent_ok=10`），之后同日续跑视为当日已刷新跳过；12-31 强制重抓同花顺已恢复，故「只能走腾讯」证据不足，现全部换回同花顺。`docs/TODO_2027-01-02.md` 第 26 行「全部 ths_financial」与当时落盘不符的原文保留，以本更正与第 63 行为准。
- **事项 4 C3 兜底分支补离线验证**：`scripts/post_market.py` 将 `main()` 内联 C3 分支抽为 `_resolve_ths_flows(payload, fetch=None)`（主源 `extra.flows` 存在直接返回；缺失时调 `fetch_board_main_force`，行业为空回落概念；成功写 `extra.flows` 与 `extra.flows_source="ths"`；空结果/异常写 `errors` 含 `ths flow:`），`main()` 改为一行调用。`tests/test_post_market.py` 新增 5 条离线用例：主源存在不调用、成功写 `flows_source=ths` 与流入/流出、行业空回落概念、空结果报错、异常报错；定向 37 条通过。12-29/12-30 主源 flows 均在、C3 未触发，真实主源缺失样本仍待下一次出现时验收。

## 【主团队移交 2027-01-02】四项暂缓/未开工事项移交专项团队（与主文档同步）

- 用户拍板（2027-01-02）：「这两项我交给题材管理协同团队负责」——以下四项自本日起由题材管理协同团队负责，主团队不再跟踪、不擅自改动，原主文档记录保留：
  1. **B1 个股主营构成画像 `member_profile` 换同花顺**：`src/processing/member_profile.py` 现东财 F10 主源 + 同花顺 `theme_key_points` 兜底，无「分产品」；同花顺三条通道（Financial API / thsdk / F10 本地落盘）均无主营构成，`operate.html` 静态页无「分产品」表、异步接口未定位；待浏览器抓包定位接口或新增页面抓取落盘；判据：1 只样本字段确认 → 20 只样本覆盖率 ≥90% 才改主源，未达成前不改代码。
  2. **B2 同花顺主力净额 3/5/10 日自算**：`data/market_history/<date>.json` 的 `strength_all.main_force_net` 自 12-28 起按同花顺口径逐日落盘（12-25 不回填），无 `main_force_net_3d/5d/10d`；`board_flow` 的 `net_3d/5d/10d` 仍是连板网口径（`scripts/lianban_extra.py`、`scripts/post_market.py`）；先定落盘 schema（字段名、严格交易日窗口、缺日留空）与回填口径（只从 12-28 起算、历史不回填），落文档后再改代码。
  3. **`is_laggard_broken` 规则与回放**：全仓无实现；60 日线缓存 `data/theme_pool/members_60d.json` 已覆盖 5388/5388、全 `ths_financial`、short 17、stale 0；规则（后排成员范围、MA/破位阈值）未定口径，先定口径（只落盘观察、不进决策、不改现有阈值）再用缓存 bars + `theme_pool/pool.json` 成员回放，结果标明数据口径与样本数。
  4. **A6 20 个题材名对拍**：`resolve_codes` 单元测试已有，与旧东财 suggest 的逐条对拍产物仍无（旧接口已从代码移除，需离线样本或手工清单）；需 20 个题材名清单与旧东财 suggest 结果逐条列差异，多结果记 ambiguous 日志、歧义不猜。
- 原记录位置：`docs/TODO_2027-01-02.md` 第一节（B1、B2）、第三节第 1、2 项（`is_laggard_broken`、A6）；`docs/TODO_2027-01-04.md` 末尾「仍未开工」条。主团队不改动专项代码与文档，进展由专项记录。


## 【2027-01-02 夜】移交四项完成落地 + 长期跟踪三项回验（与主文档同步，只追加）

- 用户 2027-01-02 指示「这些可以立即动手完成」；四项当晚完成，只落盘/只观察，不进决策、阈值未动。详细见 `docs/THEME_OPS_COLLAB.md` 末节与 `docs/TODO_2027-01-02.md` 第十一节。
- **is_laggard_broken（只观察）**：后排＝成员 `rank>5`；≥2 只有效后排（≥21 根日线）才算；个股破位＝收盘<MA20 且最新日涨跌幅≤-3%；破位占比 ≥50% 判 True，有效后排<2 记「数据不足」。回放 2026-12-31：759 题材 True 2（商业地产、金属包装）、False 698、数据不足 59；有效后排样本 4604、破位 57。产物 `data/laggard_broken/2026-12-31.json`；未接入每日流程。
- **A6 对拍**：20 个题材名 ×（旧东财 suggest / 同花顺 `fetch_ticker_search`）逐条比对，20/20 一致；仅「机器人」两侧命中 300024，其余 19 个两侧均未命中（名称全等所致）。产物 `data/a6_theme_name_crosscheck_2027-01-02.json`。
- **B1 主营构成换同花顺（主源已改）**：通道＝`basic.10jqka.com.cn/basicapi/operate/index/v1/product_index_query/`（`analysisTypes=product`，最新报告期按产品收入占比 ≥10% 前 3 项，与东财同口径）；样本 300308 确认；20 只覆盖 18/20=90.0% 达标（000002、000009 回落东财）；`member_profile._fetch` 顺序 同花顺经营分析（`ths_operate`）→ 东财 F10 → 同花顺 key points；01-04 起生效，待验日志占比与回落条数。
- **B2 3/5/10 日自算**：`market_history.strength_all[]` 新增 `main_force_net_3d/5d/10d`；窗口含当日最近 N 个交易日，任一日早于 12-28 或非数值即留空不补 0；已回填 12-28～12-31（有值全 0，因四日 `main_force_net` 本身全空）；晚报自 01-04 起自动写；若 01-04 起主源逐日有值，首个有值日 3 日 01-06、5 日 01-08、10 日 01-15；日历缓存未覆盖目标日时自动刷新一次。
- **theme_aliases 回验（12-24→12-31，6 个交易日）**：168 组/550 词，按索引 804 名生效 143 组/525 词；25 组/25 词被 `_load_alias_overlay` 静默跳过（含 人工智能→AI、芯片→半导体）；词级冲突 0；一词对多题材 12 组；与另一题材名同名 13 词；新闻池 3478 条中 1443 条（41.5%）含生效别名词。结论：未见词级冲突，下轮只做失效组对齐与同名词降权/去重。
- **主线映射周复核（01-02）**：在册 219/759=28.85%（12-24 为 211/759=27.8%）；当日可达 77/759=10.14%；实际使用 85/759=11.2%；矩阵行 14；死行 33（dormant 8/preseeded 25）；目标 ≥70%。
- **12-27 月度桥接/月检**：crosswalk built_at 2026-12-27T22:23:10+08:00 晚于当时池 built_at 2026-12-27T03:49:42+08:00（通过），pairs 19166、by_theme 758；size_log 第 1 条（date 2026-12-28）：仓库 94.0 MB/990 文件、`data/` 74.3 MB/342 文件，阈值 800/400 MB、单文件 40 MB 均未越线（占 11.8%/18.6%），最大单文件 `members_60d.json` 14.9 MB；12-18 基线含 `.venv` 不可直接比。

## 题材长期跟踪事项：每周日 20:00 由库库复核（2027-01-02 登记，只追加）

> 本节写在**题材管理专项长期记忆**（本文件），不是长期记忆主文档 `docs/LONG_TERM_MEMORY.md`——用户 2027-01-02 明确要求登记于此。

- **周期**：每周日 20:00（北京时间）由库库复核一次；周内临时变更不顶替周复核。若某周日 20:00 无会话，则在下一交易日首轮补做，并在记录里注明补做日期。
- **首跑**：2027-01-03（周日）20:00；下次 2027-01-10（周日）20:00，以此类推。
- **记录位置**：当周 `docs/TODO_<日期>.md` 追加一节（六项逐项报数：值 + 分母 + 时点 + 是否达标）；同步 `docs/THEME_OPS_COLLAB.md`；待办变动进 `docs/OPEN_ITEMS.md`。
- **六项复核清单（固定顺序，口径不得临时改）**：
  1. **`theme_aliases` 别名表**：组数/词数、生效组与词（题材名必须在索引 804 名内）、同名词（词＝本组题材名或索引另一题材名，应为 0）、词级冲突、新闻命中占比。2027-01-02 处置后：**117 组 / 511 词**（生效 117/117）；新闻池 12-24～12-31 六个交易日 3478 条中有命中 1960 条（56.3%，口径：标题+摘要+标签、top_n=10、不限热点名单）。
  2. **主线映射覆盖率**（`scripts/check_mainline_map.py`）：在册/759、当日可达/759、实际使用/759、矩阵行、死行（dormant/preseeded）；目标 ≥70%。2027-01-02 基线：在册 219/759=28.85%、当日可达 77/759=10.14%、实际使用 85/759=11.2%、矩阵行 14、死行 33（dormant 8 / preseeded 25）。
  3. **月度桥接与题材池 built_at 先后**（`data/theme_crosswalk.json` vs 题材池）：桥接 built_at 必须晚于当时池 built_at。2026-12-27 检：桥接 22:23:10 晚于池 03:49:42，通过；现池 built_at 2027-01-02T05:50:39+08:00。
  4. **落盘月检**（`data/size_log.jsonl`）：仓库与 `data/` 体量/文件数、占阀值比例（800/400 MB、单文件 40 MB）、最大单文件。2026-12-28 首条：仓库 94.0 MB/990 文件、`data/` 74.3 MB/342 文件，无越线，最大单文件 `members_60d.json` 14.9 MB。
  5. **`is_laggard_broken` 观察**（后排成员破位）：当日题材数、True / False / 数据不足（三态）、有效后排样本数、破位只数；2026-12-31 回放：759 题材，True 2（商业地产、金属包装）、False 698、数据不足 59，有效后排 4604、破位 57。
  6. **下周复核日**：写下下一个周日 20:00 的日期（按日历算，不推算）。

### 本轮复核结论（2027-01-02）

- 失效组对齐 + 同名词去重已落地：168 组 / 550 词 → **117 组 / 511 词**（生效 117/117；auto 生成组 0、手工英文 overlay 116、显式 1）。处置：对齐 17 个旧名（IT服务Ⅱ/Ⅲ 等 16 个去罗马数字后缀 + 增发预案指数→定增预案 1 个）；题材不在索引丢组 8（增发募集指数、定增股、昨日涨停、昨日涨停_含一字、昨日炸板、昨日触板、人工智能、芯片）；去同名/自名词 30 个；去空组 30；同题材同权同源合并 13 组。
- 口径拍定：同名词选择**去重**而非降权——它本质是把另一题材的正名当别名，与「只收有据可查的别名、不做自动同义合并」冲突；若日后要保留这层弱关联，应另建「关联题材」字段，不回流到别名表。
- 待定事项（见 `docs/OPEN_ITEMS.md`）：共振自举同义表（`theme_alias.combined_mapping`）同源问题未动（39 键中 25 键不在索引、14 个值是另一题材正名），下轮用同一归一化处理；`is_laggard_broken` 定为每日落盘只观察，接线待做。

### 更新（2027-01-02 夜，只追加）

- `is_laggard_broken` 已接入每日流程：自 2027-01-04 晚报起每日落盘 `data/laggard_broken/<date>.json`，只观察（不进模型/页面/推送）；周复核第⑤项直接读该目录逐日文件报 True/False/数据不足 三态与有效后排/破位只数。
- 共振同义表已同口径归一（`theme_alias.normalize_mapping`）：39 键 → 1 键（半导体→芯片），四阀值未动；周复核①项可顺带看共振日志的「同义表 N 个题材名（对齐去重前 M）」。

### 更新（2027-01-02 夜续三）：01-04 起可核对的三个日志点（周复核必查）

> 用户 2027-01-02 指示「这三项也写进专项长期记忆」；本节登记在专项长期记忆（本文件），不写主文档。

1. **后排破位落盘日志（周复核第⑤项取证）**：自 2027-01-04 晚报起，日志应出现 `laggard_broken: 题材 759，{'True': n, 'False': n, '数据不足': n}`，并在 `data/laggard_broken/<date>.json` 每日一份；若 60 日线缓存未覆盖当日，会出现 `laggard_broken: 60日线缓存未覆盖当日，跳过落盘`——出现即记当日缺样本，不拿旧数据充数；若出现 `source failed: laggard_broken` 则当步失败、不挡晚报，也记缺样本。
2. **共振同义表日志（周复核①项附带）**：共振日志应为 `resonance: 同义表 1 个题材名（对齐去重前 39）`（预期仅 `半导体 → 芯片` 保留）；若出现 `::warning::resonance: 题材索引读不到，同义表未做对齐去重`，则当目同义表为旧口径（未去同名对），需先查索引文件再下结论。
3. **观察期到期复盘（周复核第⑤项收尾）**：`is_laggard_broken` 观察期到 **2027-01-31**（与落盘月检同日）；复盘三态样本量（True / False / 数据不足）、有效后排与破位只数，再定是否升级为风险标记、阀值是否调整；期间只观察、不改参数。

### 更新（2027-01-02 夜续四）：2027-01-03（周日）20:00 首跑复核附加补记两项（用户 2027-01-02 拍板「要，明天复核时一并补记」）

> 两项都是既有记录的陈旧/缺口，不改口径、不动代码，只在 01-03 20:00 首跑复核时一并补记并单独提交。

1. **`docs/THEME_OPS_PLAN_2026-12-26.md` 末尾陈旧行补更正**：该文末节（【2027-01-02 夜】）「下一步」仍写「失效别名组对齐与同名词降权/去重（单独一轮）；`is_laggard_broken` 是否每日落盘待定」——写于当晚较早时点，已被同夜后两轮覆盖（别名表已 117 组/511 词、共振同义表 39 键→1 键、is_laggard_broken 已接入每日落盘；以 `docs/TODO_2027-01-02.md` 第 12、13 节与提交 `404b8114`、`fbf4adc9`、`71f8c478` 为准）。补记方式：在该文末尾追加一行更正（原文保留不删），不改前文。
2. **`theme_keywords` 周日任务首次自动跑验收补记**：12-20 22:00 排期的「首次周日触发验收」（日志有新增/删除组数与词数、`data_as_of` 为当日、周一至周六不跑、gate_shadow 读取正常、无候选逻辑改动）在仓库文档里始终没有验收记录。已核实的事实：`data/theme_keywords.json` 当前 `data_as_of=2026-12-27`、633 组，提交 `91f9975e`（2026-12-26 UTC，即 12-27 周日北京）主题为「题材成员池轮转 + theme_keywords 周日重算」→ 周日任务在跑。补记方式：取 12-27 那趟（及 01-03 当晚那趟）工作流日志里的新增/删除组数与词数逐项写入验收行；日志取不到就如实写「日志未取得，以落盘与提交为凭」，不写成已验收。
