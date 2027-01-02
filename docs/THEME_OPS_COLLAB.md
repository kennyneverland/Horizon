# 题材管理优化工作协同

> 用途：题材管理优化专项自 2026-12-19 起由协同团队负责，本文件是该团队与 Horizon 项目主团队之间的内部协同入口。模板沿用原团队交接文档《题材管理优化工作协同-原团队》，内容截至 2026-12-19 已核实信息。
> 主团队只按本文件了解进展、不主动改动本专项内容；涉及跨专项改动（gate_shadow、theme_picker、候选链路、共振块、已发早晚报）先经用户确认。
> 更新约定：只追加不重写历史；每项写清口径、生效时点与验收方式；冲突时以更晚、带提交号的记录为准。
> 记账约定（2026-12-19 用户定）：以后每项相关工作完成后，直接记入「二、成果 / 进展」（写清做了什么、提交号、生效时点与验收方式）；待验收/待办/待拍板只在第四节维护。
> 分工约定（2026-12-19 用户定）：本文件用于跨团队协同和对齐；`docs/THEME_OPS_MODEL.md` 用于 Horizon 项目统一文档记录。两者保持同步更新：本文件进展、缺口、拍板变动时，同一轮同步主文档进度表/待办状态。

## 一、工作范围

“主线矩阵题材 ↔ 同花顺概念的覆盖率”实际由三条口径不同的链路组成，数字要分开看：

- **晚报「主线强度」**：矩阵当天每条有效行（原有行和新出现行）能否匹配一个同花顺概念或行业板块，并取到当日涨跌幅。
- **题材池 759 个题材 × 同花顺概念成员表**：有多少题材能查到同花顺板块成员，以及映射表建了多少条。
- **主线映射表 mainline_map.json**（矩阵行名 ↔ lianban 题材池，不涉及同花顺）：用于给早报附加「主线状态」。

另有一条贯穿工作：闸门影子与回看指标（12-03～12-05 定，包含 gate_shadow、data/verify、PROGRESS §18 阈值表）和人工补丁登记（12-19 建档）。

**报数规则**：报覆盖率必须同时报分母和上限（矩阵当天行数）；「在册 / 可达 / 实际用到」三个数不能混。

**不在本专项范围**：新闻筛选评级、共振阈值/判定（冻结值 C_RESONANCE=0.1、C_WATCH=0.05、M_FLOOR=8、N_MAX_FOR_C=150）、早报/晚报内容口径；已发页面与落盘不回改，修复自下一期起生效。

**明确不做（与 THEME_OPS_MODEL 第八节一致）**：不为宽泛题材做合并口径（数字经济、华为概念已裁定不做）；不自动改名，只靠 alias 承接；未标注的 strength 不参与权重；约 692 个非题材分类标签已批量豁免，不逐条补。

## 二、成果 / 进展

### （一）主线强度（矩阵行 → 同花顺板块）

- 取数从“仅概念池一级匹配”改为每次无条件拉取同花顺全量 387 个概念板块（gnzjl），命中从 5/13 提到 10/13；对不上的走行业池（食品饮料、零售、美容护理、地产链），再走三级「涨停家数校验」（医药靠 2 家涨停对到医疗服务）。
- 维护三张手工表：概念别名 14 条（芯片、PCB、华为、光通信→共封装光学(CPO)、化工、烟草制品、基础建设→PPP概念等）、行业池别名 8 条、合成口径 2 条。
- 新出现题材逐条处理：
  - 物理AI（12-16 首现；同花顺 387 个概念无此名、App 有细分但接口无板块；先拟「多模态AI+机器视觉」，涨停数反查不通过，决定改为「多模态AI+无人驾驶」等权合成，12-16 回放 +0.1%，覆盖 lianban 3 只涨停）；
  - 端侧AI（12-17 首现；取 AI眼镜+智能座舱+智能音箱+智能穿戴 四项等权，12-17 复算 +1.6%，覆盖 9 只涨停中 6 只，不纳入消费电子概念）；
  - 基础建设 → PPP概念（覆盖 72.7%，参考级）。
- 12-16 回放 9 条主线全部命中（含行业池）；12-18 按当前规则复算，概念池命中 6/9，缺海南（当日新行）、电力、地产链（地产链可由行业池房地产补中）。

### （二）题材池 × 同花顺成员表

- 成员表从 3 块扩到 327 块（概念 52→243、行业 17→73、自建 8、合成 3；与 THEME_OPS_MODEL 结构事实表及 data/ths_concept_members.json 核对一致，原团队附件写的 241 应为 325 块时点数），成员 46,396 条（含重复）；同名命中从 54/759（7.1%）提到 299/759（39.4%）。
- 事件类 13 个标签不建块，非题材缺口豁免约 692 个；56 个行业块缺口四轮补齐清零（种子股反查内部 id，最后 3 个走问财名单并记了重刷路径）。
- 映射表 ths_theme_map.json：map 67 / alias 7 / dedupe 1 / concept_merge 1；覆盖率记录 34 条（main 16、reference 9、insufficient 6、suspended 3），只有 main 进主读数。
- 打标源自 12-13 起改为同花顺为主、东财兜底：影子对照同花顺直连 57.0% vs 东财 39.5%，标签数 816 vs 777，58/59 只有命中；CI 不装 thsdk，避免访客账号被限流后静默回落造成口径漂移。
- 对比验证（759 × 80 块）：同名 54 个题材 92.1% 的 lianban 成员落在同花顺块内，同花顺块反而更宽（中位 1.75 倍）；真正的问题是粒度断层——28.6% 题材只能匹配到 >600 只的巨块，严格可用映射（覆盖≥80% 且块≤3 倍）只有 7.5%。

### （三）主线映射表（矩阵行 ↔ 题材池）

- 从静态 16 行表改为每日动态解析（name/alias/inner/contains/members 五层）+ 人工 alias 边 + 自动映射 workflow（每交易日 20:10 跑 maintain_mainline_map.py --apply），已自动写入美容护理、脑机接口、酿酒、旅游、烟草制品、电力、地产链、天然气、锂电池、基础建设等十余个新行。
- 12-18 实测：38 条线、211 个挂载、206 个有效题材名，在册覆盖 206/759 = 27.1%；矩阵当天 13 行在册，实际用到（RESOLVED now）89/759 = 11.7%，可达 76/759 = 10.0%。上限仍是矩阵当天行数，距文档设的 ≥70% 目标还远。
- 12-19 复核 data/mainline_map.json：当前 39 条线、212 个挂载（较 12-18 实测多 1 条线、1 个挂载）；覆盖率数字待下次复算时按新值更新，不沿用旧值混报。

### （四）12-03～12-05 历史讨论的落实

- crosswalk 全量重建 2145 对、360/759 = 47.4%；行业↔题材共现层 industry_theme_map.json + board_theme_map 两层消费，12-07 验收 strong 5 / partial 18 / weak 1，unmatched 7 全为业绩、持仓、区域类。
- 影子记录入库、rule_version 字段已加；data/verify 入库（现有 10 个文件）；verify / from_high / fund_note 三行「零数据也打一行」已改；回看阈值表落 PROGRESS §18（carrier 口径修正、连续 3 日或 20 日均值才退回的元规则）。
- CI 拆成 contract / localized 两个并行 job；本地 .venv 可跑 pytest；「前 12 只＝近 3 月强度 top12」写入 MEMBER_RANK_PROMPT 与 HANDOFF_GATE；桥接消费端分层改为 share+rev_share 三档；36,125 与 36,128 的差已解释（3 个成员无六位代码）。
- 人工补丁登记：_patches.md 12-19 建档并补录 8 行（ee957ff）；_code_supplement.tsv 7 条由前接手团队用行情接口按代码反查证券名称写入（影响补涨候选与早报关联个股池，单人核对、待独立复核）；_pcb_full.tsv 179 只依据 12-03 lianban PCB 题材页原文整理，仅留档、无脚本读取、不进判定层。
- 题材关键词接定期任务（12-19 完成，待 12-20 周日 22:00 首次触发验收）：mine_theme_terms.py 重跑 633 组、data_as_of=2026-12-19、新增 0 组/删除 0 组/新增 42 词/删除 40 词；theme-pool.yml 经确认以最小 diff 加「Mine theme keywords (Sunday only)」步骤并一并提交 data/theme_keywords.json（ed02eac、d9b9d70、1f99c45）。
- 第三批 ⑨ 人工补丁登记已建档并登记（fec87ef、ee957ff）；⑧ 四模块处置与第 13、14 项已排期（见第四节）。

### （五）生效时点

- 12-19（周六）无早报、无晚报；周末闸整步跳过。
- 12-20（周日）22:00（北京）theme-pool.yml 首次周日步骤触发，待验收。
- 12-21（周一）起 12-18 晚报审计修复生效（非本专项主责，仅知会）。

### （六）文档与协同（12-19）

- 新建协同团队工作文档 `docs/THEME_OPS_COLLAB.md`（84f0962），按原团队交接文档《题材管理优化工作协同-原团队》模板重排（39f1c6e）：工作范围、成果/进展、经验 17 条、缺口分待验收/待办/待拍板，补齐原文档示例与编号。
- 与专项核心文档 `docs/THEME_OPS_MODEL.md` 核对对齐（07cc384）：成员表概念块数改 243（与结构事实表及 `data/ths_concept_members.json` 一致，成员 46,396 条）；补 12-19 主线映射 39 线/212 挂载复核；主文档进度表补 12-19 三行（⑨、⑦、协同文档）、P0 处加状态补注、12-19 入口补协同文档；协同文档补「明确不做」与 12-25 共振 v3 知会项。
- 与主团队确认协作规则（12-19）：主团队已同步至 0b90edb 并通读本文件；其补充处标注「【主团队补记 2026-12-19】」及原因；docs/TODO_2026-12-19.md 中第三批 ⑦、⑨ 不再另记一套，专项新进展以本文件与 THEME_OPS_MODEL.md 为准。


### （七）12-19 状态盘点与首批动手（周六，无早晚报）

- 状态复算（`scripts/check_mainline_map.py` 12-19 实跑）：主线映射表 39 条线 / 212 个挂载 / 207 个有效题材名；在册覆盖 207/759 = 27.3%；矩阵当前 14 行，当日可达 77/759 = 10.1%，实际用到 90/759 = 11.9%。较 12-18 实测（38 线/211 挂载/206 名）多 1 条线（核电 → 核能核电，12-19 凌晨自动映射提交 23e3f59）。
- `docs/MAINLINE_MAP_GAP.md` 顶部横幅更新为 12-19 实跑值（原仍为 12-08 的 99/759 = 13.0%），保留 12-08 数值作为历史对照。
- `data/mainline_map.json` 的 note 补记：矩阵行名已改为流动、映射表每日动态解析 + 自动映射；原文「固定 16 行」为 12-06 时点记录已过时（主文档 P1 第 7 项）。
- 第三批 ⑧ 四模块调用链只读重盘（正式处置仍按排期 12-21～22）：`concept_source` 被 `build_theme_from_limitup.py` 加载并调 `fetch_primary` / `filter_themes`；`theme_alias` 被 `post_market.py` 共振同义表调用（`combined_mapping` / `build_from_members` / `MANUAL`）；`focus_ledger` 被 `post_market.py` 多处调用（`latest_before` / `BUCKETS` / `stats` / `verify` / `record`）；`zt_pool` 被 `post_market.py`、`build_theme_from_limitup.py`、`build_theme_streak.py`、`check_theme_next_day.py` 调用。初步结论：四模块均保留，旧「零导入」名单已全部失效。

### （八）12-20 项提前动手（12-19 晚）

- #16 `_code_supplement.tsv` 7 条独立复核（12-19 完成）：用独立于原写入方的全 A 股名称-代码表 `data/stock_codes.json`（5581 只）逐条核对 7 条 name→code，**7/7 一致**；并与 `data/theme_pool/pool.json` 成员名、`log/industry_em.json` 行业分类交叉印证（北京银行→银行、春立医疗/安杰思→医疗器械、英科再生→塑料制品、三一重能→风能、中策橡胶→轮胎、金徽酒→白酒，均与名称相符）。结论：7 条全部通过，无需修改。生效时点：即时（数据未改，仅验收结论）。
- #15 concept 索引扩容已启动（12-19 16:23）：从 `pool.json` 去重得 5387 个六位代码，扣除索引已有 1411，待抓 **3976 只**；后台进程顺序抓取同花顺 F10 概念页（约 2.2 秒/只，预计约 2.6～2.8 小时、19:00 前后完成），每 50 只落盘一次索引、每只写入 `.cache/stock_concepts_raw.json` 断点缓存，日志 `log/_expand_concepts.log`。抓完需跑 `scripts/build_theme_crosswalk.py` 重建 crosswalk 并对照条数。**12-19 21:24 完成验收**：日志 `DONE added=3421 failed=5 total=5382`；索引 **5382 只**（目标 5387，5 只失败：300984 金沃股份、605166 聚合顺、688129 东来技术、301088 戎美股份、002936 郑州银行，重试仍无概念数据），空概念 0，概念行合计 67,574、均值 12.56，4 片各 791,353 字节；crosswalk 重建后 `pair_count` **2,144→19,146**、`by_theme` **359→758**（759 题材）、`built_at` 2026-12-19T21:47:04。
- 同花顺官方 Financial-API 小样本实测（12-19，Key 已配本机用户环境变量，未入库）：涨停池 12-18 共 57 只、57 只均有涨停原因，与本地东财 zt_pool 50 只交集 50（东财 50 只全部被覆盖，API 多 7 只：000010/002501/002514/002547/301030/603825/603843，属源间口径差）；概念板块目录 `cn_concept` 390 个；`华为昇腾` 886058.TI 成分股 117 只；热股榜返回 30 只。四类接口均 HTTP 200 且 code=0。结论：接口可用，先作为 lianban/东财的补充与兜底；是否接入定期任务待定（需先评估日额度与工作流 Secrets）。
- #5 三项回看指标首算（12-19，`scripts/compute_gate_metrics.py` → `data/gate_metrics/2026-12-19.json`；gate_shadow 11 日 12-07～12-18、zt_pool 10 日）：**carrier 占推荐票比例 35.31%**（票级均值，阈值 ≥5%，未触发）；**涨停漏判率 5.48%**（均值，阈值 ≤10%，通过，仅 12-09 单日 11.32% 超线不动作）；**资金承载标注覆盖率 0.0%（0/2801）**，因标注尚未实现（#10 已排 12-26），12-19 用户定：不按「退回闸门」处理，记入 12-26 #10，上版式后复算。
- #15 concept 索引完整解析理由（12-20 完成）：第一轮全量重抓（01:36 DONE 5382/5382）后校验发现解析仍截在 45 字——同花顺 F10 完整解析位于概念行后的隐藏展开行 `extend_content`，原解析只读摘要单元格；校验中止并回滚旧索引。修复 `stock_concepts.py` 解析展开行并设 `DESC_LIMIT=0`（f0caa2d），以 000006 验证理由 30→124 字、概念测试全过；第二轮 07:19～10:49 重抓 5382/5382 失败 0，11:30 收尾写回：**67,582 条概念中 30,046 条 >110 字、最长 967 字**，索引 4 片共 **11.69MB**（旧 3.17MB），crosswalk `pair_count` 19,146→**19,150**、`by_theme` 758 不变，`check_theme_map_keys --quiet` 通过（efcede1）。497 只概念列表与 12-19 不同，属源站 12 小时更新。旧索引 095720e 与中途快照 360f0b8 仍在 git 历史（约 5.5MB），用户确认暂不改写历史。

### （九）12-20 推荐票市值分档自动闭环

- 目标：推荐票市值不只落盘中位数，而是形成「回验→分档统计→模型调权→次日排序读取」自动闭环，不靠人工查看。
- 回验：`focus_ledger.verify()` 为每只推荐票写次日涨跌幅、是否涨停、连板数（ade6c8a）。
- 分档：小盘 <50 亿 / 中盘 50–200 亿 / 大盘 ≥200 亿，近 20 个回验交易日统计命中率、平均涨跌幅、涨停率，落 `data/gate_metrics/market_cap_bands.json`。
- 调权：模型读分档统计输出 0.5–1.5 权重，写 `data/strategy/market_cap_weights.json`（版本、理由、生效日、历史）；样本不足或模型失败保持原权重。
- 生效：`focus_ledger.record()` 按权重排序推荐票并写 `band` / `band_weight`；`post_market.py` 每晚回验落盘后调用。首轮无回验样本，权重默认 1.0，12-21 回验后开始生效（abc2882）。
- 边界：推荐因子整体合理性仍按定期复盘判断，不在日常自动调权范围；计划已并入 `docs/TODO_2026-12-21.md`（33b0784）。

## 三、经验（已写进 LESSONS.md / PROGRESS）

1. 报覆盖率必须同时报分母和上限（矩阵当天行数）；「在册 / 可达 / 实际用到」三个数不能混。
2. 矩阵行名是流动的，覆盖率是随新行名持续建映射的过程，未命中要落盘（mainline_map_pending.json）。
3. 不用字面包含猜复合新词（AI疫苗）；机器出候选、人确认后写别名表。
4. 同名板块不等于同一个东西：映射要过三关（解析到 id → 抓回成员 → 与 lianban 成员对表）；比值看宽窄，覆盖率看同源。
5. 候选要全部试完按覆盖率择优，不能首个命中即止（PCB 应取 242 只的 PCB概念，而非 47 只的印制电路板）。
6. App 里看得到 ≠ 接口有板块，四条路径走完才下「App 有、接口无」的结论。
7. 没有对应板块时，宁可用等权合成并标注口径，也不硬套单一板块；合成方案要过涨停数反查。
8. 派生池的左项决定它是不是那个题材（Kimi应用 ⊂ AI应用）；补映射前先查 map/concept_merge/source_note 三处，不绕开已定收窄口径。
9. 展示层别名表（_STRENGTH_ALIASES）与共振映射表（ths_theme_map.json）职责不同，不得合并，删前先核清用途。
10. 宁可留空也不误导：酿酒不配白酒概念，食品饮料、医药、零售故意不配别名。
11. 规则改动必须打版本标记（rule_version），否则 20 天后样本混版本，归因不了任何一版。
12. 零数据也要打一行日志（verify / from_high / fund_note），否则分不清「没跑」和「跑了没数据」。
13. 口径写错要改定义：全池 carrier 37.8% 是分档均衡度，推荐票里的 carrier 占比才是「有没有压小票」的信号。
14. 阈值配元规则：单日触发只记录，连续 3 个交易日或 20 日均值触发才动作。
15. 数据补丁要登记来源、时间与核实方式；只有「已核实」无依据的记待复核（_patches.md）。
16. 改映射后必须跑三条基准样本回归（DeepSeek / 人形机器人 / 华为昇腾）+ scripts/check_theme_map_keys.py --quiet，前后计数写进进度。
17. 分片不是备份：theme_index.json.gz.b64 与 stock_concepts.json.gz.b64 的 .p2/.p3/.p4 是切块分片，删任一片读坏。

## 四、尚存缺口 / 未跟进 / 待定

### 4.1 待验收

| 时点 | 事项 | 验收口径 |
|---|---|---|
| 12-20（日）22:00 | theme_keywords 首次周日跑 | 日志有新增/删除组数与词数；data_as_of 为 12-20；周一至周六不跑；gate_shadow 读取正常；无候选逻辑改动 |
| 12-20（日） | 第 12 项美股映射首次写回 | **12-20 已核对**：`check_us_movers_map.py` 152/152 命中、0 失效；`sync_us_movers_map.py` 报告池 759 active、命中 152/152，无失效项故无需 `--apply` 写回（未生成 decisions.json）；「连续两周无静默空热度」从本次核对起算 |
| 12-21（一）晚报 | 推荐票市值分档自动闭环首轮 | `data/gate_metrics/market_cap_bands.json` 有样本；`data/strategy/market_cap_weights.json` 记版本与理由；`focus_ledger.record()` 输出 `band`/`band_weight`；日志有 `market_cap_loop:` 行 |
| 12-27（日） | 月度全量桥接 + 落盘月检 | theme-crosswalk 10:00 自动跑成功、built_at 晚于题材池；月检看 data/size_log.jsonl 与阈值 |
| 每周 | 热榜 fresh/warming 周对照 | 含 FRESH_MAX_AGE_DAYS=5 / WARMING_MAX_AGE_DAYS=20 两档回验；冰雪产业×旅游观察 |

### 4.2 待办

> 注：下表 12-03～12-05 遗留项（5～14）及待拍板项（6、10、15、16 等）已于 12-19 晚经用户确认全部由协同团队承接，具体落点见第七节「下一步计划」。

| 时点 | 事项 | 说明 |
|---|---|---|
| 12-21～22 | 第三批 ⑧ 四模块处置（12-20 已收口） | concept_source / theme_alias / focus_ledger / zt_pool 均有实际调用方，结论均保留；不按旧「零导入」名单删除；详见 MODEL 12-20 补记 |
| 12-23 | 第 13 项 同花顺概念进模型候选 | 动判断层，落地后观察一周；单独提交，与第 14 项错开 |
| 12-24 | 第 14 项 别名表 + theme_aliases 补写方 | 只收有据可查的别名（人工显式条目 + 成员表反推），不做自动同义合并 |
| 12-25 | 共振 v3 转正判定 + 共振参数综合回顾 | 共振专项主责，本专项仅知会、不排工；13/14 压在其前是为了让 v3 判定对应一段稳定口径 |
| 题材侧（原缺口） | 12-18 新行「海南」无同花顺板块映射；「电力」概念池对不上；地产链靠行业池补；物理AI、端侧AI 在 ths_theme_map.json（共振/隔日回验口径）仍无映射 | 改映射须过三关与三条基准回归；主线映射在册 207/759 = 27.3%（12-19），距 ≥70% 目标仍远，上限受矩阵当天行数（14 行）约束；MAINLINE_MAP_GAP 横幅已于 12-19 更新；覆盖率提升靠每周新行建映射与矩阵行数，已排 12-21 题材侧收尾、每周复核 |
| 已到期（12-19） | 回看三项指标：carrier 占推荐票比例、涨停漏判率、资金承载标注覆盖率 | 12-06 定「跑 2–4 周后看」，样本已够（gate_shadow 8030 行、focus_ledger 两个月）；涉及 gate_shadow / focus_ledger，属跨专项改动，先经用户确认 |
| 低成本 | 补 git tag rule-YYYYMMDD | 仓库一个 tag 都没有；rule_version 字段已做，打 tag 未做 |
| 待排期 | CI 失败通知（当时 P0 第 2 件） | PROGRESS 447 明写「未动」，各 workflow 无失败通知；属跨专项，先经用户确认 |
| 待排期 | 统一回填脚本 backfill.py（D+1/D+3/D+10 宽表）+ verify_watchlist.py 接 workflow | backfill.py 未建；verify_watchlist.py 只在 12-16 手动复跑过；属跨专项，先经用户确认 |
| 未排期 | 每日请求预算计数器（请求预算计数器每趟 40 次请求、超预算即停（12-22 口径修正））；故障分级（数据源挂→降级照常出报；逻辑挂→停推）成文/实现；文档收敛（「原则与口径」+ 自动生成「当前状态」） | 均未见落地；12-17 早报 0 条入报抛错算故障分级半个；OPEN_ITEMS.md 未结总表算文档收敛部分缓解 |
| 未排期挂项 | 成员表覆盖≥95%（卡点在扩 ths_theme_map.json 映射）；题材权重与 lianban heat 合并口径；complete=False 的 141 个题材；新题材混入分类标签（定增股、控制权变更）并入豁免；focus_themes 蓄势档为空；结构事实表新鲜度列随抓取更新 | 均需单独决定或排期 |

### 4.3 待拍板 / 待定复核

> 注：12-19 晚用户确认本节各项全部由协同团队承接并按第七节落点推进，不再等外部拍板。

| # | 事项 | 待定选项 |
|---|---|---|
| 1 | concept 索引扩容（1411→5383） | **已定：扩容**（12-19 用户裁定）；容量无风险（见第七节 12-20）；12-19 21:24 抓取完成：索引 1411→5382（目标 5387，5 只失败），crosswalk 已重建（pair_count 2,144→19,146） |
| 2 | 「资金承载」标注是否上版式 | 现只落日志与回填字段（enricher 第 1131 行），上版式待确认 |
| 3 | 故障分级与每日请求预算是否成文实现 | 见 4.2；需拍板是否本专项承接、何时做 |
| 4 | 市值字段是否补 | **12-20 用户拍板：只补「推荐票市值中位数」；「绩优滞涨占比」作废**（理由：A 股基本不炒作过往业绩，只炒作题材、情绪和业务预期，该指标无意义）。腾讯行情批量接口（qt.gtimg.cn，字段 44 流通市值/45 总市值，单位亿元）对 focus_ledger 106 只推荐票覆盖 106/106；仅返回实时值，历史日期不可回填。**已落地（12-20）**：`focus_ledger.record()` 为 model 三档与 lianban 三档补 `code` 与 `float_mv`（腾讯行情字段 44，亿元）；新增 `scripts/compute_market_cap_median.py` 按日算中位数与覆盖率；生效时点 12-21 晚报落盘起 |
| 5 | _code_supplement.tsv 7 条独立复核 | **12-19 已完成**：用 `data/stock_codes.json`（5581 只）逐条核对，7/7 一致，无需修改；_pcb_full.tsv 仅留档不进判定层 |
| 6 | 成员表覆盖≥95% 扩映射 | 需单独拍板是否扩 ths_theme_map.json |
| 7 | 12-03～12-05 遗留三态判据定线 | 三态判据（new 20%–50%、none 40%–70%、adverse 5%–20%）为经验区间，需跑 3–5 天后按均值定线 |

## 五、与主团队的协作约定

- 本专项由协同团队负责；主团队只按本文件了解进展，不主动改动本专项内容。
- 双文档分工：本文件（THEME_OPS_COLLAB.md）用于跨团队协同和对齐；THEME_OPS_MODEL.md 用于 Horizon 项目统一文档记录，两边同步更新。
- 涉及 gate_shadow、theme_picker、候选链路、共振块、已发早晚报的改动，先经用户确认，不擅自改。
- 工作流文件默认不擅自改；已排期任务明确要求改时，先出最小 diff 经用户确认，只改目标文件的目标步骤，不改其他工作流、触发条件、权限或分支保护。
- 12-20 周日 22:00 theme-pool.yml 运行如出问题，主团队按用户意见不直接动手，对照本文件记录、反馈给用户与协同团队。
- docs/TODO_2026-12-19.md 里第三批 ⑦、⑨ 之前记在主团队待办，后续以本文件为准（主团队 12-19 已确认：两条不再在待办里另记一套，专项新进展以双文档为准）。
- 主团队补充留痕：两份文档归专项团队维护；主团队补充时在改动处标明「【主团队补记 2026-12-19】」及原因，不越权改专项内容；涉及跨专项改动先经用户确认。
- 本专项约束：⑦ 只动数据管道不改候选逻辑；theme_keywords 生成必须写 data_as_of 并打日志记录新增/删除组数与词数；theme_aliases 只收有据可查的别名、不做自动同义合并；lianban 每 IP 每天约 40 个题材页配额，不许测试性全量抓取；一次只改一处、动判断层的项各自单独一轮；阈值不动；只追加不重写历史；不 rebase；不擅自改仓库可见性、分支保护；无法本地核实的（Actions 日志/推送）如实说明。

## 六、入口与依据

- 原团队交接文档：《题材管理优化工作协同-原团队》（2026-12-19 附件）
- 主文档：docs/THEME_OPS_MODEL.md（第 13 节排期、13.1/13.2 开工前置与定案）——口径、待办编号与验收以主文档为准，本文件为协同摘要，两边不一致时先改本文件对齐主文档
- 待办与验收：docs/TODO_2026-12-19.md、docs/OPEN_ITEMS.md、docs/TODO_2026-12-18.md
- 教训：docs/LESSONS.md；进展：docs/PROGRESS.md
- 专项：docs/DECISION_2026-12-11_ths_hot_list.md、docs/EVAL_2026-12-11_ths_concept_members.md、docs/DESIGN_2026-12-11_resonance_dependency.md、docs/MAINLINE_MAP_GAP.md
- 人工补丁：data/theme_pool/_patches.md

## 七、下一步计划（12-19 晚定，12-03～12-05 遗留 12 项全部由协同团队承接）

原则：一次只改一件事，动判断层的项（13、14、共振）各自单独一轮；已排期事项不挤占；周末无早晚报。

| 时点 | 事项 | 对应遗留编号 | 验收口径 |
|---|---|---|---|
| 12-19 晚 | git tag `rule-20261219` 打在当前 main；文档收敛第一步（两份文档口径/状态索引） | #9、#13 | tag 已推送、`git ls-remote --tags` 可见；文档口径无冲突 |
| 12-20（日） | 回看三项指标首次计算并落盘：carrier 占推荐票比例、涨停漏判率、资金承载标注覆盖率；`_code_supplement.tsv` 7 条独立复核；concept 索引扩容：**扩容 1411→5383**（12-19 用户裁定值得扩容；预估 570KB→约 2.2MB，仓库容量无风险）；先本地断点续抓（约 3972 页、间隔约 2.2 秒 ≈ 2.4 小时），抓完分片写回并重建 crosswalk | #5、#16、#15 | 三项指标有分子/分母/样本期与落盘文件；7 条代码反查名称逐条比对；结论写入本节与主文档 |
| 12-20（日）22:00 | 验收 theme_keywords 首次周日跑；同日美股映射首次写回（先复核 decisions.json 再 --apply，与周日跑分开留痕） | 既定排期 | 见 4.1 |
| 12-21（一） | 市值字段补数评估与落地（已完成，见二（九））；⑧ 四模块处置第一批（已完成，四模块均保留，见 MODEL 12-20 补记）；**题材侧收尾**：海南 / 电力主线强度映射；物理AI、端侧AI 进 `ths_theme_map.json`（共振/隔日回验口径；先查候选同花顺板块、过三关与涨停数反查） | #6、题材侧 | 能算「推荐票市值中位数」或写明缺口（「绩优滞涨占比」已作废）；⑧ 逐模块结论；三处映射有校验记录且三条基准回归通过 |
| 12-22（二） | ⑧ 收尾；每日请求预算计数器（请求预算计数器每趟 40 次请求、超预算即停（12-22 口径修正））；故障分级成文（已完成，见 `docs/FAILURE_GRADING.md`；推送前逻辑故障拦截与 HORIZON_FAIL_ON_LOGIC 开关已接（12-20）） | #11、#12 | 预算计数有日志与拦截点；故障分级写入文档并有对应告警/停推开关 |
| 12-23（三） | 第 13 项 同花顺概念进模型候选（动判断层，单独一轮，落地后观察一周） | 既定排期 | 候选可见同花顺口径名；三条基准样本回归 |
| 12-24（四） | 第 14 项 theme_aliases 补写方（只收有据可查的别名） | 既定排期 | 写方落盘；读方一致 |
| 12-25（五） | 共振 v3 转正判定 + 共振参数综合回顾（共振专项主责，仅知会） | 既定排期 | — |
| 12-26（六） | CI 失败通知；backfill.py（D+1/D+3/D+10 宽表）+ verify_watchlist.py 接 workflow；「资金承载」标注上版式（依据 #5 覆盖率结果；12-19 用户定：覆盖率 0% 不按退回闸门处理，本项上版式后复算覆盖率并回写 PROGRESS §18）；三态判据定线（按 3–5 天均值） | #7、#8、#10、#14 | workflow 失败有通知；回填与校验入 workflow；版式变更自下一期生效；定线有数据依据 |
| 12-27（日） | 月度全量桥接 + 落盘月检；文档收敛收口（原则与口径 + 当前状态自动生成） | #13、既定排期 | built_at 晚于题材池；月检记录写入进度 |
| 12-28 起（不挤占已排期） | 新增 **#17 同花顺官方 Financial-API 接入（用户 12-19 定）**：分三层——① 东财涨停池 `zt_pool` → 同花顺涨停池主源切换（最小改动 + 对照日志，东财留兜底）；② 东财行情/财务影子比对 5～10 个交易日一致后切换；③ 东财人气榜/行业分类只作兜底不混用；F10 概念页与 lianban 题材/复盘页保留共存；接入 Actions 前把 Key 加入仓库 Secrets | #17（新） | ① 连续 ≥5 个交易日对照日志，逐条列出东财与同花顺差异及口径原因，东财 100% 覆盖、切换后回归通过；② 行情/财务比对一致；③ 不混用不同榜单/分类口径；Key 不入库、不写日志 |
| 12-23 起（#17 提前后调整） | 第一层已完成（12-22 主源切同花顺、东财兜底，日对照落 `data/zt_pool_compare`）；后续改为：12-23～12-29 连续 5 个交易日对照并验收；12-23 起同步启动第二层行情/财务影子比对，满 5 日（12-29）初评、满 10 日（2027-01-06 前后，遇休市顺延）复核后决定切换；第三层人气榜/行业分类兜底排在第二层结论后 | #17 | 第一层 5 日对照日志完整、12-23 晚报 P1-6 口径核验；第二层 5～10 日比对一致才切；第三层不混用口径；Key 不入库不写日志 |

### 新增待办 #17 口径（12-19 用户定，来源：同花顺官方 Financial-API 小样本实测）

- 定位：东财是最可替代的通用信源；F10 概念页（个股所属概念 + 概念解析理由）与 lianban 题材页/复盘页属专有信息，保留共存，不纳入替换。
- 第一层（先做）：东财涨停池 `zt_pool` → 同花顺涨停池主源，最小改动 + 对照日志；12-18 实测同花顺 57 只 / 东财 50 只（东财 50 只全被覆盖，多 7 只待逐条定口径）。
- 第二层：东财行情快照/历史 K 线（60 日位置、gain60、指数）与财务指标，先影子比对 5～10 个交易日，一致再切。
- 第三层：东财人气榜、东财行业分类只作兜底，不混用榜单/分类口径（`renqi.py` 现有合并规则不动）。
- 工程约定：Key 只放本机用户环境变量 / 仓库 Secrets，不入库、不进日志；接入 GitHub Actions 前先加 Secret 并出最小 workflow diff 经确认；#15 的 F10 抓取先跑完，再启动本项。
- **12-20 用户定硬要求**：落盘-回验-优化闭环必须由代码+模型自动完成，不靠人工；今后不做不能自行闭环的功能/数据。推荐票市值中位数目前只完成落盘+日算，自动回验与模型自动调整尚未接线，不算闭环完成。
- **12-20 用户补充（修正前条表述）**：复杂口径设计与核心策略模块仍按「积累数据→助手定期复盘分析→判断下一步优化方向」推进（新闻筛选、共振模块不变）；其余能用代码+模型自动解决的事项尽量实现自动闭环。不把核心策略调参强行自动化。

- **12-21 用户拍板物理AI 口径**：采用「多模态AI + 无人驾驶」并集（覆盖 52.8%、倍数 5.97x，超 main 上限 2.45x），按 reference 档写入 `data/ths_theme_map.json` 的 `composite` 与 `width_note.cover`；`theme_next_day` 已支持并集成员回验。端侧AI 待 lianban 抓到成员后再评估，不提前写。

- **12-21 智能座舱补全**：用 `stock_concepts` 反查得到「智能座舱」174 只并写入成员表；端侧AI 四概念并集 445 只，12-17 涨停池命中 9/48。端侧AI 题材池成员仍缺，暂不写合成映射。

- **12-21 每日请求预算计数器落地（12-22 排期）**：新增 `request_budget`，按来源按日计数写 `data/request_budget.json`；`build_theme_pool.fetch()` 对 lianban 每次请求前 `consume("lianban", 40)`，超 40 页抛 `BudgetExceeded` 即停。新增 3 条测试通过。（12-22 修正：口径为「每趟抓取（单 runner/单 IP）最多 40 次请求」；计数器改为按路径加载修缺 pydantic 导致的退出；计数文件随工作流提交。）

- **12-21 概念成员表补全**：按官方 390 个同花顺概念，用 `stock_concepts` 反查补入 143 个，成员表 471 块，覆盖 387/390；剩沪股通、融资融券、深股通 3 个无个股概念页记录。

## 2026-12-22 补记：#17 第一层提前落地（涨停池切同花顺 Financial-API）

- 触发：12-22 晚报审计 P1-6「数字经济涨停家数 0 家 vs 1 家」口径冲突；用户裁定先统一涨停池口径，#17 第一层由 12-28 提前到 12-22 执行。
- 改动（提交 `f2293af`）：新增 `src/processing/ths_finance.py`，`scripts/post_market.py` 的涨停池改为同花顺 `GET /api/a-share/special-data/limit-up-pool` 主源，东财 `zt_pool` 留兜底；同花顺失败或空集才回退东财。两源每日都取一次，差异写 `data/zt_pool_compare/<date>.json`，供连续 ≥5 个交易日对照。
- Financial-API 配置：接口地址 `https://fuyao.aicubes.cn`，请求头 `X-api-key`；Key 环境变量名 `HITHINK_FINANCE_API_KEY`。本机用户环境变量已配置；GitHub 仓库 Secrets 已由用户添加同名 `HITHINK_FINANCE_API_KEY`（位置：Repository secrets，名称核对正确）；`.github/workflows/post-market.yml` 的 Build 步骤已接线并传入该 Secret，同时把 `data/zt_pool_compare` 纳入每日提交。Key 不入库、不进日志。
- 12-22 实测（口径：当日收盘涨停池，同花顺 Financial-API vs 东财 `zt_pool`）：同花顺 **36 只**、东财 **32 只**、交集 **31 只**；同花顺多 5 只（000010 *ST美丽、002501 *ST利源、002547 *ST春兴、300068 ST南都、600530 ST交昂），东财多 1 只（603360 百傲化学）。当日 `data/zt_pool/2026-12-22.json` 已按同花顺重写，已发 12-22 晚报不回改，12-23 起生效。
- 待验收/遗留：① 连续 ≥5 个交易日对照日志；② 12-23 晚报核验 P1-6 同题材涨停家数是否已统一；③ 盘面卡六个数字仍走东财 KPI，本次只切 `zt_pool`，若出现「池 36 / 卡面 32」需再定是否同步切 KPI；④ 第二层行情/财务影子比对与第三层人气榜/行业分类兜底仍按 #17 原排期推进。

### 第17项后续排期调整（2026-12-22）

> 上节「第二层行情/财务影子比对与第三层人气榜/行业分类兜底仍按 #17 原排期推进」作废，以本节排期为准。

原 12-28 起排期保留为 12-19 计划记录；因第一层 12-22 提前落地，后续排期调整为：

- **第一层（已完成切换）**：12-22 主源切同花顺 Financial-API、东财兜底，当日对照落盘；12-23～12-29 连续 5 个交易日对照日志，12-29 收盘后首轮验收；12-23 晚报同步核验 P1-6 同题材涨停家数是否统一。
- **第二层（提前启动影子比对，不切）**：12-23 起并行跑行情/财务影子比对；满 5 个交易日（12-29）初评，满 10 个交易日（2027-01-06 前后，遇休市顺延）复核；一致才切，不一致延长观察。
- **第三层**：排在第二层结论后，东财人气榜/行业分类只作兜底不混用；F10 与 lianban 题材/复盘页继续保留共存。
- **原 12-28 起 #17 行**不再作为执行排期，由 12-22 调整行替代。


## 2026-12-22 补记：theme-pool 请求预算计数器修复与口径修正

- 现象：Theme Pool 12-22 三趟定时任务（#61/#62/#63）全部在 Build theme pool 一步 exit 1；日志原文 `pool: listing unavailable (No module named 'pydantic'); keeping 759 themes`。
- 根因：`build_theme_pool.fetch()` 通过 `from src.processing.request_budget import consume` 导入计数器，会先执行 `src/processing/__init__.py` 拉入 pydantic；theme-pool 工作流不装项目依赖，三趟都在列表页第一步就退出。不是计数逻辑问题（本地直接调 `consume` 1→40 正常、第 41 次抛 BudgetExceeded）。
- 修复（提交 8735c833）：计数器改为按文件路径加载 `src/processing/request_budget.py`（只用标准库，不 import src 包）；`main()` 开 INFO 日志，让「请求预算：lianban 当日 n/40」进 Actions 日志。
- 口径修正与收尾（提交 6bb15fd4）：
  1. 口径：约束的是「一趟抓取（一个进程 / 一个出口 IP）最多 40 次 lianban 请求」，不是「每 IP 每日 40 页」——三趟定时任务各用新 runner、新出口 IP，计数器每趟从 0 开始。旧口径作废。
  2. 超限：预算用满时抓取按「正常收工」停（已抓部分保存，WARNING 提示），不再把剩余题材当单页失败空跑。
  3. 留痕：theme-pool 工作流 Commit pool 步骤把 `data/request_budget.json` 一并提交（只有计数变动时提交信息为「请求预算计数更新（每趟上限 40 次）」），仓库里可直接核对每趟次数。
- 测试：`tests/test_request_budget.py` 新增 2 项（缺 pydantic 环境仍能加载计数、预算用满正常收工）；该文件 + `test_workflow_contract.py` + `test_theme_pool_names.py` 共 22 项通过；版本表一致（36 行）。
- 生效：下一次 theme-pool 定时运行起。验收：日志出现「请求预算：lianban 当日 n/40」且 Build theme pool 不再 exit 1；仓库出现更新后的 `data/request_budget.json`（count 与日志一致）。

## 2026-12-23 补记：统一同花顺 90 类行业口径（取消旧 31 类）

- 决定（12-23 主团队定稿）：`sector`、行业指数、第三级校验统一只认同花顺 90 类行业；取消旧 31 类，不设 `sector_display` 或第二字段。
- 现状核查：`scripts/post_market.py` 的 `_hy` 为 `hyzjl` 90 个行业；`sector`、`_zt_sector_counts()` 均按 90 类；`_STRENGTH_ALIASES_HY` 8 个别名值全部命中 90 类目录；未发现 31 类映射表；仅 `docs/API_FALLBACKS.md` 一句“旧 31 类只作展示”已改。
- 取数：`sector` 由 fuyao `ths-index-list-by-stock?type=industry` 按代码反查补全（提交 dffb195b）；取不到留空，不补 0；12-22 实测 36/36 全名。
- 数据核对：12-22 `data/zt_pool` 36 行，旧文件 31 行有值/5 行空（非 0/36）；31 个旧值为东财截断名（如 房地产开、旅游及景）；历史文件不回改，12-23 起输出全名。
- 验收：切换日行业分类题材命中 90 类行业指数条数 ÷ 行业分类题材总数；漏配补 `_STRENGTH_ALIASES_HY`；页面注明 12-23 起行业名变细，与历史 31 类不可直接跨日比。
- 已阅主团队 theme-pool 修复（提交 8735c833/6bb15fd4）：请求预算计数器改为按文件路径加载，避免 pydantic 依赖；口径为“一趟抓取（单进程/单 IP）最多 40 次 lianban 请求”，超限正常收工，`data/request_budget.json` 随 workflow 提交。协同侧按此口径执行。

## 2026-12-23 补记：涨停池四字段补齐与行业成员兜底（sector / amount / turnover / float_mv）

- 口径（12-23 定稿）：涨停池 `sector`、`amount`、`turnover`、`float_mv` 四字段全部自动补齐。`sector` 先走 fuyao 90 类行业反查；取不到时用已落盘 `data/ths_concept_members.json` 的 90 类行业成员反查；仍取不到留空，不猜、不补 0。`amount` 取 fuyao 行情快照 `turnover`（元）；`float_mv` 取 fuyao 竞价快照 `float_market_cap`（元）；`turnover` 按「成交额 ÷ 流通市值 × 100」保留两位。东财仅在以上同花顺字段缺失时兜底。
- 行业成员数据：`data/ths_concept_members.json` 共 488 块，其中 90 个行业块已全部于 2026-12-23 重抓（88 个 fuyao `ths-stock-list`，2 个汽车服务及其他、中药用同花顺 iFinD 选股兜底）；90 块无重复个股；按 `data/stock_concepts` 的 5382 只口径覆盖 5382/5382；12-22 涨停样本 36/36。
- 代码落点：`dffb195b` sector 改 fuyao 反查；`180da989` 补 turnover/float_mv；`0f7fe579` 加行业成员兜底与 `payload.ths_industry_fallback`；`2cb3a4a8` 补缺；`730359d9` 重抓 90 个行业块。
- 观测：行业兜底落 `payload.ths_industry_fallback={requested, filled, still_missing}`；接口失败看 `payload.errors` 的 `ths snapshot` / `ths float_mv` / `ths industries` / `ths industries fallback`，不允许静默留空。
- 验收状态：代码与落盘数据已闭环；截至 12-23 11:17 晚报尚未运行，最终实跑验收待 12-23 20:00 晚报，检查 `data/zt_pool/2026-12-23.json` 四字段覆盖率（分母=当日涨停池只数）与上述错误字段。实跑通过前不写“彻底没问题”。

- 2026-12-23 第 13 项已落地：`src/ai/theme_picker.py` 加入同花顺概念第二套候选；仅当新闻原文出现同花顺概念名且能映射回 lianban 题材时加入，字面匹配层未动；`tests/test_theme_picker_ths.py` 2 项通过；自下一期早报生效，观察一周。

## 2026-12-24 补记：theme-pool 请求预算按「趟」计 + 列表页撞预算按正常收工（主团队）

- 现象：第 67 号（12-24 03:51 起）成功，抓 32 个题材，预算 40/40（列表页 1 + 题材页 32 + 429 重试 7），03:57 提交 `a9dfac1` 记满 12-24 预算；第 68 号（04:15）、第 69 号（04:54）开局读同一自然日 40/40，在列表页被拦（`请求预算用尽：lianban 当日 40/40`），exit 1，池子保持 759 个题材不变。三趟集中在凌晨 03:51–04:55，对应 12-23 晚 22:00 / 22:55 / 23:50 三个定时趟被延迟后跨零点排队（据时间推断，Actions 运行记录未直接核实）。
- 根因：12-22 口径定的是「一趟抓取（单进程 / 单 IP）最多 40 次」，但计数器按北京自然日累计、且 `data/request_budget.json` 随 workflow 提交回仓库，同一自然日第二趟直接读到 40/40；另外 `main()` 抓列表页遇预算用尽未特判，走通用异常分支 return 1。
- 修复（提交 `0134c139`）：
  1. `src/processing/request_budget.py`：计数按「趟」区分（Actions 用 `GITHUB_RUN_ID`，本地用进程号），同一趟内累计到 40 次抛 `BudgetExceeded`，换趟或自然日变化从 0 起；文件记 `date` / `run_id`，只反映最近一趟的计数。
  2. `scripts/build_theme_pool.py`：列表页遇 `BudgetExceeded` 打 WARNING「列表页未取，保留现有 N 个题材，本轮收工」，保留旧池、退出码 0；其他异常仍 exit 1。
- 测试：新增 `tests/test_request_budget_run.py` 4 项；连同 `test_request_budget.py`、`test_theme_pool_names.py` 等共 55 项通过；版本表一致（36 行）。
- 生效：下一次 theme-pool 定时趟起；旧日志不回改。验收：下一趟日志预算计数从 1/40 起、同一北京日第二趟同样从 1/40 起；若列表页撞预算，出现上述 WARNING 且步骤不标红、池子不变。

## 2026-12-24 补记：第 14 项 theme_aliases 补写方落地（主团队，逾期自 12-24 当日晚完成）

- 改动：新增 `scripts/build_theme_aliases.py`（写方）与 `tests/test_theme_aliases_writer.py`（3 项）；`--apply` 写回 `data/theme_aliases.json`。
- 口径：只收有据可查的别名——成员表反推（`theme_alias.build_from_members`，Jaccard≥0.85、包含度≥0.95、交集≥5 只，自举 36 组）+ 人工显式条目（`theme_alias.MANUAL`，3 组，带依据）；不做额外推断；原有手工英文别名 overlay 129 组原样保留；生成组带 `source=auto/manual`，重跑先清后写保证幂等；成员表为空时不写回。
- 读方不变：`ashare_themes._load_alias_overlay`、`theme_picker._merge_aliases` 仍只读 `groups` 的 w/themes/terms。
- 落盘：groups 共 168 组（手工英文 overlay 129 + 自动 36 + 显式 3），成员表题材 896。
- 验收：下次改动 `theme_aliases.json` 后重跑脚本不重复叠加；早报召回/晚报共振别名匹配用新表后观察一周。

## 2026-12-26 补记：专项工作排期重排与 12-26 待办（协同团队）

- 新增 `docs/THEME_OPS_PLAN_2026-12-26.md`：专项目标与范围、当前进度、12-26 六项开发待办（CI 失败通知、`backfill.py`+`verify_watchlist.py` 接 workflow、资金承载上版式、三态判据定线、`theme_pool` 成员 60 日线缓存、边缘带观察落盘）、跨日验收、12-27 排期与长期跟踪。
- 三项重验结论（协同团队复验 `docs/REVIEW_2026-12-26.md`）：共振 v3 不转正（判据③ 27/468=5.8%），四项参数不改（基线 5 日延续 0/11），蓄势/主线低位补涨不调口径（样本 6/7 只，最大回撤口径缺盘中高低点）；均不切代码、不调参。
- 新增交接文案 `docs/HANDOFF_THEME_OPS_2026-12-26.md`，供新会话接手。

## 2026-12-27 补记：资金承载覆盖率自动化与 12-28 验收截止（协同团队）

- 按审计建议，`scripts/compute_gate_metrics.py` 新增 `--date`，覆盖率改为统计当日早报实际渲染的题材×个股行：分母为当日 `morning_history` 的 (theme, code) 对中 `gate_shadow` 判为 carrier 的行数，分子为当日早报文本中「主营无对应，属资金承载」出现次数；`scan_files` 保留 hits=0 的文件，便于确认扫描链路读到了新文件。
- 早报 workflow 在 `Run Horizon` 后新增固定步骤 `Compute gate metrics`，只写 `data/gate_metrics/<date>.json`，失败只告警不挡出报；`data/gate_metrics` 已加入 `Commit daily archives` 提交路径。
- 12-27 自检 `--date 2026-12-25`：`carrier_rows_total=43`、`labeled_rows=0`、`scan_files=2`，分母可算、扫描链路通；12-25 早于版式上线，0 标注符合预期。
- **12-28 截止**：早报渲染完成后核对 `data/gate_metrics/2026-12-28.json`，验收标准 `labeled_rows > 0` 且覆盖率按 carrier 行计算；若不到 100%，先查画像缺失（`member_profile` 读不出画像返回空串，enricher 日志「画像缺 N 只」），属数据覆盖问题，不算版式缺陷。核对后把新覆盖率回写 `docs/PROGRESS.md` §18 与本文件，即闭环。

## 2026-12-27 复核：12-26 六项完成情况、遗留与 12-28 待验收（协同团队）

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


## 12-28 验收补记（12-28 夜）

- 三态 `data/theme_verify/2026-12-28.json` 首份入库（`a118b7ab`）：3 行，new 0 / none 3 / adverse 0；5 日观察第 1 日，`enabled=false` 不变。
- 60 日线缓存 12-28 21:30 构建：covered 5388/5388、missing 0、short 18、`ths_financial=5385`、`tencent_qfq=3`（920021/920022/920026），较 12-27 的 1039 只旧腾讯来源降至 3 只；`cc6f4f0d`/`88e8ca12`。`is_laggard_broken` 仍未开工。
- 资金承载覆盖率：CI 原始 1/29=3.45%，`labeled_rows>0` 通过但远未达 95%；日志 25 个题材「画像缺 0 只」，仅半导体设备 1/5 标「资金承载」。分母 gate_shadow carrier 与版式 `carry_mark`（最大具名业务占比<30%）口径不一致；`6e781fb7` 已并列落盘两套口径，统一口径列 12-29 裁决；本地重跑误覆盖的 0/29 已恢复为 CI 的 1/29。


## 2026-12-28 资金承载覆盖率结论（追加）

- `data/gate_metrics/2026-12-28.json` 重算：`carrier_rows_total=29`（gate_shadow 四档 carrier，当日早报实际渲染的 84 对 (theme,code) 中）、`labeled_rows=0`、`coverage_pct=0.0`；并列新增 `carrier_rows_label_rule=0`（按版式标注实际用的 carry_mark：画像最大具名业务占比<30%）。
- 结论：29 行 gate_shadow carrier 的 carry_mark 全部是「主营」，不是画像缺失（enricher 日志「画像缺 0 只」），属两套口径不一致；口径统一待裁决，裁决前两套并列落盘。

## 2026-12-28 补记：资金承载标注口径统一落地（主团队，提交 `9bf7fba8`）
- 用户裁决：标注口径统一到 gate_shadow 四档（carrier 档才标「（主营无对应，属资金承载）」），分母维持现状不动，`carry_mark` 只保留参考字段、不再驱动标签。
- 落地：`src/ai/gate_shadow.py` 新增 `top_of/tiers_of/annotate`；`orchestrator._record_gate_shadow` 记档时写 `theme['carry_tier']`；`summarizer._carry_suffix` 改读 carry_tier 并按六位代码匹配；`compute_gate_metrics.py` 注释与 note 同步；新增 `tests/test_carry_gate_label.py`、更新 `tests/test_member_carry.py`。
- 12-28 回放：84 个 (theme, code) 对中 carrier 29 行（与 `data/gate_metrics/2026-12-28.json` 分母 29 一致），103 个渲染行带后缀 34 行（对应 29 个去重 carrier 对），错标 0；自 12-29 早报起生效。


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


## 【主团队补记 2026-12-31】板块主力净额晚报落盘与早报改读前日落盘（提交 `1be39c03`、`f4139b1e`，与主文档同步）

- 主团队日常早晚报改动，知会专项：新增 `data/board_flow/<YYYY-MM-DD>.json`（同花顺概念/行业板块主力净额，`source=ths`，`y_net/pct/ths_code/d5_net`），晚报落盘、早报读前交易日落盘自算前日/前5日主力净额（口径与严格 5 日交易日窗口同个股 `stock_flow`，缺日留空不补 0）；12-31 晚报用旧代码未落盘，已本机补抓 12-31 收盘口径（概念 390 / 行业 90，`d5_net` 全 null），2027-01-04 早报首次读取。教训见 `docs/LESSONS.md` 第七十四、七十五条。不改专项内容，仅追加主团队补记。

## 【主团队补记 2026-12-31】转义归一化统一到 theme_key 一份实现（与主文档同步）

- 主团队日常改动，知会专项：`src/processing/theme_key.py` 新增 `unescape_markdown_label` / `normalize_theme_label`（`summarizer._escape_markdown` 的逆操作），`normalize_theme_name` 先反转义；`scripts/compute_gate_metrics.py` 删除本地 `normalize_theme_label` 改为复用，分母 `rendered_pairs` 与分子正文标题同走该函数；其余按题材名匹配入口（`summarizer`、`next_day`、`theme_verify`、`theme_picker`、`verify_opening_close`、`ths_stock_metrics`、`post_market`、`mainline_resolve`、`focus_history`、`focus_ledger`、`ashare_themes`、`theme_streak`、`ths_members`、`audit_mainline_map`、`stock_concepts`）统一接入。
- 12-31 指标文件 40 对与事后页面渲染复算 39 对差异根因：当晚 18:41 `bf84ba9b` 刷新行业缓存，920961 东财行业由通信设备改为通用设备，「卫星互联网」该对由 carrier 变 drop；旧缓存复算 40/40、现行缓存复算 39/39，均自洽。12-31 指标文件不回改，01-04 起以指标文件自身分母为准。
- 新增 `tests/test_theme_key_escape_1231.py` 6 条；不改专项内容，仅追加记录。


## 【主团队补记 2027-01-01】共振边缘带模型输出截断修复（与主文档同步）

- 主团队日常改动，知会专项：12-31 共振边缘带第 5 日 43 条一次请求被 `max_tokens=1200` 截断，整批按维持落盘；`scripts/resonance_shadow.py` 改为每批 12 条 + `max_tokens=2000`，截断/JSON 解析失败对半拆批重试至单条，网络异常不拆批继续下一批；部分批次失败 `called=true` 且 `model_error` 留痕，仅返回条目 `model_called=true`；无边缘带条目 `called=false`、`error="无边缘带条目"`。不改阈值、不改档位、不改观察口径；新增 `tests/test_resonance_shadow_1231.py` 5 条；12-31 落盘文件不回改，01-04 晚报起生效。教训见 `docs/LESSONS.md` 第七十七条。
- 其余 4 项核对无可修：A5 主力净额本机实测 thsdk 已恢复（概念 390/行业 90、2.69s、状态 ok），12-31 状态 `fail_dates` 两日不回改，01-04 若再失败即第 3 日熔断；C3 主源在未触发；`d5_net` 留空符合窗口预期（恢复日 01-07）；CI 失败通知待真实失败样本。


## 【主团队补记 2027-01-01】个股主力净额上早报 + 板块主力净额等待预算对齐（与主文档同步）

- 主团队日常改动，知会专项：早报新闻关联个股指标行新增「前日主力净额 / 前5日主力净额」，读前一交易日 `data/stock_flow/<前日>.json`（`source=ths` 才采用），取不到标「—」不补 0；单独走 `flow_bits` 只用于渲染，仍不进一句话总结的模型输入；自 01-04 早报起生效。
- 板块主力净额（12-30、12-31 CI 超时）：本机按 CI 同路径实测认证 0.33s、概念 390 行 0.37s、行业 90 行 0.32s，判定为 CI 耗时远高于本机；单次预算 12s→60s、总等待 15s→130s，并把认证/概念/行业耗时与行数写进 `data/ths_main_force_state.json` 的 `last_detail` 与晚报日志，01-04 晚报核对；不改阈值与熔断口径。教训见 `docs/LESSONS.md` 第七十八条。


## 【主团队补记 2027-01-01】放开个股主力净额进关联个股一句话总结模型输入（与主文档同步）

- 用户拍板：撤销 12-29「个股不放主力净额」的模型输入限制，关联个股一句话总结的输入加入个股「前日主力净额 / 前5日主力净额（同花顺口径）」；提示词同步删去「个股不放主力净额数值」并加入两项指标；数值仍只来自前一交易日 `data/stock_flow/<前日>.json`（`source=ths`），标「—」的不进模型输入。自 01-04 早报起生效。

## 【主团队移交 2027-01-02】四项暂缓/未开工事项移交专项团队（与主文档同步）

- 用户拍板（2027-01-02）：「这两项我交给题材管理协同团队负责」——以下四项自本日起由题材管理协同团队负责，主团队不再跟踪、不擅自改动，原主文档记录保留：
  1. **B1 个股主营构成画像 `member_profile` 换同花顺**：`src/processing/member_profile.py` 现东财 F10 主源 + 同花顺 `theme_key_points` 兜底，无「分产品」；同花顺三条通道（Financial API / thsdk / F10 本地落盘）均无主营构成，`operate.html` 静态页无「分产品」表、异步接口未定位；待浏览器抓包定位接口或新增页面抓取落盘；判据：1 只样本字段确认 → 20 只样本覆盖率 ≥90% 才改主源，未达成前不改代码。
  2. **B2 同花顺主力净额 3/5/10 日自算**：`data/market_history/<date>.json` 的 `strength_all.main_force_net` 自 12-28 起按同花顺口径逐日落盘（12-25 不回填），无 `main_force_net_3d/5d/10d`；`board_flow` 的 `net_3d/5d/10d` 仍是连板网口径（`scripts/lianban_extra.py`、`scripts/post_market.py`）；先定落盘 schema（字段名、严格交易日窗口、缺日留空）与回填口径（只从 12-28 起算、历史不回填），落文档后再改代码。
  3. **`is_laggard_broken` 规则与回放**：全仓无实现；60 日线缓存 `data/theme_pool/members_60d.json` 已覆盖 5388/5388、全 `ths_financial`、short 17、stale 0；规则（后排成员范围、MA/破位阈值）未定口径，先定口径（只落盘观察、不进决策、不改现有阈值）再用缓存 bars + `theme_pool/pool.json` 成员回放，结果标明数据口径与样本数。
  4. **A6 20 个题材名对拍**：`resolve_codes` 单元测试已有，与旧东财 suggest 的逐条对拍产物仍无（旧接口已从代码移除，需离线样本或手工清单）；需 20 个题材名清单与旧东财 suggest 结果逐条列差异，多结果记 ambiguous 日志、歧义不猜。
- 原记录位置：`docs/TODO_2027-01-02.md` 第一节（B1、B2）、第三节第 1、2 项（`is_laggard_broken`、A6）；`docs/TODO_2027-01-04.md` 末尾「仍未开工」条。主团队不改动专项代码与文档，进展由专项记录。


## 【2027-01-02 夜】移交四项完成落地 + 长期跟踪三项回验（与主文档同步，只追加）

- 用户 2027-01-02 指示「这些可以立即动手完成」，四项移交事项当晚完成；下文列口径、数据与验收点。四项只落盘/只观察，不进任何选择逻辑，阈值未动。新增 `tests/test_theme_ops_0102.py` 5 条；定向测试 42 条（含 `test_post_market.py`、`test_gate_metrics_rendered_1229.py`）与 `test_member_carry.py` 3 条均通过。

### 1. `is_laggard_broken` 规则与回放（只落盘观察）

- 实现：新增 `src/processing/laggard_broken.py`、`scripts/replay_laggard_broken.py`；回放产物 `data/laggard_broken/2026-12-31.json`。
- 口径：后排＝题材成员 `rank > 5`（rank 缺失或 ≤5 不算）；有效样本＝后排成员中至少 2 只有 ≥21 根日线且最近两日收盘有效；个股破位＝收盘 < MA20 且最新一日涨跌幅 ≤ -3%；题材判 `True`＝有效后排中破位占比 ≥50%，有效后排 <2 只记「数据不足」（不记 False）。
- 回放（基准日 2026-12-31；成员 `data/theme_pool/pool.json` 759 题材；日线 `data/theme_pool/members_60d.json` built_at 2027-01-02T00:46:25+08:00、short 17、stale 0）：**True 2**（商业地产、金属包装，均 1/2 破位）、**False 698**、**数据不足 59**；有效后排样本 4604 个（题材×个股）、其中破位 57 个。
- 边界：不进决策、不进页面/推送；尚未接入每日流程，是否每日跑另行决定。

### 2. A6 20 个题材名对拍

- 产物 `data/a6_theme_name_crosscheck_2027-01-02.json`。口径：20 个题材名分别查旧东财 suggest（type=14、count=5，6 位代码且 kind∈深A/沪A/京A/科创板/创业板，名称全等取首条）与同花顺 `fetch_ticker_search`（asset_type=a-share、名称全等 + exchange∈SH/SZ/BJ + 6 位代码）；多结果记 AMBIGUOUS，空为未命中。
- 结果：**20/20 一致**；仅「机器人」两侧均命中 **300024**，其余 19 个两侧均未命中（题材名≠个股名，名称全等所致）。清单：机器人、半导体、锂电池、军工、白酒、券商概念、银行、房地产、煤炭、钢铁、有色金属、汽车零部件、飞行汽车(eVTOL)、智算中心（AIDC）、车联网(车路云)、AI手机、3D打印、3D玻璃、5G概念、6G概念。

### 3. B1 主营构成换同花顺（主源已改）

- 新通道：同花顺 F10 经营分析页 `operate.html` 的异步接口 `https://basic.10jqka.com.cn/basicapi/operate/index/v1/product_index_query/`（`analysisTypes=product`，取最新报告期 `time_operate_index_item_list` 下 `product_index_item_list` 的 `product_name` 与 `index_analysis_list[index_id=income].account`；占比 ≥10% 的前 3 项，与东财 `parse_profile` 同口径）。
- 样本确认（300308）：2026-06-30 光通信收发模块 98.99%、其他业务 1.01%；iFinD 连接器 2024-12-31 光通信收发模块 95.91%、汽车光电子 3.19%、光组件 0.90%。
- 覆盖率：20 只样本（`log/member_profiles_audit.json` 前 20 个有值代码）**18/20=90.0%**，达到 ≥90% 门槛（产物 `data/b1_ths_operate_coverage_2027-01-02.json`）；000002、000009 无有效产品构成，按兜底链回落东财 F10。
- 改动：`src/processing/member_profile.py` 的 `_fetch` 顺序改为 同花顺经营分析（`source=ths_operate`）→ 东财 F10（`f10`）→ 同花顺 key points（`ths`）；接口异常/空结果按兜底链走。生效时点：下一期使用 `member_profile` 的日报（01-04 起）。
- 待验：01-04 起日志里 `ths_operate` 占比、耗时与回落条数；若该接口在 CI 超时/不可达会逐只等 8s 再回落（缓存 TTL 30 天、空结果 1 天），大面积回落需把超时下调或降回兜底。

### 4. B2 主力净额 3/5/10 日自算（schema 与回填已落）

- 实现：新增 `src/processing/board_main_force.py`、`scripts/backfill_board_main_force_nd.py`；`scripts/post_market.py` 的 `_save_market_history` 在 `date` 非空且 `strength_all` 非空时调用 `attach_main_force_nd`（函数内判 `date >= 2026-12-28`）。
- schema：`data/market_history/<date>.json` 的 `strength_all[]` 每行新增 `main_force_net_3d / 5d / 10d`（单位同 `main_force_net`）；窗口＝含当日在内的最近 N 个交易日（交易日历 `data/ths_trading_days.json`）；窗口内任一日早于 2026-12-28，或任一日 `main_force_net` 非数值（缺文件/缺行/null）即留空 `null`，不补 0、不用更早日期顶替。
- 回填（只从 12-28 起算，12-25 及之前不回填）：12-28（387 行）、12-29（250 行）、12-30（387 行）、12-31（387 行）各新增 3 个字段；**3d/5d/10d 有值均为 0**——四日 `main_force_net` 本身 0/387、0/250、0/387、0/387 有值（主源 CI 超时/空）。回填脚本幂等（重跑后 `git diff --stat` 不变）。
- 日历依赖：交易日缓存当前只到 2026-12-31；`attach_main_force_nd` 在目标日不在缓存时按 `ths_stock_metrics._flow_trading_window` 同做法调一次 `ths_finance.trading_days` 并合并回缓存（失败按现有缓存走、窗口算不出则留空），已补 1 条测试。
- 生效与首个可能有值日：晚报自 01-04 起自动写字段；若 01-04 起 `main_force_net` 逐日有值，3 日首个有值日 **01-06**、5 日 **01-08**、10 日 **01-15**（01-04、01-05 窗口仍跨 12-28～12-31 空值，故仍为空）。
- 验收：01-04 晚报落盘每行含 3 个新字段；首个非空值出现时核对窗口内逐日 `main_force_net` 相加。

### 5. 长期跟踪三项（本次回验/复核/月检）

- **theme_aliases 观察一周回验（12-24 写方落地 → 12-31，6 个交易日：12-24、25、28、29、30、31）**
  - 结构：168 组 / 550 词；按题材索引（`data/theme_index.json.gz.b64` 四片，804 个题材名）实际生效 **143 组 / 525 词**；**25 组 / 25 词被 `_load_alias_overlay` 静默跳过**（题材名不在索引）——含「人工智能→AI」（w=1.0，最高频词）、「芯片→半导体」，以及 Ⅱ/Ⅲ 同名对 16 组、昨日涨停系 4 组、定增/指数系 3 组。
  - 冲突：0 个词同时指向两组不同题材；12 组一词对 2–3 个题材（如 出口管制/实体清单 → 国产芯片、半导体设备、半导体材料）；13 个生效词与索引内另一题材名完全同名（汽车↔汽车零部件、房地产↔房地产开发、包装印刷↔包装材料、化学制药↔化学制剂、软件开发↔垂直应用软件、消费电子↔消费电子零部件及组装、光刻胶→半导体材料 等），存在跨题材串味。
  - 命中：6 日新闻池 3478 条中 1443 条（41.5%）文本含至少一个生效别名词；80 个题材有命中，最高 半导体 304、芯片概念 258、AI智能体 186。
  - 结论：未见词级冲突；25 组失效与 13 个同名词是漏配/串味风险。建议下一轮只做两处：失效组按现索引名对齐、同名词降权或去重；不动合并逻辑、不加自动合并。
- **主线映射覆盖率周复核（`scripts/check_mainline_map.py`，2027-01-02 实跑）**：在册 219/759=**28.85%**（12-24 为 211/759=27.8%，+8 名、+1.05pp）；当日可达 77/759=10.14%（12-24 为 84/759=11.1%）；实际使用（RESOLVED now）85/759=11.2%（12-24 为 97/759=12.8%）；矩阵行 14（12-24 为 15）；死行 33（dormant 8 / preseeded 25）；missing 0；history lines 16。目标 ≥70% 未变。
- **12-27 月度桥接 + 落盘月检验收**：
  - 桥接：`data/theme_crosswalk.json` built_at **2026-12-27T22:23:10+08:00**（commit 16daa5e0「每月全量重建题材同花顺对照表」；同日 19:21 另有 828e7e76 重建一次），pairs 19166、by_theme 758；当时题材池 built_at 2026-12-27T03:49:42+08:00 → **built_at 晚于题材池，通过**。现池 built_at 2027-01-02T05:50:39+08:00（周更），桥接月更，下次月检核新 built_at。
  - 落盘月检：`data/size_log.jsonl` 第 1 条（date 2026-12-28，commit 8f7a791a；定时 12-27 20:00 北京，实际提交 12-28 01:56 北京）：仓库 **94.0 MB / 990 文件**、`data/` **74.3 MB / 342 文件**；阈值 800 MB / 400 MB / 单文件 40 MB → 占 11.8% / 18.6%，无越线文件；最大单文件 `data/theme_pool/members_60d.json` 14.9 MB。口径：12-18 本机基线 293.7 MB 含 `.venv`，本次为 CI 无 `.venv`，两者不可直接比；`data/` 由 12-18 的 31.2 MB 增至 74.3 MB（+43.1 MB、+114 文件），最快 `data/(根)` 22.91 MB、`data/theme_pool` 18.65 MB、`data/resonance_replay` 7.61 MB。
- 完整记录见 `docs/TODO_2027-01-02.md` 第十一节。

**2027-01-02 夜（续）：别名表对齐与去重交付（只追加）**

- 用户 2027-01-02 指示「把这个做完」（指下轮只做失效组对齐 + 同名词降权/去重）并「把每周日 20:00 复核写入专项长期记忆（不是主文档）」。
- 交付：`data/theme_aliases.json` 168 组/550 词 → **117 组/511 词**，生效 117/117；对齐 17 个旧名、丢组 8（题材不在索引）、去同名/自名词 30、去空组 30；同名词选**去重**不降权；归一化函数下沉 `src/processing/theme_alias.py` 供后续共振自举复用；处置明细写 `generated.normalized`。
- 验收：幂等（两次 --apply groups md5 一致）；新闻 A/B 3478 条命中 1960 → 1960（仅 4 条变化）；新增 7 条测试、相关 17 条全过；`git diff --check` 无告警。
- 未做/待定：`is_laggard_broken` 定为每日落盘只观察，接线下轮；共振自举同义表（39 键中 25 键不在索引、14 个值为另一题材正名）下轮用同一归一化处理；这两项已记 `docs/OPEN_ITEMS.md`。
- 周期登记：`docs/THEME_OPS_MEMORY.md` 新增「每周日 20:00 复核」节（六项清单 + 记录位置 + 首跑 2027-01-03 20:00）。

**2027-01-02 夜（续二）：两项下轮事项已完成（只追加）**

- 用户 2027-01-02 指示「做完」两项（共振同义表同源问题、is_laggard_broken 接入每日流程）。
- 共振同义表：新增 `theme_alias.normalize_mapping`，`post_market.py` 共振块接入；39 键 → 1 键（半导体→芯片）；回验：12-31 共振结论不变（resonated 2、strong_only 8、dropped_by_flow 0），全池 759 题材 full 标题命中 342→296（汽车零部件 45→2）；阀值未动。
- is_laggard_broken：`post_market.py` 在 `theme_next_day` 之后调 `laggard_broken.save_day(date)`；`post-market.yml` 提交路径加 `data/laggard_broken`；未覆盖当日 K 线不写并告警；12-31 产物字节一致；自 01-04 晚报起每日落盘；只观察。
- 验收：新增 4 条测试；全量测试通过；`git diff --check` 无告警。
