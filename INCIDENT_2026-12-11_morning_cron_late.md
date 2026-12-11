# 2026-12-11 00:56 早报空跑一次并判红（事故记录）

## 一、现象

- GitHub Actions `Daily Horizon Summary #77` 在北京时间 **12-11 00:56** 启动，
  `47m10s` 后 Failure，报错：

  ```
  ::error::2026-12-11 该出报，但 docs/_posts 下没有 2026-12-11-summary-*.md：早报没生成
  ```

- 这个时刻不在任何计划里：早报的准点路径是 Cloudflare Worker 在 **09:02** 调
  `workflow_dispatch`，兜底 cron 是 `'20 2 * * *'`（UTC 02:20 = 北京 10:20）。
- 同一晚 09:02 的早报、18:30 的晚报都正常出报，只有这一次是空跑。

## 二、时间线（UTC）

| 时刻 | 事件 |
|---|---|
| 12-10 02:20 | `daily-summary.yml` 的兜底 cron 到点，run 进队列 |
| 12-10 02:44 | 同批的 `post-market.yml` 兜底 cron 也进队列（见 `INCIDENT_2026-12-10_intraday_brief.md`） |
| 12-10 16:56:12 | **早报的 guard job 才拿到 runner**，延迟 **14h36m** |
| 12-10 16:56:23 | guard 探 `2026/12/11/summary-zh.html` → 404；无在跑的 run → 放行 |
| 12-10 17:43:09 | horizon 写出 `2026-12-10-summary-zh.md` / `-en.md`，**并推送 webhook（2 个 endpoint，均 200）** |
| 12-10 17:43:18 | 收尾按北京日期找 `2026-12-11-summary-*.md`，不存在 → exit 1 |
| 12-11 01:02:50 | 09:02 的 dispatch 正常跑完，`build marker stamped on 1 file` |

延迟量 14h36m，与 12-10 那次的 14h44m / 14h43m 几乎一致——同一批 queued run
被一起放出来。**GitHub 的 schedule 在这个仓库被压 11~15 小时是常态**，不是偶发；
cron 原文在 12-10 当天就是 `'20 2 * * *'`，未被改过。

## 三、根因

### 3.1 延迟跨过零点，目标日从 12-10 漂成 12-11

cron 本该服务 12-10 的早报。压到北京 12-11 00:56 才执行时，
`dispatch_guard.py` 用 `datetime.now(Asia/Shanghai).date()` 得到 **12-11**，
去探 12-11 的页面（次日早报当然还没生成，404），再查「今日有无在跑的 run」
（也没有），于是判定「今日尚无产物」→ 放行。

guard 的判据是「今天有没有出过」，**不认「这次 schedule 本该服务哪一天」**。
延迟一跨零点，它就失去了拦截能力。

### 3.2 同一次运行里日期口径劈叉

| 环节 | 取哪个日期 | 结果 |
|---|---|---|
| horizon 进程 | runner 的 **UTC** 日期 | 认为今天是 12-10，写 `2026-12-10-summary-zh.md` |
| `Stamp summary build marker` | **Asia/Shanghai** | 找 `2026-12-11-summary-zh.md` → 不存在 → 红 |
| `Deploy to GitHub Pages` / 长图 | 跟随上一步 | 因红未执行 |

北京 00:00–08:00 这个窗口内，UTC 与北京必然差一天（北京 08:00 = UTC 00:00）。
所以这类运行**注定失败**，且失败前已经写完文件、推完 webhook。

### 3.3 与 12-10 盘中报事故同源

`INCIDENT_2026-12-10_intraday_brief.md` 修的是晚报 `--date` 绕过脚本时间闸；
早报这条链路当时没有同类护栏，所以同一个「延迟跨零点」在这里重演了一次。

## 四、影响

| 项 | 影响 | 现状 |
|---|---|---|
| 微信推送 | 用户收到**重复的 12-10 早报**（2 个 endpoint，均 200） | 已发生，不可撤回 |
| `data/opening/20261210.json` | 09:40 开盘快照被写成 00:56 抓到的全天数据（`total_sealed` 23→59、`fetched_at` 变为 12-11T00:56） | **09:02 早报（`19fe1a4`）已自动修回原版**，与 `4ec1f3e` 逐字节一致 |
| `data/news_pool/2026-12-10.json` | 被 00:56 那次重写（8492 行变更） | 未恢复，待评估是否需要 |
| 12-11 空数据 | `calendar` 0 条、`asia_closed`「no open prints」等被 `47b3d41` 提交 | 已被 `19fe1a4` 覆盖为 09:02 的正确版本 |
| 线上页面 | Deploy 未执行，12-10 页面仍是早上那版 | 未被覆盖 |
| 额度 | 339 万 tokens | 已消耗 |

> 初判时我按 `47b3d41` 的 diff 认定开盘快照「仍是坏的」，要求恢复；
> 复核 `git log -- data/opening/20261210.json` 后发现 `19fe1a4` 已经把它改回
> `4ec1f3e`，`git diff 4ec1f3e` 为空。**这条恢复项不需要做**，判断已更正。

## 五、修复

只加一道时间窗，不改任何取数与出报逻辑：

1. `dispatch_guard.py` 新增 `_now()` 与 `_in_window()`，读环境变量
   `GUARD_WINDOW`（形如 `8-12`，小时，左闭右开；支持跨零点写法如 `22-2`）。
   在 `event == "schedule"` 分支、任何探测之前判断：不在窗口内直接
   `skip=true` 并打印原因。解析失败时打一行提示、按未配置处理，不阻断。
2. `daily-summary.yml` 的 guard step 设 `GUARD_WINDOW: "8-12"`。
   下限取 8 的理由：北京 08:00 起 UTC 与北京同日，跨零点劈叉不再成立；
   上限 12 覆盖兜底 cron（10:20）及其合理延迟。
3. `post-market.yml` **不设**窗口：晚报主路径 18:30、兜底 20:00，
   且已有 `_late_backfill_date()` 处理盘前认领，加窗口会误伤。

`workflow_dispatch` 一律放行，回补与重跑不受影响。

## 六、验证

- 新增 `tests/test_dispatch_guard.py`（11 项）：
  - 窗口外 schedule（北京 00:56）→ skip，且连页面都不探；
  - 窗口内 schedule（10:20）→ 继续探测、按产物判定；
  - dispatch → 绕过窗口；
  - `GUARD_WINDOW` 写错 → 忽略、不崩；
  - 边界（8 含、12 不含）与跨零点（`22-2`）逐点断言。
- 全量 `pytest tests`：**1606 项通过，0 失败**（原 1595 + 新增 11）。

## 七、未做与待办

1. **日期口径统一**（未做）：`Stamp summary build marker` 仍自己算「今天」。
   更稳的做法是用 horizon 实际写出的文件名取日期，而不是并行算一次。
   这属于行为改动，留到有基线后单独做。
2. **`data/news_pool/2026-12-10.json`**（未做）：被重写后没有自动修复。
   是否回滚需先确认它是否被下游按历史回溯读取。
3. **`post-market.yml` 的时间窗**（未做）：目前靠脚本内的
   `_late_backfill_date()` 兜底，暂不叠加第二道判据。
