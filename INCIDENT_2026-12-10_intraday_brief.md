# 2026-12-10 上午 10:44 出了一份盘中晚报（事故记录）

## 一、现象

- GitHub Actions `Post Market Brief #49` 在北京时间 **10:44** 启动，7 分 46 秒跑完，状态 Success。
- 页面 `docs/post-market/2026-12-10.html` 已生成并发布到 gh-pages。
- 微信推了两轮（文字 + 长图），两个地址都返回 `code:0`，pushid 74399347 / 74399357。
- 落盘 `data/market_history/2026-12-10.json`、`data/zt_pool/2026-12-10.json`、
  `data/focus_themes/2026-12-10.json`（9 题材 / 13 只）、`data/verify/2026-12-10.json`（6 只）、
  `data/signals`、`data/renqi`，并推到 main（135b685 / e71d5fb / ad89c64）。
- 同一时段 `Mainline Map Watch` 在 10:53 启动，3 秒后 `ModuleNotFoundError: No module named 'pydantic'`。

## 二、时间线（UTC）

| 时刻 | 事件 |
|---|---|
| 12-09 12:00 | `post-market.yml` 的兜底 cron（`0 12 * * 1-5`）到点，run 进队列 |
| 12-09 12:10 | `mainline-map-watch.yml` 的 cron（`10 12 * * 1-5`）到点，run 进队列 |
| 12-10 02:44:47 | post-market 的 guard job 才拿到 runner |
| 12-10 02:45:24 | `lianban date/status=2026-12-10 active`，判「有今天的页」，放行 |
| 12-10 02:51:19 | 微信两轮推送完成 |
| 12-10 02:53:59 | mainline-map-watch 才拿到 runner |
| 12-10 02:54:06 | 该 job 在 `maintain_mainline_map.py` 的第一行 import 上死掉 |

两次 schedule 的延迟量分别是 **14h44m** 与 **14h43m**，几乎相同——是同一批 queued run
一起被放出来，不是 cron 配错（远端 main 上两条 cron 都还是 `0 12` / `10 12`）。

同类事件此前发生过一次：脚本注释里记着 **2026-12-09 07:24**，那次也是 UTC 12:00 的
schedule 压了 11 个半小时。**GitHub 的 schedule 在这个仓库被长时间延迟是常态，不是偶发。**

## 三、根因

### 3.1 真正的漏洞：workflow 用 `--date` 把脚本的「收盘前不跑」闸绕过了

`scripts/post_market.py` 里本来就有这道闸（原 5697 行）：

```python
if not args.date:              # 只有「没指定日期」才判
    now = ...
    if now.hour < 15:          # 收盘前
        args.date = 上一个工作日   # 认领前一天，不出今天的报
```

注释写得很清楚：延迟的 run 跑到盘前，不能拿上一交易日的数硬出今天的报。

但 `post-market.yml` 的 Build 步骤是这样调的：

```bash
python scripts/post_market.py --out-dir docs/post-market --date "$TARGET" --save-concepts $EXTRA
```

`TARGET` 在 Check 步骤里已经算成「今天」，**永远非空**，于是 `args.date` 永远有值，
`if not args.date` 永远为假——这道闸从加上那天起就没生效过。

这次 10:44 的 run 因此把 `status=active`（盘中）的数据当成收盘数据出了报。

### 3.2 为什么守卫没挡住

`dispatch_guard.py` 只在 `event == "schedule"` 时去重，判据是「今日页面是否已在线」。
10:44 时页面确实还没有（probe 404），所以它按设计放行——它管的是「今天有没有出过」，
不管「今天收没收盘」。

`post-market.yml` 第 146-152 行的注释也写明：18:30 时站点 `status` 仍是 `active`，
**不能要求 final**。所以 `status` 不能当闸门，时间才是唯一可靠的判据。

### 3.3 mainline-map-watch 的失败与上面无关

`src/processing/__init__.py` 会执行 `from .profiles import ...`，`profiles.py` 依赖
`pydantic`；而 `mainline-map-watch.yml` 只 `setup-python`，从来没有装依赖的步骤。
post-market 装了（`pip install playwright pydantic httpx`），watch 没装。

`profiles` 是后来接进 `src/processing` 的，所以这不是「今天才坏」，而是**这条链路
从引入 profiles 起就没有可用的依赖**。今天只是第一次跑到它。

## 四、影响

| 项 | 影响 | 现状 |
|---|---|---|
| 12-10 页面 | 用 10:45 盘中数据生成，已发布 | 18:30 重跑会覆盖 |
| 12-10 落盘 | market_history / zt_pool / focus_themes / verify / signals / renqi 全是盘中值 | 18:30 重跑覆盖（`write_text` 覆盖写） |
| 微信 | 已推 4 条（2 地址 × 文字+长图） | 18:30 再推 4 条，第 2 个地址（免费版 5 条/天）可能 40001 |
| 12-09 晚报 | 12-09 20:00 的 run 被压到 12-10 10:44，且被 `--date` 绕过 backfill，**12-09 的报从未生成** | 需要手动 dispatch `date=2026-12-09` 补 |
| mainline 映射 | 今天没跑成，新行名没进 `mainline_map.json` | 修依赖后手动 dispatch 一次 |

### 18:30 那次会不会被挡住

不会。`dispatch_guard.py` 第 81 行：`if event != "schedule": return emit(False)`——
Worker 走的 `workflow_dispatch` 一律放行，页面已存在也照跑，会覆盖上午那份。

**但有一个真实风险**：如果 18:30 的 Worker 没起来，20:00 的兜底 cron 会因为
「今日页面已在线」而跳过，今天就没有正确的晚报。上午那份错报把这个兜底位占了。

## 五、修复

1. **`post-market.yml` 不再无条件传 `--date`**：只有 dispatch 显式填了 `date` 才传。
   准点与延迟两条路径都回到脚本自己的判据上。
2. **`post_market.py` 把最终日期回写 `GITHUB_ENV`**：脚本可能在收盘前把日期改成上一个
   工作日，后续步骤（取 `market_history/<date>.json`、写 commit message）不能还用猜的
   `TARGET`。GITHUB_ENV 后写覆盖先写。
3. **时间闸抽成 `_late_backfill_date()`**：边界从 15:00 收紧到 15:05（与 catalysts 的
   盘中窗口同一个边界），可单测。
4. **`mainline-map-watch.yml` 补 `pip install pydantic`**：只装这一个，`mainline_resolve`
   只用标准库，多装是浪费。

## 六、验证

- `tests/test_post_market_entry_gate.py`：盘中/盘前/收盘后/显式回补四个分支 + GITHUB_ENV 写入。
- 今晚 18:30 那次跑完核对：`TARGET` 是否为 2026-12-10、页面是否用收盘数据、
  `data/market_history/2026-12-10.json` 的涨停数是否与收盘一致。
