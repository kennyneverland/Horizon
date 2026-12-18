# 落盘保存内容与容量统计

> 用途：回答“项目落盘保存了什么、占多大、离阈值多远”。工具：`scripts/data_size.py`；工作流：`.github/workflows/data-size.yml`。首次基线实测：2026-12-18（手动运行，未写 `data/size_log.jsonl`）。

## 一、统计口径

- 仓库总量：遍历仓库根目录，跳过 `.git`、`node_modules`、`__pycache__`、`.pytest_cache`、`.mypy_cache`；**不跳过 `.venv`**，所以本机仓库总量包含本地虚拟环境（`.venv` 不在 git 跟踪范围）。
- `data/`：仓库内的落盘数据目录；每日早晚报会写 `data/market_history`、`data/zt_pool`、`data/analysis` 等。
- 阈值：仓库 **800 MB**、`data/` **400 MB**、单文件 **40 MB**（在 GitHub 50 MB 警告、100 MB 拒收前留提前量）。
- 月检：`.github/workflows/data-size.yml` 每周日 20:00（北京）起来，仅“当月最后一个周日”执行；也可手动 `workflow_dispatch`。`--write-log` 追加 `data/size_log.jsonl`，`--check` 超阈值退出 2，`--push` 发卡片（需 `HORIZON_WEBHOOK_URL`）。

## 二、2026-12-18 基线

| 项 | 本月 | 较上月 |
|---|---|---|
| 仓库（不含 `.git`，含本地 `.venv`） | **293.7 MB** | —（第一条记录） |
| `data/` | **31.2 MB** | —（第一条记录） |
| 文件数 | **9544 个**（`data/` **228 个**） | — |

- 距仓库 800.0 MB 预警线还剩 **506.3 MB**；这是第一条记录，下个月起才能算增速。
- 最大单文件（前 5）：
  1. `.venv/Lib/site-packages/playwright/driver/node.exe` **95.5 MB**
  2. `.venv/Lib/site-packages/primp/primp.pyd` **14.7 MB**
  3. `.venv/Lib/site-packages/cryptography/hazmat/bindings/_rust.pyd` **8.7 MB**
  4. `.venv/Lib/site-packages/pythonwin/mfc140u.dll` **5.4 MB**
  5. `.venv/Lib/site-packages/pydantic_core/_pydantic_core.cp312-win_amd64.pyd` **5.2 MB**
- **越线说明**：脚本报 `.venv/Lib/site-packages/playwright/driver/node.exe` 95.5 MB 超过 40 MB 单文件阈值；该文件在本地 `.venv`，不在 git 跟踪范围，不是仓库提交风险。若要只看受控文件，可在干净 clone 上跑，或后续把 `.venv` 加入 `SKIP_DIRS`（本次未改脚本）。

## 三、`data/` 子目录体积（2026-12-18）

| 子目录 | 约 MB | 文件数 | 保存内容（按目录名） |
|---|---:|---:|---|
| `cache_backup` | 7.00 | 8 | 缓存备份（含 `theme_keywords.json` 等旧副本） |
| `news_pool` | 5.45 | 10 | 新闻池/新闻筛选落盘 |
| `analysis` | 4.58 | 16 | 每日分析结果 |
| `theme_pool` | 3.72 | 4 | 题材成员池 `pool.json`、代码补全表等 |
| `fundamentals` | 0.69 | 1 | 基本面缓存 |
| `market_history` | 0.64 | 12 | 大盘/市场历史 |
| `ai_trace` | 0.63 | 6 | 模型输入/核对底稿 |
| `theme_from_limitup` | 0.57 | 9 | 涨停股反推题材 |
| `zt_pool` | 0.39 | 15 | 涨停池快照 |
| `focus_ledger` | 0.11 | 2 | 推荐台账 |
| `ths_hot_list` | 0.08 | 6 | 同花顺热榜 |
| `theme_next_day` | 0.07 | 4 | 次日题材 |
| `morning_history` | 0.05 | 3 | 早报历史 |
| `resonance_replay` | 0.04 | 2 | 共振回放 |
| `verify` | 0.04 | 10 | 验收/核对 |
| `resonance_judge` | 0.03 | 7 | 共振判定 |
| `renqi` | 0.02 | 1 | 人气榜 |
| `opening` | 0.02 | 19 | 开盘数据 |
| `focus_prune` | 0.01 | 5 | 推荐裁剪记录 |
| `us_movers_hits` | 0.01 | 7 | 美股映射命中 |
| `focus_themes` | 0.01 | 10 | 关注题材 |
| `morning_card` | 0.00 | 4 | 早报卡片 |
| `prior_review` | 0.00 | 1 | 昨日观点回验（12-18 首份） |
| `calendar` | 0.00 | 18 | 交易日历 |
| `signals` | 0.00 | 4 | 信号 |
| `asia_closed` | 0.00 | 8 | 亚太休市记录 |
| `morning_overnight` | 0.00 | 3 | 隔夜外盘 |

> 说明：MB 按 1024×1024 换算并四舍五入到 0.01 MB；`0.00` 表示小于 0.01 MB 而非空目录。

## 四、月检与下次检查

- 本次（12-18）为手动基线，`data/size_log.jsonl` 尚未生成。
- 首次自动月检：**2026-12-27（周日）20:00 北京**（12 月最后一个周日）；之后每月最后一个周日。
- 月检要看的：仓库/`data/` 是否接近阈值、增长最快的目录、最大单文件、是否出现新的 40 MB 越线文件。
- 超阈值处理：先看是否本地 `.venv` 等非跟踪文件造成；若是 `data/` 真实增长，再评估归档或清理，不在月检里自动删数据。
