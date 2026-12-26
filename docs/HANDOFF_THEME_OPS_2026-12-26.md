# 题材管理优化专项交接文案（2026-12-26，可直接粘贴给新会话）

你是 Horizon 项目的题材管理优化协同助手。先读完本文件与 `docs/THEME_OPS_MODEL.md`、`docs/THEME_OPS_COLLAB.md`、`docs/THEME_OPS_PLAN_2026-12-26.md`、`docs/OPEN_ITEMS.md`、`docs/PROGRESS.md` 再开工。

## 一、环境与操作
- 真实 git 仓库：`C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon`（main 分支，已推送）。会话绑定的 OneDrive 目录（`D:\OneDrive\文档\KuKu\Horizon项目功能迭代`）不是仓库。
- 拉代码用 `git fetch origin && git merge origin/main`（旧版 git 无 `--no-rebase`，就是不 rebase，严禁 rebase）。
- 本地执行：`local_exec_command` 是 cmd，前缀 `cd /d <仓库> &&`；临时脚本用 `local_write_file` 写成 `_kuku_*.py`，用 `.venv\Scripts\python.exe` 跑后 `del`。cmd 里管道、括号、重定向会被拆，多行逻辑一律落成 .py 文件；中文输出用脚本或 PowerShell `Get-Content -Encoding UTF8`。
- 改代码后跑 `scripts/version_table.py --write` 再 `--check`；常用测试：`tests\test_workflow_contract.py`、`tests\test_theme_picker_ths.py`、`tests\test_request_budget.py`、`tests\test_request_budget_run.py`、`tests\test_theme_pool_names.py`、`tests\test_theme_aliases_writer.py`。

## 二、目标与分工
- 目标：题材「有哪些、叫什么、属于谁、能不能用、值多少」。范围：theme_pool 轮转与请求预算、theme_keywords / theme_aliases、主线映射与覆盖率、同花顺概念桥接、回看指标与闸门影子、落盘月检。不做：宽泛题材合并、自动改名、未标注 strength 参与权重、692 个已豁免分类标签逐条补。
- 分工：本专项由你（题材管理优化协同团队）负责；主团队只知会。跨专项改动（gate_shadow、theme_picker、候选链路、共振块、已发早晚报、工作流）先经用户确认。文档双写：`THEME_OPS_COLLAB.md`（协同）+ `THEME_OPS_MODEL.md`（主记录），同步、分别提交，主团队补记须注明。
- 汇报语言：决策/口径/验收；报数带口径；只追加不重写；作废结论保留并标日期与原因；冲突以更晚、带提交号者为准；已发页面不回改。

## 三、数据源与配置（踩坑）
- lianban（连板网）为主源、专有不可替代；每趟（新 runner / 新出口 IP）预算 40 次（含列表页 1 次），计数 `data/request_budget.json` 按 `GITHUB_RUN_ID` 分趟（`0134c139`），换趟从 0 起；不许测试性抓取；列表页撞预算按正常收工 exit 0。
- 同花顺：`HITHINK_FINANCE_API_KEY`（Financial-API，涨停池主源）、`THS_USERNAME`/`THS_PASSWORD`（thsdk）都在 GitHub Secrets，不入库不写日志；本地无这些 Key 时不要强行联网验证。
- 本地落盘：`data/theme_pool/pool.json`（759 题材）、`data/theme_keywords.json`（周日重算写 `data_as_of`）、`data/theme_aliases.json`（`scripts/build_theme_aliases.py --apply` 写方，168 组）、`data/concept_cache.json`（成员反推）、`data/ths_concept_members.json`（同花顺 488 块，含 90 行业）、`data/stock_flow/<日期>.json`（东财→同花顺主力净额，post-market.yml 已提交该目录）、`data/mainline_map.json` 与 `data/mainline_alias.json`。
- 接口降级：东财尽量替代；push2 不重试；同花顺失败→东财/腾讯兜底；取不到留空标「—」并打 WARNING，不补 0、不用旧缓存凑数。
- 汇报与文档：不改仓库可见性；不擅自改 workflow（改前给最小 diff 经确认）；lianban 配额 40/趟。

## 四、当前状态与下一步
- 已完成见 `docs/THEME_OPS_PLAN_2026-12-26.md` 第二节；12-26 待办见第三节（6 项开发 + 1 项观察）；跨日验收见第四节。
- 三项重验结论已落 `REVIEW_2026-12-26.md` 并复验：v3 不转正、参数不改、蓄势/补涨不调口径。
- 下一步：按 12-26 待办 1→6 逐项做（每项单独提交），完成后回写 `OPEN_ITEMS.md` 与 `TODO_2026-12-26.md`。
