# 2026-12-15 第三方评估：晚报承接当日早报

## 评估指出的问题

- 12-15 晚报的显性回验只指向 12-14 晚报与 12-14 早报，没有引用 12-15 早报的 25 条新闻、隔夜外围或开盘异动。
- 晚报流程里的 morning_eval 被跳过，日志原文「eval: data/morning_history 下没有档案，跳过」。
- 可用的早报信息未用：赛力斯 AIROB（当日涨停）、隔夜费半 -3.07% 与芯片走强的背离、领先股份解禁、影视游戏映射、开盘异动（18 只封板、最高 3 板）。

## 根因

1. 早报归档 `data/morning_history/<date>.json` 由早报 orchestrator 写入，但 `.github/workflows/daily-summary.yml` 的「Commit daily archives」路径清单没有 `data/morning_history`（也没有 `data/morning_card`），早报 runner 上写完即随容器消失；晚报 runner 读不到，`scripts/morning_eval.py` 只能跳过。
2. 早报的隔夜外围只在渲染时取用，没有落盘；晚报无法回看早报当时给出的外围读数与传导判断。
3. 晚报流程没有任何读取当日早报的步骤，模型输入也没有早报条目或早报点到的个股。

## 已改

- **早报归档**：`daily-summary.yml` 提交路径加入 `data/morning_history`、`data/morning_card`、`data/morning_overnight`，存在才提交。
- **隔夜快照**：`src/ai/summarizer.py::_overnight_block` 把已取到的指数、`macro_line`（传导句）、`macro_map`、`event_note` 留在实例上；`src/orchestrator.py` 在生成中文早报后写入 `data/morning_overnight/<date>.json`，失败不挡出报。
- **晚报承接**：`scripts/post_market.py::_morning_today` 读取当日 `morning_history`、`morning_overnight`、`opening`、`zt_pool` 与今日 `theme_watch`，产出 `morning_today`：隔夜外围、09:45 开盘异动与收盘对照（开盘高标收盘仍涨停几只）、今日涨停集中题材、早报点到且今日真涨停的个股（含对应今日题材/板块与早报标题）。该块进入 `payload` 与模型输入。
- **页面固定段**：`scripts/post_market_page.py::_morning_check_html` 在「盘面变动归因」后输出一段「今日早报的隔夜传导兑现」：早报隔夜外围与传导、09:45 开盘封板与收盘对照、今日涨停集中、早报点到且今日涨停的个股。缺哪项写哪项，全缺整段不印；只陈述事实，不写因果。
- **提示词**：`SUMMARY_PROMPT` 增加 `morning_today` 口径与要求——归因段把早报点到且今日涨停的票写进对应主线题材的催化（「早报 09:11 提到 X，今日涨停」，只作并列事实），隔夜与开盘兑现由页面固定段交代，正文不重复报数。
- **测试**：新增 `tests/test_morning_today_1216.py` 5 条，覆盖对齐、缺档整块不印、页面固定段文案、提示词与早报工作流提交路径。

## 验收与边界

- 生效时点：下一期（12-16）早报起归档；12-16 晚报起页面出现固定段与早报涨停股催化。
- 12-16 晚报的 `morning_eval` 仍可能提示无更早档案（12-15 早报未归档），12-17 晚报首次回填 12-16 早报命中率；这是归档起点造成的，不是链路未通。
- 2026-12-15 已发布晚报不回改、未重推。
- 全量测试通过；`scripts/version_table.py --check` 一致。

## 标题修订

2026-12-15 用户拍定：固定段标题由「今日早报的隔夜传导兑现」改为「隔夜外盘传导观察」，从下一期晚报起生效；其余口径与数据不变。

## 标题修订更正（2026-12-15 夜）

用户收到 12-15 晚报后指出：标题「隔夜外盘传导观察」下的内容实际是「开盘异动盘后对比」，不是外盘传导。前一条「只改标题、其余口径与数据不变」作废。

- 「开盘异动盘后对比」只保留 09:45 开盘封板→收盘涨停对照。
- 新增「隔夜外盘传导观察」置于其前：隔夜外盘 → 今日亚太 → 今日 A 股指数/涨停结构 → 涨跌方向对照；早报归档有 `macro_line` 时并列展示为「早报传导提示」。
- 新段是方向对照，不做逐行业因果归因；12-16 晚报首跑验收。
