# 外部抓取接口降级与踩坑处理

> 用途：汇总同花顺、东财、腾讯、新浪、连板网等外部接口的主备顺序、失败留痕、口径变化与踩过的坑。数据源清单见 `docs/DATA_SOURCES.md`；具体历史验收见 `docs/AUDIT_2026-12-16_sector_flow_layers.md`、`docs/ACCEPT_2026-12-17.md`。

## 一、通用纪律

1. **逐级降级、独立留痕**：每个源独立 try/except，失败写 `errors` 或专用 `*_error` / `fallback_errors`；不因一个可选源失败阻断整份早晚报。
2. **不用旧快照凑数**：取不到就整块不渲染或保留原值并标注来源；热榜取不到不扩容，不用旧快照。
3. **空值就是空值**：源没有的字段写 `null`，不以 0 顶替；页面不把 null 写成 0。
4. **口径不混算**：换源后行数、名称体系、复权口径可能变化；跨源只做逐级兜底，不把两套口径相加。
5. **日期闸**：源返回的日期不是目标交易日就视为失败或跳过；不能拿昨天的数冒充今天。
6. **配额源不测试性全量抓取**：lianban 每 IP 每天约 40 个题材页配额；429 是滚动限流，按 20/45/90/180 秒退避，抓取中途不切换出口 IP。
7. **不反复重试已整段不可用的源**：东财 502/连接重置时换源比退避更有效；只有像亚太开盘这种可重试场景才重试一轮。

## 二、接口总表

| 场景 | 主源 | 兜底顺序 | 失败处理 | 实现 |
|---|---|---|---|---|
| 大盘成交额 | 同花顺 `thsdk.klines` | 东财 `push2his` 指数日线 → 保留连板网原值 | `extra.turnover.source=lianban`，`errors` 留痕 | `src/processing/turnover.py`、`scripts/lianban_extra.py` |
| 领涨股涨幅 | 同花顺 `a_share_quotes_by_code` | 东财 `ulist.np/get` → 腾讯 `qt.gtimg.cn` | `leader_pct_source`、`leader_pct_fallback_errors`；全失败 `leader_pct_error` 进 `payload.errors`，不阻断主表 | `src/processing/ths_quotes.py` |
| 板块资金流 | 连板网 | 东财 `clist` → 同花顺 `block_quotes` | 每层失败写 `payload.errors`；仅当日实时，非今日跳过东财/同花顺兜底 | `scripts/post_market.py`、`src/processing/eastmoney.py` |
| 个股 60 日/K 线 | 腾讯前复权（主域名→备用入口） | 东财 `push2his`（`fqt=1`，实测后复权）→ 新浪（不复权） | 命中后两级打 warning 标明口径变化 | `src/processing/price_stage.py` |
| 亚太开盘 | 东财 `ulist.np/get`（`f46/f60`） | 新浪 `b_NKY/b_KOSPI`；台湾 TWSE；港股新浪 `rt_hk` | 东京/首尔重试一轮；单市场失败不拖累整行；无当日开盘价不出行 | `src/processing/asia_open.py` |
| 隔夜美股 | 新浪 `gb_*` | —（不设实时兜底，按新浪收盘） | 缺行不补；标明所属交易日 | `src/processing/overnight.py` |
| 昨日观点回验 | 模型 | 校验失败/调用失败回退确定性文案 | `status=failed/invalid/rejected`，不阻断出报 | `src/processing/prior_review.py` |
| 热榜 | 同花顺热榜 | 无 | 失败直接抛，取不到不扩容、不用旧快照 | `src/processing/ths_hot_list.py` |
| 人气榜 | 同花顺+东财两源自建 | 不依赖连板网 | 取不到少一块，不挡整份 | `scripts/post_market.py` `collect_renqi` |
| 诗句 | 模型选诗 | 撞库 3 次失败用本地备选库 | `data/poems_fallback.json` | `scripts/post_market.py` |

## 三、同花顺 thsdk（反复踩坑）

### 3.1 版本号陷阱

- 本地 `thsdk.__version__` 报 **3.0.0**，但公共 PyPI 最新包版本是 **2.0.3**；`2.0.3` 包内 `__version__` 就是 `3.0.0`，两者是同一份代码。
- 判断装了什么版本，看 `importlib.metadata.version("thsdk")` 或 `site-packages/thsdk-<ver>.dist-info`，不要看 `__version__`。
- 已核实 2.0.3 包含 `auth()`、`industry_block_quotes`、`concept_block_quotes`，字段名与 `_rows` 一致；CI 安装 2.0.3 可用，无需锁 3.0.0。

### 3.2 认证与 API 形态

- `thsdk.auth()` **无参即成功**，按“显式凭据→环境变量→已有会话→临时账户”落到临时账户，不需要扫码，也不需要本机同花顺客户端。
- 当前是模块级函数式 API（`thsdk.resolve_block`、`block_constituents`、`klines` 等），**没有** `THS` 类；旧文档里 `with THS() as ths` 不适用。
- `post-market.yml` 安装 `thsdk` 失败只打 warning，后果是第二层同花顺兜底不可用，不影响东财兜底。

### 3.3 取数注意

- 指数代码必须带市场前缀：上证 `USHI1A0001`、深证成指 `USZI399001`；`klines` 的 `turnover` 单位为元。
- `industry_block_quotes(limit=500)` / `concept_block_quotes(limit=500)` 只有当日主力净额、成交额、涨幅等当日字段；`net_3d/net_5d/net_10d/tail_delta/limit_up/leader` 为 `null`。`date != 今日` 时跳过，不拿实时数据补历史。
- 概念规模/成分只用 `resolve_block(name=...)` 精确匹配板块 ID 后取，不用模糊包含；近名不等于同一板块。

## 四、东方财富

- **稳定用法**：`push2his` 指数/个股日线（`f57` 成交额；`fqt=1` 实测为后复权，不是前复权）；`ulist.np/get` 批量行情（领涨股涨幅 `f12,f3`，每批 50 个）。
- **易失败用法**：`clist` 板块资金流翻页（`pz=100`，最多 6 页）会遇到 502、连接重置；整段不可用时不要对它反复重试，直接降到下一层。
- **亚太**：`ulist.np/get` 取 `f46` 开盘、`f60` 昨收、`f86` 时间戳；实测会 302 到 `push2delay`，代码用 `follow_redirects=True` 跟随；失败重试一轮后走新浪。
- **日期闸**：东财休市日也可能带当前时间戳返回上一交易日行情；必须用 `session_days`（新浪报价日期）和 `f86` 双重校验，不能只看时间戳。

## 五、腾讯与新浪

- **腾讯 K 线**：`web.ifzq.gtimg.cn/appstock/app/fqkline/get` 前复权；主域名 501 时先走腾讯备用入口（`TENCENT_KLINE_PROXY`），仍失败才退东财/新浪。
- **腾讯领涨股涨幅**：`qt.gtimg.cn` 末级兜底，只补领涨股一只，不拉完整成分涨幅。
- **新浪 K 线**：不复权，作为最后兜底；命中时 logger 打 `fell back to SINA (unadjusted)`，事后可追溯哪只票换了口径。
- **新浪美股/亚太**：`hq.sinajs.cn` 需 `Referer: https://finance.sina.com.cn`；TWSE 不能带新浪 Referer（会返回空 body）。

## 六、板块资金流三层口径

| 层 | 源 | 字段 | 备注 |
|---|---|---|---|
| 第一层 | 连板网 `/live/wb.json` + `wbrng.json` | 当日 + 近 3/5/10 日、尾盘 Δ、涨停数、领涨股、成交额 | 日期不符不用；每 IP 配额受限 |
| 第二层 | 东财 `clist` | 当日 + 3/5/10 日；无 `tail_delta/limit_up/turnover` | `fallback_level=1` |
| 第三层 | 同花顺 `thsdk` | 仅当日 `net`、`turnover`、`pct`；多日字段全 `null` | `fallback_level=2`；`source=ths` 不能写“连续 N 日” |

- 页面来源映射：`lianban→第三方信源`、`eastmoney→东财`、`ths→同花顺`；`status` 为 `closed`（15:00 后）或 `intraday`。
- 每层成功即停；三层都失败才不渲染该块，失败逐层写 `payload.errors`。

## 七、落盘留痕字段

- 成交额：`extra.turnover = {source, date, errors}`；`extra.breadth.today.turnover_source`、`turnover_scope`。
- 领涨股：`board_flow.leader_pct_source`（`ths` / `eastmoney` / `tencent`，可能用 `+` 拼接）、`leader_pct_matched`、`leader_pct_requested`、`leader_pct_fallback_errors`、`leader_pct_error`。
- 板块资金：`board_flow.source`、`fallback_level`、`status`、`as_of`、`missing_fields`。
- 回验：`data/prior_review/{date}.json` 的 `status`、`rejected`、`errors`。

## 八、验收关注点

- 12-21 晚报：若同花顺领涨股涨幅失败，确认 `leader_pct_source=eastmoney/tencent`、`leader_pct_fallback_errors` 有值、页面涨幅恢复且不阻断主表。
- 12-21 晚报：大盘成交额若同花顺失败，看 `extra.turnover.source` 是否为 `eastmoney`；两级都失败应为 `lianban` 且有 `errors`。
- 12-21 早报：亚太开盘若东财失败，看新浪/TWSE 是否补上；休市行是否标“休市”而不是缺行。
- 任何时候：`null` 不写成 0；`source=ths` 不写“连续 N 日”；不同来源的板块名不混用。

## 五、同花顺官方 Financial-API（#17，12-22 提前切换）

- 运行环境：本机用户环境变量 `HITHINK_FINANCE_API_KEY` 已配置（41 位，未入库、不写日志）；当前会话可用。接入 GitHub Actions 前需把 Key 加入仓库 Secrets，先出最小 workflow diff 经确认。
- 12-19 小样本实测：涨停池（12-18）57 只且均有涨停原因，本地东财 `zt_pool` 50 只全部被覆盖，API 多 7 只（000010/002501/002514/002547/301030/603825/603843）；`cn_concept` 390 个；`华为昇腾` 886058.TI 成分 117 只；热股榜 30 只；均 HTTP 200 + code=0。
- 接入顺序（12-19 用户定）：① 东财涨停池 `zt_pool` → 同花顺主源切换，最小改动 + 对照日志，东财留兜底；② 行情/财务影子比对 5～10 个交易日一致后切换；③ 人气榜/行业分类只兜底，不混用口径。F10 概念页与 lianban 题材/复盘页保留共存。
- 验收：① 连续 ≥5 个交易日对照日志，逐条列差异与口径原因，东财 100% 覆盖、切换后回归通过；② 行情/财务比对一致；③ 不混用不同榜单/分类口径。
- 2026-12-22 提前落地第一层：`scripts/post_market.py` 涨停池改为同花顺 `GET /api/a-share/special-data/limit-up-pool` 主源，东财 `zt_pool` 兜底；同花顺失败/空集才用东财。每日两源都取一次，差异写 `data/zt_pool_compare/<date>.json`（连续 ≥5 个交易日对照）。12-22 实测：同花顺 36 只、东财 32 只、交集 31；同花顺多 5 只（000010 *ST美丽、002501 *ST利源、002547 *ST春兴、300068 ST南都、600530 ST交昂），东财多 1 只（603360 百傲化学）。当日 `data/zt_pool/2026-12-22.json` 已按同花顺重写；已发晚报不回改，12-23 起生效。

## 九、涨停池 sector 补全（2026-12-23 定稿）

- 口径：`sector` 保持同花顺 90 类行业（现行一级行业），由 fuyao `GET /api/a-share-index/constituents/ths-index-list-by-stock?type=industry` 按股票代码反查补全；取不到留空，不猜、不补 0。
- 旧 31 类已取消（2026-12-23 主团队定稿）：不再设 `sector_display` 或第二字段；`sector`、行业指数、第三级校验统一只认同花顺 90 类行业。
- 2026-12-22 抽查：`data/zt_pool/2026-12-22.json` 36 行，旧文件 sector 31 行有值、5 行空；已有值为东财截断名（如「房地产开」「旅游及景」），与审计「0/36」不符。该历史文件不回改；12-23 起由 fuyao 反查输出全名。
- 12-22 同花顺 36 只实测：fuyao 行业反查 36/36 有值，名称与 `data/ths_block_catalog.json` 的 90 类行业一致。
- 切换日验收：报「行业分类题材命中 90 类行业指数的条数 ÷ 行业分类题材总数」，漏配补 `_STRENGTH_ALIASES_HY`；页面注明行业名自 12-23 起变细，与历史 31 类不可直接跨日比。
- 2026-12-23 追加兜底：fuyao 行业反查取不到时，用已落盘的 `data/ths_concept_members.json` 同花顺行业板块成员反查，只认 `data/ths_block_catalog.json` 的 90 类行业名，取不到仍留空、不猜。该文件现有 73 个行业块、覆盖 4846 只；12-22 的 36 只样本可补 28 只（fuyao 正常时不用它）。注意：`data/stock_concepts` 是同花顺 F10 概念全量索引，只有概念、没有行业字段，不能直接当 `sector` 兜底。
- 兜底观测字段：`payload.ths_industry_fallback = {requested, filled, still_missing}`；只要 fuyao 有缺就会落这个字段，便于切换日核对补了多少、还剩多少。
- 2026-12-23 补全：按 fuyao `GET /api/a-share-index/constituents/ths-stock-list` 补 15 个缺失行业块，另 2 个（汽车服务及其他、黑色家电）上游接口报错，改用同花顺 iFinD 选股补入。补后 `ths_concept_members.json` 共 488 块，其中行业块 90/90；按 `data/stock_concepts` 的 5382 只股票口径，行业覆盖 5381/5382（99.98%），仅 603778 ST国晟 未落入任一 90 类行业块（iFinD 显示一级行业为「电力设备」，90 类目录无此名，未猜、留空）。上条 73 个行业块/4846 只/12-22 样本 28 只为补前状态，保留作对照。
- 2026-12-23 补后验收：12-22 的 36 只涨停样本行业覆盖 36/36；90 个行业块之间无重复个股；后续 `sector` 兜底可直接用这份 90/90 行业成员表。
- 2026-12-23 全量重抓：原有 73 个行业块与新增 17 个共 90 个行业块全部按当日接口重抓，`fetched_at` 统一为 2026-12-23；其中 88 个走 fuyao `ths-stock-list`，2 个（汽车服务及其他、中药）fuyao 报错，改用同花顺 iFinD 选股补入。重抓后按 `data/stock_concepts` 的 5382 只口径行业覆盖 5382/5382，无未覆盖个股、无重复个股；上条「5381/5382、仅 603778 未覆盖」为补全未重抓时的状态，保留作对照。

## 十、涨停池 turnover / float_mv 补全（2026-12-23 追加）

- 口径：`amount` 取 fuyao `GET /api/a-share/prices/snapshot` 的 `turnover`（元）；`float_mv` 取 fuyao `GET /api/a-share/auction/snapshot?stage=final` 的 `float_market_cap`（元）；`turnover` 按「成交额 ÷ 流通市值 × 100」计算并保留两位小数。取不到留空，不补 0。
- 主备：同花顺能取到的字段优先；同花顺缺失时才用同日东财同代码行的 `hs` / `ltsz` 兜底。东财仅作兜底，不再作为换手率、流通市值的主源。
- 12-22 样本实测（用 12-23 实时快照回放，仅验证取数覆盖，不代表 12-22 历史值）：36/36 均能取到 `amount` 与 `float_mv`，5 只无东财行的 ST（000010、002501、002547、300068、600530）均可补出换手率。
- 切换日验收：看当日 20:00 晚报运行日志与 `data/zt_pool/<date>.json`，四个字段（`sector`、`amount`、`turnover`、`float_mv`）覆盖率分母=当日涨停池只数；任一接口失败看 `payload.errors` 的 `ths snapshot` / `ths float_mv` / `ths industries`，不允许静默留空。
- 生效时点：2026-12-23 晚报起；历史文件不回改。
