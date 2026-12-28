# 2026-12-29 审计待验收：只采用主力净额

> 性质：审计方（库库）待验收清单，独立于 `docs/TODO_2026-12-29.md`；只追加不重写历史，验收时逐项记结果，未发生写「未触发」。
> 依据：审计报告 v14 8.5；代码 `23f98a43`（合并后 `a2b30a75`）+ 深夜补修 `caf5c02e`。
> 口径：只采用主力净额（`main_force_net`），不用资金净额替代；取不到就留空标「—」或整块不出并写 errors；gnzjl 只供涨跌幅/领涨股；连板网主力净额（B2/C3）不动。

## 一、12-29 验收项

| # | 验收点 | 看什么（口径） | 通过标准 | 失败处置 |
|---|---|---|---|---|
| 1 | 早报开盘快照无资金净额 | `data/opening/20261229.json` 的 concepts.boards/top 行无 `f` 键；errors 无「资金净额」降级文案 | 无 f、无「资金净额」 | 查 `_parse_gnzjl_rows` / `_full_concepts` |
| 2 | 早报早盘强度空值展示 | 主力净额为空时页面只出「主力净额 —」，无「资金净额（含中单小单，降级）」；模型输入无降级括注 | 页面与模型输入均无资金净额 | 查 `render_morning_watch` / `_watch_focus` |
| 3 | 晚报落盘无 net | `data/market_history/2026-12-29.json` 的 strength_all/industry_all 每行无 `net` 键，仅 `main_force_net` | 无 net 键 | 查 `_parse_ths_block_rows` / `_concept_strength` |
| 4 | 晚报页面与微信推送 | 页面与推送无「资金净额」字样、无 None、无 KeyError；主力净额为空时该列「—」 | 正常出页与推送 | 查 `render_html` / `data_markdown` |
| 5 | 凭证与 errors | 凭证恢复：main_force_net 有值、errors 无 `ths main_force_net`；仍失败：main_force_net 全 null、errors 含「main_force_net 留空（页面不出资金净额列）」；概念/行业单边为空按侧分别记 errors（caf5c02e） | 记录实际分支；单边为空有对应 errors | 未按侧记 → 查 `_main_force_errors` / `_ths_main_force_maps` |
| 6 | 昨日回顾板块净额 | 12-28 strength_all 的 main_force_net 全 null → 昨日回顾模板不出板块净额列；模型输入 net_yi=null 时写「主力净额 —」 | 无 None、无资金净额、无报错 | 查 `_prior_result` / prompt |
| 7 | 题材连续强度键名 | 输出为 `main_force_net` / `latest_main_force_net`（caf5c02e 改名），无 `net`/`latest_net` 残留；共振透传同步 | 键名正确、判定不变 | 查 `theme_streak` / resonance |
| 8 | 连板网板块未受影响 | board_flow source=lianban、money_flow 连板网 Top5、主线追踪/题材池/人气榜正常；B2/C3 连板网主力净额口径未动 | 连板网内容与 12-28 一致 | 异常先查是否误改 lianban 解析 |
| 9 | 全量测试 | `caf5c02e` 称设备回执超时未重跑全量 pytest；核 CI 或本地全量无 FAILED | 全量通过 | 失败项逐条记录 |

## 二、与主 TODO 的关系

- 本清单原拟记入 `docs/TODO_2026-12-29.md`，按用户要求独立成文；主 TODO 不再保留重复清单，避免双份真相源。
- 12-28 已结项（A1–A6、B2、B3、C1、C3、凭证可达性、主验收）见 `docs/TODO_2026-12-29.md` 与 `docs/PROGRESS.md` 的 12-28 验收记录；本文件只列「只采用主力净额」整改后的待验收项。
