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
