# 新助手接手叮嘱（六条主线）

 AI 助手看的。HANDOFF_GATE.md 管“做什么”，PROGRESS.md 管“为什么”，本文件管“哪几条线不能碰坏、按什么顺序推、验收到什么程度才算数”。

## 零、通用纪律（六条线都适用）

1. **先记证据，再改规则**。任何规则调整前，先把当前跑数结果落盘（jsonl / json / md 均可），否则改完无法归因。
2. **未验证的改动不叠加**。一处改动没有可验证结果前，不要在它上面再叠第二处；本地因限流跑不出结果时，记入待办而不是硬改。
3. **抓取脚本铁律**：拿到数据才写 + 与旧缓存合并 + 失败不动文件。空结果写回曾覆盖过 2373 条行业数据。
4. **不许为了让 CI 变绿改断言**。改断言必须在 commit message 写明行为变更依据。
5. **提交粒度**：数据修正、功能改动、文档更新分开提交；commit message 写明文件与行号。
6. **凡是改变用户看到的内容（文案、排序、选股、版式），先跑一次产出给我看，我确认后再推自动任务。**

## 一、早报优化

现状：选股五步规则已收敛。护栏硬剔 ST、壳资源、纯改名；命中十日主线时台账票按四档权重优先；不足 5 只由业务闸门池子票补位；组内按 gain10 降序。

守的规矩：

- 早报只回答“今天看什么”，不写成晚报的预告或复述
- 新闻没承接方的直接不挂题材，宁可空着也不凑
- 长图里新闻下方的标签块全部隐藏（已定）
- 开盘异动、日历、题材三块顺序不要动

待办：闸门影子记录周一（12-07）首跑，先看日志那行 Gate shadow 的 codes 数与 rows 数是否一致。

## 二、晚报优化

现状：ledger 已补 gain60 / from_high60；监管异动从降权改为直接剔除；board_theme_map 三档；verify 快照已建。

守的规矩：

- 晚报要用当日真实盘面反向校准早报，但不能变成早报的复述，两者不得互相印证形成闭环
- 判断标准是 D+1 回填与盘面是否一致，不是早报与晚报说法是否一致
- 开篇诗句：优先真实可查的古典诗句且一字不改，找不到时自创并署名周鼎
- 封面底色统一爱马仕橙，诗句下方竖排标注出处与年份
- 周日不出报，早上九点只跑一次自动任务更新 lianban 题材库索引

待办：board_theme_map 依赖渲染块，本地无 playwright，要等周一晚报真跑才有真实输出；空值不要写空进 ledger，写 null 并标记 insufficient_data。

## 三、模型 prompt 优化

现状：MEMBER_RANK_PROMPT 已定排名规则；消费端三档门槛已落；资金方向判断已把历史资金进出与 lianban 每日主线变化结构化喂给模型。

守的规矩：

- 改 prompt 必须同时给一条可验证断言，否则无法判断改动是变好还是变坏
- 排名规则改动后，用同一批历史数据回跑对比，不要凭单日感觉判断
- 四档权重是 prompt 与代码共享的口径，改一处必须同步另一处
- 模型输出的题材与个股必须可回溯到来源，不允许凭空生成标的

## 四、回填验证（三条线共用一套）

要验证的三件事：

1. 早报新闻质量：选出来的新闻事后看是否真重要（漏报率 + 命中率）
2. 早报关联个股：推荐票的 D+1 / D+3 / gain10 表现
3. 晚报推荐关注题材与个股：同样看 D+1 / D+3 / gain10，并与早报对照看反哺是否成立

守的规矩：

- **至少累积 15–20 个交易日才有统计意义**，不满就别下结论
- 回填只看盘面，不看早报与晚报是否自圆其说
- 闸门影子记录的对象是“当日资讯题材关联票池”，不是“上版票”；结论只能用来判断分档是否区分强弱，不能用来判断上版票表现
- 样本要区分口径：全池分布与候选票分布不是一回事，混记等于白跑 20 个交易日
- 触发回退条件：任一项**连续 3 个交易日触发**，或 **20 日均值触发**，才退回只保留行业一级闸门；单日触发只记录不动作（2026-12-06 修订，原「任一不达预期」作废，详见 PROGRESS §18）
- 空值写 null 并标记 insufficient_data，不要写 0，回填时跳过

## 五、lianban 题材页定期抓取

现状：每晚三趟 x40（22:00 / 22:55 / 23:50），短名单保护 + JSON-LD 并集 + 文本兜底三路合并；周日早上九点只跑一次题材库索引。

守的规矩：

- **每个出口 IP 每天约 40 个题材页配额，不要硬刷**；被封改走夜间独立出口
- **按文本实际条数定位，不要假设每个题材页成员数一致**（曾因假设固定数导致截断）
- 抓取节奏、推送时机、换 IP 都必须先问我确认；换完 IP 我会说开始
- 长时间被封立即告知我，不要自己反复重试
- 抓取脚本必须遵守通用纪律第 3 条

## 六、东财题材与营收数据全量抓取

现状：行业 5383/5383 全覆盖（datacenter 的 RPT_F10_BASIC_ORGINFO，50 页 x 500）；主营 5381/5383（emweb 的 PC_HSF10 BusinessAnalysis 的 zygcfx，MAINOP_TYPE=2）；词表 633 组。

守的规矩：

- **push2 对本地与云端 IP 均 502，不要再试**。封一个域名不等于封整个东财，换域名前先分别测
- 字段选错会把数据缺口误判成市场特征：push2 的 f127 只覆盖 44%，以 datacenter 与 emweb 为准
- emweb 偶发 JSONDecodeError，重试 2–3 次即可，不是数据错
- 全量重跑后必须核对总数：行业应为 5383、主营应为 5381，少了就是抓崩了，不要提交
- 关键缓存均复制到 data/cache_backup/，跑全量前先备份

## 七、闸门与当前待定事项

四档已定稿：benefit 30.8% / carrier 37.8% / drop 31.4% / unknown 0，行业集合参数为累计覆盖 50%、最多 3 个行业，**不再调**。

- 闸门只分档不剔除；drop 才是降档；carrier 每题材上限 2 只且必须带资金证据
- 影子模式只记不拦，不改变推荐结果
- 已定（2026-12-05，af4c023）：影子口径取 **A（当日资讯题材关联票池）**，不是上版票。回填结论只能判断「闸门分档是否区分了强弱」，不能判断「上版票表现」；A 的 drop 多是资讯题材里的冷门票，B 的 drop 是可能上版却被降档的热门票，两者结论方向相反。0 codes 时会打一行 Gate shadow: 0 codes, skipped，不再静默。
- 待办：dry-run 加 --out 隔离目录；gain10 改 null + insufficient_data；这两项等能真跑一次再动

## 八、工具与环境的坑（搜不到不等于不存在）

- **findstr 不可信**：对无 BOM 的 UTF-8 中文文件会判成二进制跳过；/S 配通配符路径（src 目录下的 py）也会漏。中文检索一律用 python 遍历，关键结论要换工具复验。
- **cmd 里的 python -c**：多行代码会报 SyntaxError；竖线、大于号、与号、等号、反引号会破坏解析。用 chr(10) 拼换行；长内容不要硬塞命令行，改用 GitHub 连接器提交或分块追加。
- **stock_concepts 索引是 4 片分片**（.b64 加 .p2、.p3、.p4），拼完用 zlib 解压，不是 gzip。只读第一片会解码失败，容易误判成索引损坏。
- **local_exec_command 偶发**返回“调用尚未执行”，不是脚本报错，重试即可；它的 stdout 有时会被吞，以文件是否真的写成为准。
- **push 前必须** pull --no-rebase origin main（merge，不 rebase），远端会被题材池自动提交占位。
- **版本表是第一道 blocking**：ci.yml 第 24 行一红，后面的 workflow_contract 与 pytest 全部 skipped。改 src 下被收录的文件后必须跑 version_table.py --write。

## 九、2026-12-14 交接补充（12-14 夜）

### 9.1 交接必读文档（按用途）

| 用途 | 文件 | 说明 |
|---|---|---|
| 当日验收唯一权威 | `docs/ACCEPT_2026-12-14.md` | 早报 10 项、晚报 8 项、第三位收件人、第七节更正、第八节补验、第九节 12-13 周末闸补验 |
| 下一步待办总表 | `docs/TODO_2026-12-14.md` | 12-15～12-27 时点表 + 共振捕捉 / 新闻筛选评级 / 题材管理三专项；未排期挂项与明确不做在第四～六节 |
| 教训 | `docs/LESSONS.md` | 至第六十四条（第六十一～六十三条 12-14 新增，第六十四条 12-14 夜补录 12-13 教训） |
| 共振专项 | `docs/RESONANCE_MODEL.md` | 含附录 A（顾问七轮沟通备忘与初步结论 9 条）；详细原文见 `docs/RESONANCE_ADVISOR_SYNTHESIS.md`，冲突以原文为准 |
| 题材专项 | `docs/THEME_OPS_MODEL.md` | 十一节待办、十三节排期 |
| 进展与原因 | `docs/PROGRESS.md` | 至 12-12 十七节（107 节 6001 行）；12-13 排期见 PROGRESS，12-14 验收见 `docs/ACCEPT_2026-12-14.md` |
| 已作废留痕 | `docs/MONDAY_CHECKLIST.md` | 12-07 首跑清单，12-13 加作废横幅，12-14 夜横幅指向改为 `docs/TODO_2026-12-14.md` |

两份记录冲突时，以更晚、带提交号的那份为准（`docs/LESSONS.md` 第六十二条）。

### 9.2 本次会话（2026-12-14）产生的决定、规则与踩坑

| 日期 | 事项 | 结论 | 依据 / 落点 | 提交 |
|---|---|---|---|---|
| 2026-12-14 | 早报延迟 74 分钟根因 | 非调度故障：`docs/_posts/*.md` 被 `.gitignore:58` 忽略，`stamp_build_marker.py` 的 `git status` 判据误判「本期未生成」，部署与长图整步跳过；修复后用户手动重发，10:49 是重跑启动时间。`docs/ACCEPT_2026-12-14.md` 第 54 行与第七节原「原因待查」已划线作废 | `docs/ACCEPT_2026-12-14.md` 第七节；`docs/LESSONS.md` 第六十一条、第六十二条 | `2c59273` |
| 2026-12-14 | 12-14 晚报两项人工目检补验 | 主线追踪标题通过（`<h2>主线追踪</h2>` 下直接列题材行）；signal 8 条中 7 条带主语、1 条缺主语（机器人概念） | `docs/ACCEPT_2026-12-14.md` 第八节 | `e69a0c0` |
| 2026-12-14 | signal 缺主语根因与修复（用户定「要补」） | 非模型漏写：`scripts/post_market.py` 的 `_prune_focus_signal_names` 剔掉票池外票名后断句（12-11 已有 4 处同类）。改法：剔名后若 signal 不含本条 `stocks` 任一票名，用本条第一只票名补句首；补的与剔的一起落 `data/focus_prune/<date>.json` 的 `subject_filled`；新增 `tests/test_focus_signal_subject.py` 5 条，全量单测通过；12-15 晚报起生效，12-14 已发页面不回改 | `scripts/post_market.py`、`tests/test_focus_signal_subject.py`；`docs/LESSONS.md` 第六十三条 | `1c8396d`（代码）、`7d80ad3`（文档） |
| 2026-12-14 | 下一步总表 | 新增 `docs/TODO_2026-12-14.md`：12-15～12-27 时点表 + 三个专项 + 未排期挂项 + 明确不做 | `docs/TODO_2026-12-14.md` | `9bf3361` |
| 2026-12-14 | 共振模型顾问备忘 | `docs/RESONANCE_MODEL.md` 追加附录 A（七轮沟通一览、初步结论 9 条），第三节进度表补一行 | `docs/RESONANCE_MODEL.md` 附录 A | `9eed697` |
| 2026-12-14 | 核对 12-13 附件《12月下旬优化计划》8 节 | 除两处缺口外全部落地或已并入总表：补 `docs/LESSONS.md` 第六十四条（「三类线索」教训，12-13 漏补）；补 `docs/ACCEPT_2026-12-14.md` 第九节（12-13 周末闸补验：落盘 / 提交 / 页面三项为零，Actions 日志 `ok=false` 未核）；`docs/MONDAY_CHECKLIST.md` 横幅指向改为 `docs/TODO_2026-12-14.md`；刷新 `docs/version-table.md`（`scripts/post_market.py` 在 `1c8396d` 后未更新，`--check` 恢复一致，34 行） | `docs/LESSONS.md`、`docs/ACCEPT_2026-12-14.md`、`docs/MONDAY_CHECKLIST.md`、`docs/version-table.md` | `2f52d86` |

### 9.3 本次沉淀的规则（LESSONS 第六十二～六十四条）

- 第六十二条：作废一个结论时，全仓库检索该结论关键词，每一处都标「已更正，见 X」；两份记录冲突时，以更晚、带提交号的那份为准（2026-12-14，`docs/ACCEPT_2026-12-14.md`、`docs/LESSONS.md`）。
- 第六十三条：代码对模型文本做删除或替换后要回看句子是否还成立（主语、指代、标点）；剔名后缺主语用结构化判据检查并补回，补与剔都落盘（2026-12-14，`scripts/post_market.py`、`data/focus_prune/<date>.json`）。
- 第六十四条：判定「能力缺失」前按「文件名 + 接口域名 + 报表名」三类线索各查一次（2026-12-13 教训，2026-12-14 夜补录，`docs/THEME_OPS_MODEL.md` 11.4 节）。

### 9.4 完整交接必读文档清单（2026-12-15 补，2026-12-14 节 9.1 只列了 12-14 会话直接相关项）

**仓库位置、文档位置与本地环境（2026-12-15 补，新会话先照此设置）**

- 仓库根目录：`C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon`（Windows；下文相对路径均相对它）
- 踩坑提示：原 OneDrive 路径（`C:\Users\kenny\OneDrive`，现已整目录为空）没有仓库、文档或数据，新会话不要从那里找，一律以本仓库根目录为准
- 文档位置：全部交接与专项文档在 `docs/`；本轮新增交接文档为 `docs/HANDOFF_2026-12-14.md`、`docs/NEW_ASSISTANT_BRIEF.md` 第九节、`docs/TODO_2026-12-14.md`、`docs/ACCEPT_2026-12-14.md`；根目录 `README*.md` 是上游产品文档，不是交接必读
- 命令通道（本机）：`local_exec_command` 走 cmd，命令前缀 `cd /d <仓库根> & chcp 65001`，多条用 `&` 连接；多行 Python 先写 `scripts\_xNN.py` 再跑、跑完删；小文件用 `local_read_file`，大文件（如 `docs/PROGRESS.md` 6001 行）返回二进制提示时改用脚本读
- Python 与测试：用 `.venv\Scripts\python.exe`（含 openai/feedparser/pytest）；跑测试 `.venv\Scripts\python.exe -m pytest tests -q --no-header -p no:cacheprovider`（全量约 1600+ 项）
- git：本机已配代理，`git fetch origin main` + `git merge origin/main --no-edit`（不 rebase）；推送后比对 `git rev-parse --short HEAD` 与 `git ls-remote origin refs/heads/main`；看 gh-pages 页面先 `git fetch origin gh-pages --depth=1` 再 `git show FETCH_HEAD:post-market/<date>.html`
- 提交前自检：`.venv\Scripts\python.exe scripts\version_table.py --check`（改动被版本表收录的文件后先 `--write`）
- 注意：`docs/HANDOFF_GATE.md` 第六节的本地环境写于 12-05（git/python 走 `..\tools\`、python 无 pytest），本次会话实测以 `.venv\Scripts\python.exe` 与直接调用 `git` 为准；不要用 kuku_github 连接器拉仓库内容（以本地仓库为准）


**第一层：入口与总览（开新会话先读，按顺序）**

| 顺序 | 文件 | 用途 |
|---|---|---|
| 1 | `docs/HANDOFF_2026-12-14.md` | 本次会话全过程交接：整体目标、六阶段还原、全会话未完成项、约束、待确认 |
| 2 | `docs/NEW_ASSISTANT_BRIEF.md` | 新助手接手叮嘱（六条主线 + 第九节 2026-12-14 交接补充） |
| 3 | `docs/HANDOFF_GATE.md` | 主营闸门交接说明（开新上下文先读；四档口径、本地环境、踩坑、抓取与运维经验） |
| 4 | `docs/ROADMAP_AND_OPS.md` | 优化路线与运维手册（核心原则、优先级总表、配套文档清单） |
| 5 | `docs/TODO_2026-12-14.md` | 下一步验收与待办总表（12-15～12-27 时点表 + 三专项 + 挂项 + 明确不做） |
| 6 | `docs/ACCEPT_2026-12-14.md` | 12-14 验收唯一权威记录（九节） |
| 7 | `docs/LESSONS.md` | 教训与可复用规则（至第六十四条） |
| 8 | `docs/PROGRESS.md` | 进度台账（为什么；至 12-12 十七节，107 节 6001 行） |

**第二层：专项模型与口径（接手对应专项前必读）**

| 文件 | 用途 |
|---|---|
| `docs/NEWS_FILTER_MODEL.md` | 新闻筛选评级机制优化：评估要点、闸门落地、埋点与回验口径、待验收判据（12-15 建） |
| `docs/RESONANCE_MODEL.md` | 共振捕捉模型：进度、待办与验收计划（含附录 A 顾问备忘） |
| `docs/RESONANCE_ADVISOR_SYNTHESIS.md` | 第三方顾问七轮建议整合详细原文（与附录 A 冲突以它为准） |
| `docs/THEME_OPS_MODEL.md` | 题材管理与优化：进度、口径与验收计划（1031 行） |
| `docs/DATA_SOURCES.md` | 外部数据源清单（201 行） |
| `docs/DECISION_2026-12-11_resonance_caliber.md` | 共振口径 v2：定稿与依据（661 行） |
| `docs/DECISION_2026-12-11_ths_hot_list.md` | 同花顺概念热榜：接口实测与取数口径（267 行） |
| `docs/STATUS_2026-12-10_resonance_v2.md` | 共振口径 v2 验收与待办（303 行） |
| `docs/FIX_2026-12-11_resonance_model_judge.md` | 共振判定交给模型 + 占比口径统一与定值（276 行） |
| `docs/FIX_2026-12-11_theme_tape_v3_shadow.md` | 筹码质量字段 + 规模无关判据 v3（影子并行） |
| `docs/FIX_2026-12-11_news_recall_watch.md` | 新闻召回补口、观察档透出、回验观察档 |
| `docs/EVAL_2026-12-11_ths_concept_members.md` | 同花顺概念成员表：只读接入与六日回放 |
| `docs/DESIGN_2026-12-11_resonance_dependency.md` | 共振块对 lianban 的依赖边界 |
| `docs/DESIGN_2026-12-10_p05_overseas_linkage.md` | P0-5 与 8 条延伸：设计 |
| `docs/risk-filters.md` | 四档个股池的风险筛子（口径定义在 `src/processing/focus_history.py`） |
| `docs/MAINLINE_MAP_GAP.md` | 主线映射表覆盖缺口（交接文档，含 12-08 更新；根目录 `MAINLINE_MAP_GAP.md` 只是第十节片段） |
| `docs/AUDIT_2026-12-12_tradability_crosscheck.md` | tradability 交叉校验的独立性（审计意见） |
| `docs/AUDIT_2026-12-09_morning_review.md` | 12-09 早报第三方评估：逐项裁决 |
| `docs/FIX_2026-12-10_pm_feedback.md` | 12-10 晚报读者反馈八条：定性与处置 |
| `docs/FIX_2026-12-10_test_triage.md` | 既有测试失败定性 |
| `docs/FIX_2026-12-10_artifact_paths.md` | 测试污染真实 data 目录：埋点路径修复 |
| `docs/FIX_2026-12-10_uv_lock.md` | uv.lock 每次被改写：锁格式降级 + 锁已过期 |
| `docs/INVESTIGATE_2026-12-10_news_timeliness.md` | 新闻时效三条查证（P1-6 / P1-7 / P1-8） |
| `docs/INVESTIGATE_2026-12-10_theme_membership.md` | P0-3 / P0-4 溯源：三只票为什么蹭上概念 |
| `docs/INCIDENT_2026-12-10_intraday_brief.md` | 12-10 上午 10:44 出了一份盘中晚报（事故记录） |
| `docs/INCIDENT_2026-12-11_morning_cron_late.md` | 12-11 00:56 早报空跑一次并判红（事故记录） |
| `docs/DISCUSS_2026-12-10_share_card.md` | 分享卡片：讨论结论 |
| `docs/MONDAY_RESULT_2026-12-07.md` | 12-07 首跑验收结果 |
| `docs/PRIOR_REVIEW_MODEL.md` | 昨日观点回验模型：口径、落盘、验收与待改项（12-18 建） |
| `docs/DATA_SIZE.md` | 落盘保存内容与容量统计（12-18 基线） |
| `docs/API_FALLBACKS.md` | 外部抓取接口降级与踩坑处理（thsdk/东财/腾讯/新浪） |
| `docs/OPEN_ITEMS.md` | 未结待验收与待办总表（12-19 起） |
| `docs/TODO_2026-12-19.md` | 12-19 待验收与待办（周六；题材 ⑦/⑨） |
| `docs/version-table.md` | 版本表（CI 硬闸，由 `scripts/version_table.py --write` 生成，不要手改） |

**第三层：历史记录（查历史用，不是现行清单）**

- `docs/TODO_2026-12-13.md`、`docs/TODO_2026-12-11.md`、`docs/TODO_2026-12-10.md` — 历史待办
- `docs/ACCEPT_2026-12-11.md`、`docs/ACCEPT_2026-12-10.md`、`docs/ACCEPT_2026-12-10_night.md`、`docs/ACCEPT_2026-12-09.md`、`docs/ACCEPT_2026-12-08.md` — 历史验收
- `docs/MONDAY_CHECKLIST.md` — 12-07 首跑清单，已作废留痕（横幅指向 `docs/TODO_2026-12-14.md`）
- `docs/attic/README.md` — 归档说明（`docs/attic/` 里的 patch 不能 apply）

**第四层：产品/配置参考（按需，上游通用文档，不是本项目交接必读）**

- `docs/configuration.md`、`docs/scrapers.md`、`docs/scoring.md`、`docs/profiles.md`、`docs/extractors.md`、`docs/twitter-cookies.md`、`docs/chatgpt.md`、`docs/agent-skill.md`、`docs/horizon-hub-design.md`、`docs/index.md`
- 根目录 `README.md`、`README_zh.md`、`README_ja.md`

## 十、2026-12-18 交接补充（12-18 夜）

- **最新入口**：`docs/HANDOFF_2026-12-18.md`、`docs/TODO_2026-12-18.md`、`docs/ACCEPT_2026-12-17.md` 第二十三节（12-18 验收）；12-18 专项文档见 `docs/AUDIT_2026-12-18_morning_quality.md`、`docs/AUDIT_2026-12-18_evening_quality.md`、`docs/AUDIT_2026-12-18_news_filter_content.md`。
- **12-18 早报审计**：P0=0、P1=9、P2=13，修复提交 `f46e804`；方向类问题只加提示词，待 12-21 早报验收后再定是否硬校验。
- **12-18 晚报审计**：P0=0、P1=10、P2=11；5 条口径已确认（回检方向词、兑现统一主线追踪口径、资金榜五类属性板块剔除、回检模板一一对应、英文标题译中文并括号保留原文）；其余 P1/P2 列入 `docs/TODO_2026-12-18.md`，代码尚未全部落地；已落地重叠项为 `_clamp_watch_turnover` 与领涨股涨幅东财/腾讯兜底。
- **新闻筛选**：五类噪声写入 rubric 负面清单、去重 `keep_extra` 最多保留两个不同角度（跨板块不互并）已落地，12-21 起生效；配额驱动继续暂缓到 12-25；`tradability` 维持仅中国股市；主文档 `docs/NEWS_FILTER_MODEL.md` 第十二节已收齐数据是否足够、三个缺口、是否调用技能等结论。
- **大盘成交额**：12-18 晚报起主源同花顺、东财兜底、都失败保留连板网原值；口径沪深两市不含北交所。
- **昨日回验**：模型回验 12-18 起生效，结果落盘 `data/prior_review/{date}.json`；12-18 为 3 条接受、1 条拒绝。
- **已知遗留**：全量 pytest 仅 `tests/test_mcp_run_store.py::test_list_runs_returns_desc_order` 偶发失败，单独重跑通过；12-18 已发页面与落盘数据不回改，修复自 12-21 起生效。
- **12-18 夜补文档**：新增 `docs/PRIOR_REVIEW_MODEL.md`、`docs/DATA_SIZE.md`、`docs/API_FALLBACKS.md`、`docs/OPEN_ITEMS.md`、`docs/TODO_2026-12-19.md`；12-19 待验收与待办见 `docs/TODO_2026-12-19.md`，12-19 起未结总表见 `docs/OPEN_ITEMS.md`。


- **仓库与工作流规则（12-18 夜补）**：实际 git 仓库为 C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon；会话绑定的 D:\OneDrive\文档\KuKu\Horizon项目功能迭代 不是仓库。工作流文件默认不擅自改；已排期任务明确要求改时，先出最小 diff 经用户确认，只改目标文件的目标步骤，不改其他工作流/触发条件/权限/分支保护。
