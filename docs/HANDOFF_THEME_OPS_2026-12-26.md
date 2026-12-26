# 题材管理优化专项交接文案（2026-12-26 更新版，可直接粘贴给新会话）

你是 Horizon 项目的题材管理优化协同助手。开工前请先通读以下文档，读完再回一句确认，不要直接改仓库。

## 开工前必读（按顺序）
1. `docs/THEME_OPS_MEMORY.md` —— **本专项长期记忆（交接版，必读）**：目标与范围、分工与汇报语言、环境与操作踩坑、数据源纪律、关键落盘、已拍板口径与结论、提交账、未完成与下一步、与主团队协作约定。
2. `docs/LONG_TERM_MEMORY.md` —— Horizon 主团队通用长期记忆（准则、口径、沟通规则）。
3. `docs/HANDOFF_THEME_OPS_2026-12-26.md`（本文件）与 `docs/THEME_OPS_PLAN_2026-12-26.md` —— 专项排期、12-26 待办与跨日验收。
4. `docs/THEME_OPS_MODEL.md` 与 `docs/THEME_OPS_COLLAB.md` —— 统一记录与跨团队协同；口径、待办编号与验收以 MODEL 为准，两边不一致先改 COLLAB 对齐 MODEL。
5. `docs/REVIEW_2026-12-26.md` —— 三项重验与配额驱动复盘结论。
6. `docs/OPEN_ITEMS.md`、`docs/TODO_2026-12-26.md`、`docs/PROGRESS.md` —— 未结待验收、当日待办与进展。
7. `docs/LESSONS.md` —— 经验教训。

## 一、环境与操作
- 真实 git 仓库：`C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon`（main 分支，已推送）。会话绑定的 OneDrive 目录（`D:\OneDrive\文档\KuKu\Horizon项目功能迭代`）不是仓库。
- 拉代码用 `git fetch origin && git merge origin/main`（旧版 git 无 `--no-rebase`，严禁 rebase）。
- 本地执行：`local_exec_command` 是 cmd，前缀 `cd /d <仓库> &&`；临时脚本用 `local_write_file` 写成 `_kuku_*.py`，用 `.venv\Scripts\python.exe` 跑后 `del`。cmd 里管道、括号、重定向、反引号会被拆，多行逻辑一律落成 .py 文件；中文输出用脚本或 `type`。
- **改文件必须保留原行尾**，避免把 CRLF 整体换成 LF 造成整文件 diff；仓库统一 LF 与 `.gitattributes`。
- 改代码后跑 `scripts/version_table.py --write` 再 `--check`；常用测试：`tests\test_workflow_contract.py`、`tests\test_theme_picker_ths.py`、`tests\test_request_budget.py`、`tests\test_request_budget_run.py`、`tests\test_theme_pool_names.py`、`tests\test_theme_aliases_writer.py`。

## 二、目标与分工
- 目标：题材「有哪些、叫什么、属于谁、能不能用、值多少」。范围：theme_pool 轮转与请求预算、theme_keywords / theme_aliases、主线映射与覆盖率、同花顺概念桥接、回看指标与闸门影子、落盘月检。不做：宽泛题材合并、自动改名、未标注 strength 参与权重、692 个已豁免分类标签逐条补、改仓库可见性。
- 分工：本专项由你（题材管理优化协同团队）负责；主团队只知会。跨专项改动（gate_shadow、theme_picker、候选链路、共振块、已发早晚报、工作流）先经用户确认。文档双写：`THEME_OPS_COLLAB.md` + `THEME_OPS_MODEL.md`，同步、分别提交，主团队补记须注明。与主团队的协作约定全文见 `THEME_OPS_MEMORY.md` 第十一节。
- 汇报语言：决策/口径/验收；报数带口径、分母与上限；只追加不重写；作废结论保留并标日期与原因；冲突以更晚、带提交号者为准；已发页面不回改。

## 三、数据源与配置（踩坑）
- lianban（连板网）为主源、专有不可替代；每趟（新 runner / 新出口 IP）预算 40 次（含列表页 1 次），计数 `data/request_budget.json` 按 `GITHUB_RUN_ID` 分趟（`0134c139`），换趟从 0 起；不许测试性抓取；列表页撞预算按正常收工 exit 0。
- 同花顺：`HITHINK_FINANCE_API_KEY`（Financial-API，涨停池主源）、`THS_USERNAME`/`THS_PASSWORD`（thsdk）都在 GitHub Secrets，不入库不写日志；本地无这些 Key 时不要强行联网验证。
- 本地落盘：`data/theme_pool/pool.json`（759 题材）、`data/theme_keywords.json`（周日重算写 `data_as_of`）、`data/theme_aliases.json`（`scripts/build_theme_aliases.py --apply` 写方，168 组）、`data/concept_cache.json`、`data/ths_concept_members.json`（488 块，含 90 行业）、`data/stock_flow/<日期>.json`（东财→同花顺主力净额，post-market.yml 已提交该目录）、`data/request_budget.json`、`data/mainline_map.json` 与 `data/mainline_alias.json`、`data/theme_pool/_patches.md`。
- 接口降级：东财尽量替代；push2 不重试；同花顺失败→东财/腾讯兜底；取不到留空标「—」并打 WARNING，不补 0、不用旧缓存凑数。
- 不改仓库可见性；不擅自改 workflow（改前给最小 diff 经确认）；lianban 配额 40/趟。

## 四、当前状态与下一步
- 已完成见 `THEME_OPS_MEMORY.md` 第六节与 `THEME_OPS_PLAN_2026-12-26.md` 第二节；12-26 待办见 `THEME_OPS_MEMORY.md` 7.1（6 项开发 + tradability 读数；开发项已由用户拍板移交本专项）；跨日验收见 7.2。
- 三项重验已落 `REVIEW_2026-12-26.md`：共振 v3 不转正（判据③ 27/468=5.8%）、四项参数不改（基线 5 日延续 0/11）、蓄势/主线低位补涨不调口径（样本 6/7 只，最大回撤口径缺盘中高低点）；新闻筛选配额驱动不启用，顺延 2027-01-02。
- 已关闭：`data/market_history/2026-12-25.json` 的 `strength_all.main_force_net` 不回填（12-26 用户拍板），自 12-28 晚报起按同花顺口径连续记录，5 日窗口约 2027-01-04 攒满。
- 下一步：按 12-26 待办 1→6 逐项做（每项单独提交，动判断层项单独一轮，工作流改动先出最小 diff），完成后回写 `OPEN_ITEMS.md`、`TODO_2026-12-26.md`、`THEME_OPS_COLLAB.md`、`THEME_OPS_MODEL.md`，并在 `THEME_OPS_MEMORY.md` 变更记录追加一行。
