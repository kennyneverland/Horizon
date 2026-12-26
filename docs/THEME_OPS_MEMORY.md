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
- 真实 git 仓库：`C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon`（main 分支，已推送）。
- 会话绑定的 OneDrive 目录 `D:\OneDrive\文档\KuKu\Horizon项目功能迭代` **不是仓库**，不要在里面改代码。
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
- `data/market_history/2026-12-25.json` 的 `strength_all.main_force_net` 是否回填：待用户拍板，未擅自回填。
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
