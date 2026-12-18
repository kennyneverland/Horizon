# 未结待验收与待办总表（截至 2026-12-18 夜）

> 用途：把 12-19 及之后的待验收、待办集中在一页，避免只翻各日 TODO。时点冲突以更晚、带提交号的记录为准；本表只汇总，不替代专项文档。

## 一、时点总表

| 时点 | 类型 | 事项 | 依据/入口 | 验收或备注 |
|---|---|---|---|---|
| 12-19（六） | 验收 | 周末闸：定时任务如触发应整步跳过 | `docs/TODO_2026-12-19.md` | 无 12-19 页面/推送/当日落盘；不补发 |
| 12-19（六） | 开发 | 题材管理第三批 ⑨ 人工补丁登记 | `docs/TODO_2026-12-19.md` 3.1、`docs/THEME_OPS_MODEL.md` 13 节 | 建 `data/theme_pool/_patches.md`；不碰判定层 |
| 12-19（六） | 开发 | 题材管理第三批 ⑦ `theme_keywords` 接定期任务 | `docs/TODO_2026-12-19.md` 3.2 | 写 `data_as_of`、日志记新增/删除组数与词数；仅周日跑 |
| 12-20（日） | 验收 | 第 12 项美股映射首次写回 | `scripts/sync_us_movers_map.py --apply`、`docs/THEME_OPS_MODEL.md` 13 节 | 先复核再写；连续两周无静默空热度从首次写回后起算 |
| 12-20（日） | 验收 | `theme_keywords` 首次周日跑 | `docs/TODO_2026-12-19.md` 3.2 | 日志有新增/删除组数与词数；周一至周六不跑 |
| 12-21（一）早报 | 验收 | 12-18 早报审计已改代码项实测 | `docs/TODO_2026-12-17.md` 第三十节、`docs/AUDIT_2026-12-18_morning_quality.md` | 盘面回执、配额补位、要闻去 tone、主体原因二分、首板校正、英文标题等 |
| 12-21（一）早报 | 验收 | 方向类提示词约束是否需加硬校验 | `docs/TODO_2026-12-17.md` 第三十节 B | 看真实输出后再定，不先加硬校验 |
| 12-21（一）早报 | 验收 | 新闻筛选两项修复与覆盖观察 | `docs/TODO_2026-12-17.md` 第二十八节、`docs/NEWS_FILTER_MODEL.md` 第十二节 | 五类噪声是否下降、同题合并是否保留第二角度、`tradability` 缺失率 |
| 12-21（一）晚报 | 验收 | 12-18 晚报 P1/P2 修复生效 | `docs/TODO_2026-12-18.md`、`docs/AUDIT_2026-12-18_evening_quality.md` | 12-18 页面不回改；12-21 起生效 |
| 12-21（一）晚报 | 验收 | 昨日回验输入补个股行情 | `docs/PRIOR_REVIEW_MODEL.md`、`docs/TODO_2026-12-18.md` 第 3/19 条 | `data/prior_review/2026-12-21.json` 的 `stock_today[].pct` 不再全空 |
| 12-21（一）晚报 | 验收 | 领涨股涨幅兜底实际命中与留痕 | `docs/API_FALLBACKS.md`、`docs/TODO_2026-12-17.md` 第二十七节 | 若同花顺失败，看 `leader_pct_source=eastmoney/tencent` 与 `fallback_errors` |
| 12-21（一）晚报 | 验收 | 观察点门槛夹取、端侧AI 合成行 | `docs/TODO_2026-12-18.md` 第 9 条、`docs/TODO_2026-12-17.md` 第二十六节 | 门槛按今日成交额 ±10% 夹取；端侧AI 若回主线合成行正常 |
| 12-21～22 | 开发 | 题材管理第三批 ⑧ 四模块处置 | `docs/THEME_OPS_MODEL.md` 13.1 | 先重盘调用链；旧名单已失效，逐模块给保留/收窄/删局部 |
| 12-23 | 开发 | 第 13 项同花顺概念进模型候选 | `docs/THEME_OPS_MODEL.md` 13 节 | 动判断层，落地后观察一周；与 14 错开 |
| 12-24 | 开发 | 第 14 项别名表 + `theme_aliases` 补写方 | `docs/THEME_OPS_MODEL.md` 13.2 | 只收有据可查的别名；不做自动同义合并 |
| 12-25（五） | 验收 | 共振 v3 转正判定 + 参数综合回顾 | `docs/RESONANCE_MODEL.md` 第六节 | 三条判据同时满足才切；缺一条继续影子 |
| 12-25（五） | 验收 | 新闻配额驱动复盘 | `docs/NEWS_FILTER_MODEL.md` 第十二节 | 按三条判据与 `score` 对照复盘；本轮不执行 |
| 12-25（五） | 验收 | 蓄势/主线低位补涨选股口径回验 | `docs/TODO_2026-12-17.md` 第八节 | 12-18～12-24 样本；两项分开统计不混算 |
| 12-27（日） | 运维 | 月度全量桥接 + 落盘容量月检 | `docs/THEME_OPS_MODEL.md` 13 节、`docs/DATA_SIZE.md` | 桥接为既定节奏；月检看 `data/size_log.jsonl` 与阈值 |
| 2027-01-02～03 | 复盘 | 昨日回验每两周复盘（首次） | `docs/PRIOR_REVIEW_MODEL.md`、`docs/TODO_2026-12-17.md` 第二十四节 | 覆盖 12-18～12-31 共 10 个交易日；最多提炼 3–5 条教训回灌 prompt |

## 二、持续观察（不单独排期）

- 12-18 晚报 P1/P2 中未在 12-21 验收完的条目，继续按 `docs/TODO_2026-12-18.md` 推进；已发页面不回改。
- 共振 v3 影子期至 12-25；期间只观察不开发，不调阈值。
- 全量 pytest 的 `tests/test_mcp_run_store.py::test_list_runs_returns_desc_order` 偶发失败，单独重跑通过；12-21 前确认是否时间戳排序抖动。
- 昨日回验模型失败或校验不过时回退确定性文案，不阻断出报；每两周复盘不自动改阈值。

## 三、相关入口

- 交接总入口：`docs/HANDOFF_2026-12-18.md`
- 12-18 待办：`docs/TODO_2026-12-18.md`
- 12-19 待办：`docs/TODO_2026-12-19.md`
- 专项：`docs/NEWS_FILTER_MODEL.md`、`docs/THEME_OPS_MODEL.md`、`docs/RESONANCE_MODEL.md`、`docs/PRIOR_REVIEW_MODEL.md`
