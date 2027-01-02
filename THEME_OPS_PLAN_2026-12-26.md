# 题材管理优化专项：工作排期与 2026-12-26 待办（12-26 重排）

> 口径：只追加不重写历史；已发内容不回改；一次只改一处，动判断层项各自单独一轮；周末无早晚报。

## 一、专项目标与范围

- 目标：题材「有哪些、叫什么、属于谁、能不能用、值多少」——lianban 题材池成员完整、主题词表与别名表有写方、主线矩阵行能映射到题材、题材池与同花顺概念可桥接。
- 范围：theme_pool 轮转与请求预算、theme_keywords / theme_aliases、主线映射与覆盖率、同花顺概念桥接、回看指标与闸门影子、落盘月检。
- 不做：不为宽泛题材做合并口径、不自动改名（只靠 alias 承接）、未标注 strength 不参与权重、已批量豁免的 692 个非题材分类标签不逐条补。
- 分工：本专项由题材管理优化协同团队负责；主团队（Horizon 日常早报/晚报/共振/新闻筛选/回验模型）只知会，跨专项改动先经用户确认。

## 二、当前进度（截至 2026-12-25 夜）

- 已完成：请求预算按趟计（`0134c139`，12-25 三趟 03:58/04:26/04:58 各独立 run_id、各自 0→40/40 已验收）、第 14 项 theme_aliases 补写方（`b8bbe0d9`，168 组 = 英文 overlay 129 + 自举 36 + 显式 3）、#15 concept 索引 5382 只、theme_keywords 周日跑、美股映射核对 152/152、市值分档闭环、⑧ 收口、故障分级成文、第 13 项同花顺概念进模型候选。
- 12-26 重验（协同团队对主团队 `REVIEW_2026-12-26.md` 的复验）：共振 v3 不转正（判据③ 27/468=5.8% 远低于 60%，v3 偏宽）；四项参数不改（基线 5 日延续 0/11）；蓄势/主线低位补涨不调口径（样本 6/7 只，最大回撤口径缺盘中高低点）。三项均不切代码、不调参，继续攒窗口。

## 三、2026-12-26（周六，无早晚报）待办

| # | 事项 | 口径/验收 | 状态 |
|---|---|---|---|
| 1 | CI 失败通知 | workflow 失败时推送；不阻断主流程 | 待做 |
| 2 | `backfill.py`（D+1/D+3/D+10 宽表）+ `verify_watchlist.py` 接 workflow | 脚本产出宽表；workflow 内定期跑 | 待做 |
| 3 | 「资金承载」标注上版式 | 上版式后复算覆盖率并回写 PROGRESS §18 | 待做 |
| 4 | 三态判据定线（new 20%–50%、none 40%–70%、adverse 5%–20%） | 按 3–5 天均值定线，先落盘再启用 | 待做 |
| 5 | `theme_pool` 成员 60 日线缓存（iFinD 取数落盘） | 缓存到位后才做 `is_laggard_broken`；覆盖 `theme_pool` 成员 | 待做 |
| 6 | 共振边缘带复核观察模式落盘 `data/resonance_shadow/<date>.json` | 字段 date/concept/C/m/N/threshold_verdict/model_verdict/model_reason；不改阈值不改档位，攒 10 个交易日再定 | 待做 |
| 7 | `tradability` 12-24 读数补记或说明未取数原因 | 观察项，不开发 | 待做 |
| 8 | 12-25 未完成四项：新闻筛选配额驱动复盘（判据①未过→顺延 2027-01-02）、共振 v3 判定、参数回顾、蓄势/补涨回验 | 已由协同团队复验并写结论，无代码改动 | 已完成（复验） |

## 四、跨日验收（挂在 12-26 待办，不要求当日完成）

- 12-28（周一）早报：关联个股昨日主力净额命中；12-28 晚报：蓄势补位 `from_high` 生效；12-28 晚报后核 `data/stock_flow/2026-12-28.json` 仍为 `source=ths`；12-29 早报核昨日净额命中；5 日净额约 2027-01-04 晚攒满。
- `data/market_history/2026-12-25.json` 的 `strength_all.main_force_net` 是否回填，待用户拍板。

## 五、12-27（周日）排期

- 月度全量桥接（theme-crosswalk 10:00）+ 落盘月检（`data/size_log.jsonl`）+ 文档收敛收口（原则与口径 + 当前状态自动生成）。
- 每周日 9:00 题材库索引更新（自动）。

## 六、长期跟踪

- 主线映射覆盖率：目标 ≥70%；12-24 实跑在册 211/759=27.8%，当日可达 84/759=11.1%，实际使用 97/759=12.8%，矩阵 15 行；每周新行建映射、每周复核。
- theme_aliases 新表观察一周（早报召回 + 晚报共振别名匹配），看是否误并。
- 月度维护：每两周刷成员表与桥接、每月清下架残留、每月 27 日落盘月检。

## 七、12-27 复核：12-26 待办完成情况与遗留（原表状态以本节为准）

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


## 2026-12-28 验收结果（12-28 夜补记）

- 三态 `data/theme_verify/2026-12-28.json` 首份入库（`a118b7ab`）：3 行，new 0 / none 3 / adverse 0；5 日观察第 1 日，`enabled=false` 不变。
- 60 日线缓存：covered 5388/5388、missing 0、short 18、`ths_financial=5385`、`tencent_qfq=3`（920021/920022/920026）；旧腾讯来源 1039→3；`is_laggard_broken` 未开工。
- 资金承载覆盖率：CI 原始 1/29=3.45%，`labeled_rows>0` 过线但未达 95%；日志「画像缺 0 只」。`9bf7fba8` 已统一到 gate_shadow 四档 carrier（carrier 档才标），12-28 回放 carrier 29 对、103 渲染行带后缀 34 行、错标 0，自 12-29 早报起生效。
- 晚报：`backfill` 12482 行/707 只，`verify` 15 只（龙虎榜 4）；`resonance_shadow` 8 条 `model_called=true`（10 日第 2 日）；`stock_flow` 5573 只 `source=ths`；`from_high` 面板 15/15。
- 今日未闭环并已结转 12-29：`is_laggard_broken` 规则与回放未开工；CI 失败通知真实触发到达未验证；12-29 还需核 `6e781fb7` 修复（concepts、主力净额/超时、KPI 对账落盘、LHB 席位字段、早报 HITHINK key）、三态与新闻筛选第 2 日、外盘去 push2 后是否正常出数。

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


## 【2027-01-02 夜】四项移交事项落地与长期跟踪回验（与主文档同步，只追加）

- 四项（`is_laggard_broken`、A6 对拍、B1 主营构成换同花顺、B2 3/5/10 日自算）按用户指示「这些可以立即动手完成」于 01-02 夜完成，口径/数据/验收见 `docs/THEME_OPS_COLLAB.md` 末节与 `docs/TODO_2027-01-02.md` 第十一节；只落盘/只观察，阈值未动。
- 长期跟踪：theme_aliases 回验已做（168 组按索引生效 143 组/525 词，25 组失效、13 词同名、0 冲突、新闻命中 1443/3478 条）；主线映射周复核 219/759=28.85%（12-24 为 27.8%）、实际使用 85/759=11.2%；12-27 月度桥接 built_at 晚于当时池通过、落盘月检 size_log 第 1 条（仓库 94.0 MB、`data/` 74.3 MB，无越线）。
- 下一步：失效别名组对齐与同名词降权/去重（单独一轮）；`is_laggard_broken` 是否每日落盘待定；01-04 起验 `ths_operate` 占比与 B2 字段落盘；1 月月检 01-31。
