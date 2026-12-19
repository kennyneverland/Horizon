# 新会话交接指令模板

用途：本轮会话结束或上下文将满时，复制下方模板，替换 `{{...}}` 占位符后发给新会话，让新会话按既定路径、文档顺序和工作约束快速接手。

使用说明：
- `{{REPO_ROOT}}`：本机仓库根目录；换机器时替换。
- `{{LATEST_DATE}}`：最新一份 `HANDOFF_<日期>.md`、`TODO_<日期>.md`、`ACCEPT_<日期>.md` 的日期；当前最新验收记录为 `docs/ACCEPT_2026-12-17.md` 第二十三节（12-18 验收），`ACCEPT` 日期与实际文件不一致时以文件清单为准（当前示例为 `2026-12-18`）；若当天新写了交接文档，三处一起替换。
- `{{HANDOFF_FILES}}`：本轮新增或重点交接的文档列表，至少包含最新的 `docs/HANDOFF_<日期>.md`、`docs/NEW_ASSISTANT_BRIEF.md` 对应节、`docs/TODO_<日期>.md`、`docs/ACCEPT_<日期>.md`。
- `{{CONNECTORS}}`：当前可用连接器，按会话实际菜单填写。
- 文档清单四层结构如无新增文档，不需要改动；新增专项文档时补进对应层。
- 模板正文含「长期记忆」一节，内容来自用户长期记忆（用户侧稳定事实，不写进其他仓库文档）；每次发送前按当前长期记忆核对更新。

---

```text
你要立即接手如下交接项目，开始执行项目任务，开始前，请务必完整仔细通读如下交接内容。仓库位置、文档位置与本地环境设置（新会话先照此设置；当前最新交接为 2026-12-18：`docs/HANDOFF_2026-12-18.md`、`docs/TODO_2026-12-18.md`、`docs/TODO_2026-12-19.md`、`docs/OPEN_ITEMS.md`、`docs/ACCEPT_2026-12-17.md` 第二十三节）

- 仓库根目录：{{REPO_ROOT}}（Windows；下文相对路径均相对它）。注意：会话绑定的 D:\OneDrive\文档\KuKu\Horizon项目功能迭代 不是 git 仓库，不作为仓库操作目录；实际仓库以本行为准
- 文档位置：全部交接与专项文档在 docs/；本轮新增交接文档为 {{HANDOFF_FILES}}；根目录 README*.md 是上游产品文档，不是交接必读
- 命令通道（本机）：local_exec_command 走 cmd，命令前缀 cd /d <仓库根> & chcp 65001，多条用 & 连接；多行 Python 先写 scripts\_xNN.py 再跑、跑完删；小文件用 local_read_file，大文件（如 docs/PROGRESS.md）返回二进制提示时改用脚本读
- Python 与测试：用 .venv\Scripts\python.exe（含 openai/feedparser/pytest）；跑测试 .venv\Scripts\python.exe -m pytest tests -q --no-header -p no:cacheprovider（全量约 1600+ 项）
- git：本机已配代理，git fetch origin main + git merge origin/main --no-edit（不 rebase）；推送后比对 git rev-parse --short HEAD 与 git ls-remote origin refs/heads/main；看 gh-pages 页面先 git fetch origin gh-pages --depth=1 再 git show FETCH_HEAD:post-market/<date>.html
- 提交前自检：.venv\Scripts\python.exe scripts\version_table.py --check（改动被版本表收录的文件后先 --write）
- 注意：docs/HANDOFF_GATE.md 第六节的本地环境写于 12-05，如与本次实测冲突，以 .venv\Scripts\python.exe 与直接调用 git 为准；不要用 kuku_github 连接器拉仓库内容（以本地仓库为准）；工作流文件默认不擅自改，已排期任务明确要求改时先出最小 diff 经用户确认，只改目标文件的目标步骤，不改其他工作流/触发条件/权限/分支保护
- 可用连接器（可选）：{{CONNECTORS}}

长期记忆（用户侧稳定事实，不进仓库文档；发送前按当前长期记忆核对更新）：
- 角色与汇报：产品经理、非开发人员，主导 A 股早报与晚报系统 Horizon；汇报用决策、口径、验收语言，不写代码细节；报数必须带口径；重视项目记忆持久化，习惯把决定、教训、验收写入仓库文档并提交。
- 阈值冻结：共振四个阈值暂时不调、暂时不加第四个共振指标、不回改历史连续强度；等待共振模块既定指标按计划回验优化后，再参考共振模块第三方顾问的意见附录（已记录在仓库文档中），回顾共振块设计，届时再调整阈值口径或增加共振指标。
- 观察性改造只落盘分歧，先落盘、后进 prompt。
- 判断与事实分离；只追加不重写历史；作废结论保留并标日期与原因。
- 对外说明隐去产品名称与部署位置；连板网是核心信源。
- lianban 每 IP 每天约 40 个题材页配额，不许测试。
- 不接受 rebase；删除类操作先复核再执行并报告验证结果。
- 用户给定措辞逐字保留。
- signal 缺主语要补：剔名造成断句时补回主语。
- 已发页面不回改，修复从下一期起生效（12-18 页面与落盘不回改，修复自 12-21 起生效）。
- 仓库可见性尚未拍板，助手不得擅自改。
- 仓库位置：实际 git 仓库为 C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon；会话绑定的 D:\OneDrive\文档\KuKu\Horizon项目功能迭代 不是仓库。
- 工作流文件：默认不擅自改；已排期任务明确要求改工作流时，先出最小 diff 经用户确认，只改目标文件的目标步骤，不改其他工作流、触发条件、权限或分支保护（12-19 theme_keywords 接定期任务按此改 .github/workflows/theme-pool.yml）。
- 周六周日不出晚报、周末不出早报；周末闸已上线，由 worker 触发后任务应整步跳过（周末闸规则本次确认生效）。
- 两份记录冲突时，以更晚、带提交号的那份为准。
- 12-18 晚报 5 条口径：① 回检结论句写明确方向词（偏多/偏空/中性），按方向词对照事实；② 兑现统一取主线追踪口径，同花顺概念口径仅参考并标注；③ 资金榜五类属性板块全部剔除（含高股息100、央企50、破净）；④ 回检模板改为“整体结论 1 条 + 每个观察点/风险各 1 条”；⑤ 英文标题译中文、原文放括号，接受翻译误差。
- 12-18 新闻筛选：五类噪声写入 rubric 负面清单、去重 keep_extra 最多保留两个不同角度（跨板块不互并）已落地，12-21 起生效；配额驱动继续暂缓到 12-25；tradability 维持仅中国股市。
- 大盘成交额：12-18 晚报起主源同花顺，东财 push2his 兜底，都失败保留连板网原值；口径为沪深两市不含北交所。
- 昨日回验：模型 12-18 起生效，结果落盘 data/prior_review/{date}.json；12-18 为 3 条接受、1 条拒绝（机器人概念：数字不在输入中 328）；每两周复盘首次 2027-01-02～03，覆盖 12-18～12-31 共 10 个交易日，最多提炼 3–5 条教训回灌 prompt。
- 12-19（周六）已收尾：周末闸已验收（无 12-19 页面/推送/落盘，不补发）；题材管理第三批 ⑨ 人工补丁登记、⑦ theme_keywords 接定期任务已完成。12-20 美股映射首次写回与 theme_keywords 首次周日跑待验收（属题材专项）；12-21 早报/晚报验收；12-25 共振 v3 转正判定 + 新闻配额复盘 + 蓄势/主线低位补涨选股口径回验。
- 12-18 晚报审计 21 条已于 12-19 全部落地（含复核整改），自 12-21 晚报起生效、12-21 首验；12-18 页面与落盘不回改。逐条对照见 docs/TODO_2026-12-18.md 第十节与 docs/OPEN_ITEMS.md。
- 协作与审计：报告归因克制，不夸大单条政策/方案影响；审计文档要通读并主动反馈不同意见；审计建议逐条确认后才落地，待办文档并入已回复意见的审计事项；交接前核对文档留存。
- 题材管理优化专项（2026-12-19 起）：由协同团队负责，主团队只按文档了解进展、不主动改专项内容；双文档 docs/THEME_OPS_MODEL.md（口径、进度、待办编号与验收以它为准）与 docs/THEME_OPS_COLLAB.md（跨团队协同），任一侧变动同一轮同时更新两份并分别提交；主团队补充时须注明主团队补记；跨专项改动（gate_shadow、theme_picker、候选链路、共振块、已发早晚报）先经用户确认。
- 「训练模型回验」即昨日观点回验模型（docs/PRIOR_REVIEW_MODEL.md），不是独立事项。
- 12-19 用户定新增 #17：同花顺官方 Financial-API 接入，作为东财替代与兜底（先涨停池主源切换，再行情/财务影子比对，人气榜/行业分类只兜底；F10 与 lianban 保留共存；Key 不入库），排 12-28 起。

交接必读文档完整清单（四层），【先读仓库文档（按顺序）】
仓库：Horizon（A股早报与晚报系统）。两份记录冲突时，以更晚、带提交号的那份为准。

一、入口与总览（开新会话先读，按顺序）
1. docs/HANDOFF_{{LATEST_DATE}}.md — 本次会话全过程交接（整体目标、阶段还原、全会话未完成项、约束、待确认、完整文档清单）
2. docs/NEW_ASSISTANT_BRIEF.md — 新助手接手叮嘱（六条主线 + 最新交接补充 + 完整文档清单）
3. docs/HANDOFF_GATE.md — 主营闸门交接说明（开新上下文先读；四档口径、本地环境、踩坑、抓取与运维经验）
4. docs/ROADMAP_AND_OPS.md — 优化路线与运维手册（核心原则、优先级总表、配套文档清单）
5. docs/TODO_{{LATEST_DATE}}.md — 当日待办执行清单（12-19 见 docs/TODO_2026-12-19.md）；12-19 起的未结待验收与待办总表见 docs/OPEN_ITEMS.md
6. docs/ACCEPT_2026-12-17.md — 最新验收唯一权威记录（第二十三节为 12-18 验收；若后续新建 ACCEPT 文件，按最新文件替换）
7. docs/LESSONS.md — 教训与可复用规则
8. docs/PROGRESS.md — 进度台账（为什么；只追加不重写历史）

二、专项模型与口径（接手对应专项前必读）
- docs/AUDIT_2026-12-18_morning_quality.md — 12-18 早报第三方审计修复记录
- docs/AUDIT_2026-12-18_evening_quality.md — 12-18 晚报第三方审计处理记录（P1/P2 待改清单）
- docs/AUDIT_2026-12-18_news_filter_content.md — 12-18 新闻筛选边界样本逐条复盘与已执行项
- docs/TODO_2026-12-18.md — 12-18 待办执行清单（含 5 条确认口径与 P1/P2）
- docs/TODO_2026-12-19.md — 12-19 待验收与待办（周六；题材管理 ⑦/⑨）
- docs/OPEN_ITEMS.md — 未结待验收与待办总表（12-19 起）
- docs/PRIOR_REVIEW_MODEL.md — 昨日观点回验模型：口径、落盘、验收与待改项
- docs/DATA_SIZE.md — 落盘保存内容与容量统计（2026-12-18 基线）
- docs/API_FALLBACKS.md — 外部抓取接口降级与踩坑处理（thsdk/东财/腾讯/新浪）
- docs/RESONANCE_MODEL.md — 共振捕捉模型：进度、待办与验收计划（含附录 A 顾问备忘）
- docs/RESONANCE_ADVISOR_SYNTHESIS.md — 第三方顾问七轮建议整合详细原文（与附录 A 冲突以它为准）
- docs/THEME_OPS_MODEL.md — 题材管理与优化：进度、口径与验收计划
- docs/DATA_SOURCES.md — 外部数据源清单
- docs/DECISION_2026-12-11_resonance_caliber.md — 共振口径 v2：定稿与依据
- docs/DECISION_2026-12-11_ths_hot_list.md — 同花顺概念热榜：接口实测与取数口径
- docs/STATUS_2026-12-10_resonance_v2.md — 共振口径 v2 验收与待办
- docs/FIX_2026-12-11_resonance_model_judge.md — 共振判定交给模型 + 占比口径统一与定值
- docs/FIX_2026-12-11_theme_tape_v3_shadow.md — 筹码质量字段 + 规模无关判据 v3（影子并行）
- docs/FIX_2026-12-11_news_recall_watch.md — 新闻召回补口、观察档透出、回验观察档
- docs/EVAL_2026-12-11_ths_concept_members.md — 同花顺概念成员表：只读接入与六日回放
- docs/DESIGN_2026-12-11_resonance_dependency.md — 共振块对 lianban 的依赖边界
- docs/DESIGN_2026-12-10_p05_overseas_linkage.md — P0-5 与 8 条延伸：设计
- docs/risk-filters.md — 四档个股池的风险筛子
- docs/MAINLINE_MAP_GAP.md — 主线映射表覆盖缺口（以 docs/ 版为准）
- docs/AUDIT_2026-12-12_tradability_crosscheck.md — tradability 交叉校验的独立性
- docs/AUDIT_2026-12-09_morning_review.md — 12-09 早报第三方评估：逐项裁决
- docs/FIX_2026-12-10_pm_feedback.md — 12-10 晚报读者反馈八条：定性与处置
- docs/FIX_2026-12-10_test_triage.md — 既有测试失败定性
- docs/FIX_2026-12-10_artifact_paths.md — 测试污染真实 data 目录：埋点路径修复
- docs/FIX_2026-12-10_uv_lock.md — uv.lock 每次被改写：锁格式降级 + 锁已过期
- docs/INVESTIGATE_2026-12-10_news_timeliness.md — 新闻时效三条查证
- docs/INVESTIGATE_2026-12-10_theme_membership.md — P0-3 / P0-4 溯源
- docs/INCIDENT_2026-12-10_intraday_brief.md — 盘中晚报事故记录
- docs/INCIDENT_2026-12-11_morning_cron_late.md — 早报空跑事故记录
- docs/DISCUSS_2026-12-10_share_card.md — 分享卡片：讨论结论
- docs/MONDAY_RESULT_2026-12-07.md — 12-07 首跑验收结果
- docs/version-table.md — 版本表（CI 硬闸，由 scripts/version_table.py --write 生成，不要手改）

三、历史记录（查历史用，不是现行清单）
- docs/TODO_2026-12-13.md、docs/TODO_2026-12-11.md、docs/TODO_2026-12-10.md — 历史待办
- docs/ACCEPT_2026-12-11.md、docs/ACCEPT_2026-12-10.md、docs/ACCEPT_2026-12-10_night.md、docs/ACCEPT_2026-12-09.md、docs/ACCEPT_2026-12-08.md — 历史验收
- docs/MONDAY_CHECKLIST.md — 12-07 首跑清单，已作废留痕
- docs/attic/README.md — 归档说明（docs/attic/ 里的 patch 不能 apply）

四、产品/配置参考（按需，上游通用文档，不是本项目交接必读）
- docs/configuration.md、docs/scrapers.md、docs/scoring.md、docs/profiles.md、docs/extractors.md、docs/twitter-cookies.md、docs/chatgpt.md、docs/agent-skill.md、docs/horizon-hub-design.md、docs/index.md
- 根目录 README.md、README_zh.md、README_ja.md

任务要求：
1. 先完整通读上述文档，再按 docs/TODO_{{LATEST_DATE}}.md 与 docs/OPEN_ITEMS.md 的时点表自主推进；优先处理最近一个未过期的硬时点（当前为 12-21 早报/晚报验收，其后 12-25 新闻筛选配额驱动复盘、共振 v3 转正判定、选股口径回验；题材管理优化专项由协同团队负责）。
2. 动手前确认：今天日期、最新交接文档与提交号、git status 是否干净；记录冲突时以更晚、带提交号者为准。
3. 约束：12-18 已发页面与落盘数据不回改，修复自 12-21 起生效；阈值不动（C_RESONANCE=0.1、C_WATCH=0.05、M_FLOOR=8、N_MAX_FOR_C=150）；观察性改造不参与决策；只追加不重写历史；不 rebase；不擅自改仓库可见性、分支保护；工作流文件仅按上述规则改目标步骤；对外文案禁内部术语（台账/分母/三类/样本/口径/验证，禁用「另有」）；事实与判断分离、报数带口径；品牌名 Kenny's Horizon 不得改；早晚报不得提及连板网信源名；lianban 配额限制不许测试；无法本地核实的（Actions 日志/推送）如实说明。
4. 提交：代码、测试、文档分开提交，commit message 带文件；push 前 git fetch origin main + git merge origin/main --no-edit；推送后比对 git rev-parse --short HEAD 与 git ls-remote origin refs/heads/main。
5. 交付：说明今日已做、生效时点、下一时点验收项、本地无法核实项；若需再次交接，先把决定、进展与教训写入 docs/PROGRESS.md、docs/LESSONS.md 并提交。
```
