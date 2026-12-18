# 外部数据源清单

除连板网（lianban.net，单独维护）以外，Horizon 早晚报用到的所有外部接口。

用途：定期核对。接口挂了不会报错，只会默默降级成旧值或空值，所以每个源都要能单独验。

**核对方式统一为**：跑一次对应函数，看返回值非空且数值在合理区间；不要只看日志里没报错。

---

## 一、个股日线与行情（价格类，口径最敏感）

| 用途 | 源 | 接口 | 代码 | 口径 |
| --- | --- | --- | --- | --- |
| 60 日涨幅主源 | 腾讯 | `web.ifzq.gtimg.cn/appstock/app/fqkline/get` | `src/processing/price_stage.py` `_fetch_closes_tencent` | **前复权 qfq** |
| 兜底 1 | 东财 | `push2his.eastmoney.com/api/qt/stock/kline/get` | 同上 `_fetch_closes_em` | **后复权**（fqt=1 实际返回后复权，已确认） |
| 兜底 2 | 新浪 | `money.finance.sina.com.cn/quotes_service/api/json_v2.php` | 同上 `_fetch_closes_sina` | **不复权** |
| 实时行情 | 腾讯 | `qt.gtimg.cn/q=` | `scripts/post_market.py`、`scripts/verify_watchlist.py` | 现价 |
| 实时行情 | 东财 | `push2.eastmoney.com/api/qt/ulist.np/get` | `scripts/lianban_extra.py`、`scripts/renqi.py` | 现价 |
| 实时行情 | 新浪 | `hq.sinajs.cn/list=` | `scripts/morning_eval.py`、`src/processing/overnight.py` | 现价 |

**降级链**（`_fetch_closes`）：腾讯 → 东财 → 新浪。后两级命中时 `logger.warning` 会打一行，搜 `fell back to` 就能知道哪只票换了口径。

**2026-12-07 事故**：主源原为东财 `fqt=1`，实测是后复权，整列 60 日涨幅系统性偏低 0.5–3.5pct。古井贡酒前复权 +15.94%、后复权 +12.44%、晚报曾报 +12.4%。已换腾讯。

**定期核对**：

```
python -c "from src.processing import price_stage as p; print(p.stage('000596'))"
```

拿古井贡酒做基准：前复权 60 日涨幅应在 +15% 上下（2026-12-07 基准）。若变成 +12% 左右，说明主源又退回了后复权。

---

## 二、涨停与板块（题材统计的底料）

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| 涨停池（封板口径） | 东财 | `push2ex.eastmoney.com/getTopicZTPool` | `src/processing/opening.py`、`session.py` |
| 炸板池 | 东财 | `push2ex.eastmoney.com/getTopicZBPool` | `src/processing/opening.py` |
| 涨停板块（带涨停家数） | 同花顺 | `data.10jqka.com.cn/dataapi/limit_up/block_top` | `scripts/post_market.py` |
| 涨停池 | 同花顺 | `data.10jqka.com.cn/dataapi/limit_up/limit_up_pool` | `src/processing/opening.py` |
| 炸板池 | 同花顺 | `data.10jqka.com.cn/dataapi/limit_up/open_limit_pool` | 同上 |
| 行业分类 | 同花顺 | `q.10jqka.com.cn/thshy/` | 同上 |
| 行业分类 | 新浪 | `vip.stock.finance.sina.com.cn/q/view/newSinaHy.php` | `scripts/fetch_ind_sina.py` |
| 板块行情 | 东财 | `push2.eastmoney.com/api/qt/clist/get` | `src/processing/eastmoney.py` |

**2026-12-07 实测**：`block_top` 返回空（只有 `status_code`/`status_msg`），已降级到 `limit_up_pool` 等。核对时若需涨停板块家数，直接看 `data/zt_pool/{date}.json` 的 `sector` 字段统计。

**定期核对**：

```
python -c "import json;d=json.load(open('data/zt_pool/2026-12-07.json'));print(len(d['rows']))"
```

应为 51（封板口径）。与连板网矩阵首行「当日涨停」一致。

---

## 三、板块资金流（主线强度用）

| 用途 | 源 | 接口 | 代码 | 口径 |
| --- | --- | --- | --- | --- |
| 概念板块资金流（387 个） | 同花顺 | `data.10jqka.com.cn/funds/gnzjl/field/tradezdf/order/desc/page/{n}/` | `scripts/post_market.py` `_ths_block_all('gnzjl')` | 概念指数 |
| 行业板块资金流（90 个） | 同花顺 | `data.10jqka.com.cn/funds/hyzjl/...` | 同上 `_ths_block_all('hyzjl')` | 行业指数 |
| 板块资金流（兜底） | 东财 | `push2.eastmoney.com/api/qt/clist/get` | `src/processing/eastmoney.py` `concept_flow` | 概念 |

两个同花顺页都是 HTML 表格，`_parse_ths_block_rows` 解析，GBK 编码。各 9 页 / 3 页。

注意：`post_market.py` 在 `scripts/` 下且不是包，导入要先 `sys.path.insert(0, 'scripts')`。

**2026-12-07 实测**：`gnzjl` 387 个、`hyzjl` 90 个，2 页 0.4s。

**定期核对**：

```
python -c "import sys; sys.path.insert(0,'scripts'); import post_market as p; 
print(len(p._ths_block_all('gnzjl') or []), len(p._ths_block_all('hyzjl') or []))"
```

应在 387 与 90 上下。掉到 0 说明页面改版或风控。

---

## 四、题材与概念归属

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| 个股概念（F10） | 同花顺 | `basic.10jqka.com.cn/{code}/concept.html` | `src/processing/member_profile.py` |
| 个股概念（F10 接口） | 同花顺 | `basic.10jqka.com.cn/fuyao/f10_stock_index/concept/v1/` | 同上 |
| 个股概念（全量） | 同花顺 | `basic.10jqka.com.cn` | `scripts/stock_concepts.py` |
| 主营业务构成 | 东财 | `emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code=` | `scripts/fetch_member_profiles.py`、`member_profile.py` |
| 核心题材 | 东财 | `emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax?code=` | `src/processing/concept_source.py` |
| 代码搜索 | 东财 | `searchapi.eastmoney.com/api/suggest/get` | `scripts/build_theme_pool.py` |
| 行业分类 | 东财 | `datacenter.eastmoney.com/api/data/v1/get` | `scripts/fetch_industry_em.py` |

概念归属落盘：`data/concept_cache.json`（code → {name, themes}，528 只）、
`data/stock_concepts.json.gz.b64*`（1411 只，zlib + b64，**分四片**，必须按顺序拼完再解）。

**定期核对**：

```
python -c "import json;print(len(json.load(open('data/concept_cache.json'))))"
```

---

## 五、人气与情绪

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| 人气榜（同花顺） | 同花顺 | `dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock` | `scripts/renqi.py` |
| 人气榜（东财） | 东财 | `emappdata.eastmoney.com/stockrank/getAllCurrentList` | 同上 |
| 股吧 | 东财 | `guba.eastmoney.com` | 同上 |

人气榜排序规则：先按同时上榜的来源数，再按平均名次。

---

## 六、新闻与快讯

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| 7×24 快讯（今日催化） | 新浪 | `zhibo.sina.com.cn/api/zhibo/feed` | `scripts/catalysts.py` |
| 财经资讯 | 新浪 | `finance.sina.com.cn` | `scripts/lianban_extra.py`、`overnight.py` |

新闻落盘口径：保存抓取原始内容，不让模型介入；候选池保留全量以便共振回查能查到低分新闻；保留期 14 自然日。

---

## 七、外盘与海外指数

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| 美股／指数 | 雅虎 | `query1.finance.yahoo.com/v8/finance/chart/` | `scripts/lianban_extra.py` |
| 亚洲开盘 | 新浪 | `finance.sina.com.cn`、`hq.sinajs.cn` | `src/processing/asia_open.py` |
| 台股 | 台湾证交所 | `mis.twse.com.tw/stock/api/getStockInfo.jsp` | `src/processing/asia_open.py` |
| A50 期指收盘 | 新浪 | `stock2.finance.sina.com.cn/futures/api/jsonp.php/.../GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=CHA50CFD` | `src/processing/overnight.py` |


**A50 取日 K 不取实时报价**：新浪实时报价（`hf_CHA50CFD`）只给现价和昨收，不给涨跌幅；
而早报 09:45 跑时 A50 日盘已开，现价是当天的价。日 K 最后一根是当天进行中的交易日，
它的前一根才是昨夜 05:15 定稿的收盘，涨跌幅就用最后两根算。
2026-12-08 实测：12-07 收 12660、12-04 收 12734，-0.5811%，与实时报价里的“昨收”一致。

**2026-12-07 晚报**：隔夜美股道 −0.77%、标普 −1.47%、纳指 −2.37%，与新华社 12-04 收盘一致。

---

## 八、调度与推送

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| CI 触发 | GitHub API | `api.github.com` | `scripts/dispatch_guard.py` |
| 微信推送 | Server 酱 | `sctapi.ftqq.com/{sendkey}.send` | `scripts/long_image.py` |
| 企业微信 | 微信 ilink | `ilinkai.weixin.qq.com` | `src/services/wechat.py` |

微信推送支持多位收件人：`HORIZON_WEBHOOK_URL` 用英文逗号或换行分隔多条完整推送地址，一条一个收件人；`data/webhook_banners.json` 的 `banners` 按位置对应，空字符串表示该收件人无问候语。早报文字、晚报卡片、长图三条链路共用同一份名单与同一个顺序。该变量存的是完整地址而非 sendkey，且 Secret 保存后不可读回，更新时必须整串重填。

---

## 九、AI 模型端点

| 用途 | 源 | 接口 | 代码 |
| --- | --- | --- | --- |
| 主模型 | 火山方舟 | `ark.cn-beijing.volces.com/api/v3` | `src/models.py` |
| 备选 | MiniMax | `api.minimax.io/v1` | 同上 |
| 备选 | DeepSeek | `api.deepseek.com` | 同上 |
| 备选 | 阿里百炼 | `dashscope.aliyuncs.com/compatible-mode/v1` | 同上 |
| 本地 | Ollama | `localhost:11434/v1` | 同上 |
| 检索工具 | Tavily | `api.tavily.com/search` | `src/processing/tools.py` |

---

## 十、已发现但未使用

以下域名在代码里出现，但不属于 A 股早晚报链路，核对时不必管：

- `src/scrapers/` 下的一批国际新闻源（reddit、telegram、hackernews、gdelt、google news、twitter、ossinsight 等）——这些是 Horizon 原始项目（AI 资讯聚合）的遗留，早晚报不读
- `tests/` 下的全部 `example.com` 类地址——测试桩

---

## 附：本轮新增的两个源

**腾讯前复权日线**（`price_stage` 主源）：

```
https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sz000596,day,,,70,qfq
```

返回 `data.{symbol}.qfqday`，每行 `[日期, 开, 收, 高, 低, 量]`，取第 3 列（下标 2）。

**同花顺行业资金流**（`hyzjl`）：

```
https://data.10jqka.com.cn/funds/hyzjl/field/tradezdf/order/desc/page/1/
```

GBK 编码 HTML 表格，90 个行业，2 页。用于把「食品饮料」「零售」这类行业名题材映射到有涨跌幅的行业指数。

---

## 附：2026-12-18 新增/变更源

**大盘成交额（2026-12-18 晚报起）**：

- 主源：同花顺指数日线（`thsdk.klines`，沪深两市不含北交所）。
- 兜底：东财 `push2his` 指数日线（`f57` 成交额）。
- 两级都失败：保留连板网原值；口径为上证指数 + 深证成指，不含北交所。
- 实现：`src/processing/turnover.py`；12-18 验收值 `turnover_yi=13466.43`、`turnover_source=ths`。

**领涨股涨幅兜底（2026-12-18 晚补）**：

- 同花顺 `ths_quotes` 为主；东财 `push2.eastmoney.com/api/qt/ulist.np/get`（`f12,f3` 批量）兜底；腾讯 `qt.gtimg.cn` 末级兜底。
- 只补领涨股一只，不拉完整成分涨幅；逐级记录 `leader_pct_source` / `leader_pct_fallback_errors`，全部失败写 `leader_pct_error` 并进 `payload.errors`。


## 附：接口降级与容量统计文档（2026-12-18 夜）

- 接口降级与踩坑处理：`docs/API_FALLBACKS.md`（thsdk 版本号/认证、东财/腾讯/新浪兜底、板块资金流三层、落盘留痕）。
- 落盘保存内容与容量统计：`docs/DATA_SIZE.md`（2026-12-18 基线：仓库 293.7 MB、`data/` 31.2 MB）。
