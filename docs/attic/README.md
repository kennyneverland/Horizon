# docs/attic

已归档、**不再维护**的改动。这里的文件只作历史留档，**不能直接应用到当前 `main`**。

## next-day-matrix-2026-11-20.patch

| 项 | 值 |
|---|---|
| 来源分支 | `feat/next-day-matrix`，head `78dc6a53`（2026-11-20 09:11 UTC） |
| 规模 | 422 行 / 17,648 B / blob `a99079ae`，2 个文件 +376/−1 |
| 内容 | `src/processing/next_day.py` 新增 334 行；`src/ai/summarizer.py` +42/−1 |

### 状态：已过期，不能 apply

这份 patch 是 `feat/next-day-matrix` 在 **2026-11-20 09:11 UTC** 的快照。7 小时后，同样的功能以另一条路径进了 `main`：16:47 `d9b3ef4c` 放置，16:48 `f64b2aa2` 删掉错放的副本，16:54 `c8220a69` 落到 `src/processing`。此后 `next_day.py` 又改了 7 轮：

| 日期 | 提交 | 改动 |
|---|---|---|
| 11-21 | `d170047b` | `_BUCKET_BRIDGE` 扩四条产业链下位词 |
| 11-21 | `fd56c51c` | 题材坐标改「今日建议关注题材」，按四类分组 |
| 11-23 | `041a3628` | 新增开盘异动模块 |
| 11-24 | `2ef3cbcb` | 去掉「新苗头」一组 |
| 11-28 | `6708b471` | 今天不开市就不印题材块 |
| 11-28 | `9acb5020` | 题材块标明来源日期 |
| 11-28 | `2012bffb` | `LOOKBACK_DAYS` 5 → 12，休市判断抽成 `market_calendar` |

当前 `main` 上的 `src/processing/next_day.py` 是 **434 行 / 18,769 B / `530e72ff`**（版本表锁着这一行）；patch 里那一版是 **334 行 / 13,518 B / `9bcb29ad`**。`main` 相对 patch 版是 **+146 / −46 行**，不是超集。

### 不要用 `git apply`

- `next_day.py` 在 `main` 上已存在，patch 却把它写成 `new file`，`git apply --check` 直接报 `already exists in working directory`。
- `summarizer.py` 的 context 已经漂移：`main` 上开头多了 `from datetime import datetime`、`from urllib.parse import quote, urlsplit`、`from .localization import normalize_language`，报 `patch does not apply`。
- 就算先删掉文件再应用，也会把 434 行倒退回 334 行，丢掉 11-21 到 11-28 的 7 轮改动，其中包括 11-28 的休市判断与长假回看 12 天。

要复原这一版实现，用 `git show 9bcb29ad`（patch 里 `next_day.py` 的 blob）或 `git show 78dc6a53`（分支 head），不要用这份 patch。

### 为什么还留着

留作历史对照：2026-11-20 那一版 `next_day.py`，与今天 `main` 上的 434 行版本对照，能看出这 8 天里判断逻辑是怎么一步步改的。`feat/next-day-matrix` 分支删除之后，这份 patch 是那一版的唯一载体。
