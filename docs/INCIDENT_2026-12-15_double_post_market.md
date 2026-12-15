# 2026-12-15 晚报出了两版（兜底 cron 延迟释放 + 18:30 准点）事故记录

## 一、现象

- 12-14 20:00 的兜底 schedule（`0 12 * * 1-5`）被 GitHub 压到 12-15 17:53 才释放（延迟约 21h53m），
  run 49512461202 17:53:08 → 18:01:40；guard 当时只有「今日页面是否已在线」判据，见页面未上线即放行，
  出了一版 2026-12-15 晚报并推送（文字 + 长图）。
- 18:30 Cloudflare Worker 调 `workflow_dispatch`，run 49519245622 18:30:32 → 18:36:40 照常再出一版并再推一轮；
  今天读者收到两轮推送（每轮 3 个地址 × 文字 + 长图）。
- 17:50 核心数值已 final（涨停 40 / 跌停 31 / 炸板 6 / 最高 3 板，封板率 58.8%），两版差异在人气榜第 10、
  台湾加权、期指、热榜热度、第三方复盘正文（17:57 抓到 12-08 旧页被拒、整节不印），以及模型内容
  （诗句《江雪》→《游山西村》、潜伏 我武生物 → 长高电气 等）。

## 二、对 12-16 早报、晚报的影响（复核口径：读 12-15 落盘与已发页面 JSON 块）

### 早报（12-16）

1. `data/focus_ledger/2026-12.jsonl` 只有一行 12-15（18:35 版覆盖了 17:53 版，没有重复行）。
   但这一行是页面渲染前写入的：含监管名单票 华新精科、非成员主攻 雷迪克（芯片）/ 新疆火炬（天然气），
   以及点它们名的信号。早报 `FocusWindow` 读这一行建 10 日台账票池，会把 新疆火炬、雷迪克 当 12-15
   主线主攻票，把 天然气 当完整主线题材；华新精科虽被 10 日监管名单剔除，题材信号仍带着它。
2. 已发页面 `2026-12-15.html` 的 `next-day-brief` JSON 块（早报 `next_day.load` 读 gh-pages 页面，
   已发页面不回改）仍含 机器人概念 的 华新精科（主攻）与「华新精科（未在涨停池）若晋级首板，则确认主线强度维持。」
   → 12-16 早报「今日建议关注题材」会照印。
3. `data/verify/2026-12-15.json` 两轮累加成 14 只（含第一轮遗留的 我武生物）；该文件只被
   `scripts/verify_watchlist.py` 人工回验读取，不进早报 / 晚报渲染，但回验统计会多算一只读者没看到的票。
4. 其余落盘（market_history、zt_pool、focus_themes、focus_prune、resonance_judge、ai_trace、ths_hot_list、
   renqi history）均被 18:35 版整份覆盖，没有重复行。`log/poem.json` 追加了 12-15 两条留痕（两轮各一条），
   只作审计，不参与渲染。

### 晚报（12-16）

1. 昨日推荐兑现与 `focus_ledger.verify` 按 12-15 台账行的 `model` 逐条判：不修的话会把 天然气（新疆火炬）、
   芯片（雷迪克）当读者看过的推荐去评，重演 12-14 电力「引用了页面未展示的信号」。
2. 12-15 的 market_history、theme_streak、zt_pool、ths_hot_list、renqi 均为 18:35 版，与已发页面口径一致，
   12-16 晚报照常读取，无需改。
3. 已发页面不回改：12-15 页面「明日关注 · 主线」仍显示 华新精科 与「若晋级首板」，天然气主线块被成员校验滤掉、
   只剩主线低位补涨 东方环宇——读者已看到，不回改。

## 三、已修

### 触发侧

- `.github/workflows/post-market.yml`：guard 步骤 env 加 `GUARD_WINDOW: "19-24"`。19:00 前被释放的 schedule
  属于前一天的 cron，一律跳过；19:00 之后仍由「今日页面已在线」去重。与早报 8-12 是同一个取舍。

### 落盘侧（`scripts/post_market.py`）

- `_prune_focus_signal_names`：signal 点名的票在监管异动名单时不补回票池，按剔名处理。
- 新增 `_drop_nonmember_focus`：主线 / 活跃的主攻票必须是该题材当日 `theme_watch` 成员（无卡片 fail-open）；
  非成员移出、删空题材整条去掉、主线只剩补涨时清空信号；潜伏与补涨不动。台账、verify、focus_themes 都走这一份 payload。
- `_save_verify_rows`：同日重跑改为整份覆盖（`date` 相同的旧行全部替换），不再按 (code, date) 合并。
- `_prune_focus_signal_names` 补板数/去板数：涨停（池未收录）的票不在当日涨停池、板数未知，signal 点它名时不写板数（附着在票名后的（首板）/（N连板）与「晋级首板」一并去掉，留痕进 `focus_prune` 的 `board_claims_removed`）。

### 早报侧（`src/processing/next_day.py`、`src/processing/focus_history.py`、`src/ai/summarizer.py`）

- `focus_history.recent_risk_names()`：读 10 日台账 `risk` 名单（与 `FocusWindow` 同一份）。
- `next_day.cross(..., blocked=...)`：页面 JSON 块里的票在名单上就剔掉（roles/tags 跟着走），票全剔光的行整行去掉；
  signal 点到名单上的票时整条不印。
- `DailySummarizer._next_day_block` 传入 `focus_history.recent_risk_names()`。

### 数据修复（12-15 落盘，供 12-16 读取）

- `data/verify/2026-12-15.json`：14 → 10 只（去 我武生物[第一轮遗留]、华新精科[监管]、雷迪克 / 新疆火炬[非成员主攻]）。
- `data/focus_ledger/2026-12.jsonl` 12-15 行：机器人概念 剔 华新精科、信号清空；芯片 剔 雷迪克、信号保留；
  天然气 剔 新疆火炬、无主攻信号清空（补涨 东方环宇 保留）；潜伏 特高压 不变；risk 名单原样保留。
- `data/focus_themes/2026-12-15.json` 同步：4 题材 / 6 只。
- `data/focus_prune/2026-12-15.json` 保留当晚原样（当次运行留痕，不追改）。

### 未做

- 没有重跑今天晚报、没有再推送：读者已收到 18:35 版，Server酱 额度未再消耗。

## 四、验收

- 12-16 早报：「今日建议关注题材」不再出现 华新精科，机器人概念无「若晋级首板」观察点；台账票池不含
  新疆火炬、雷迪克 的主攻档。
- 12-16 晚报：昨日推荐兑现只评 机器人概念 / 芯片 / 天然气（东方环宇）/ 特高压 四条，不引用未展示的天然气主攻。
- 定向测试 `tests/test_double_run_1215.py`（8 项）与全量测试通过。
