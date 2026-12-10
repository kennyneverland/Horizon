# 新闻时效三条查证（P1-6 / P1-7 / P1-8，2026-12-10）

## 结论先说

**抓取层没有 7 天闸门，实际是 24 小时窗口**；代码里也不存在 7 天口径。
AUDIT 里「事件日期超 7 天不入当日要闻」是**期望规则，尚未实现**。

## 查点 1：`published_at` 是否取错字段

`src/scrapers/rss.py:_parse_date` 的取用顺序是 `published` → `updated` → `created`。

- 有 `published` 时正确。
- **没有 `published` 时退到 `updated`**。`updated` 常是条目最后修改时间或 feed 重新生成时间，
  会把老稿洗成新稿。这是隐患，本轮没有拿到可复现样本，未下结论。

## 查点 2：有没有「无日期默认当天」

有，实锤。`src/scrapers/rss.py:162-163`：

```python
if published_at is None:
    published_at = datetime.now(timezone.utc)
```

上下文注释写明是为 GitHub Trending 这类无日期源不整源丢弃：

```
# Some feeds (e.g. GitHub Trending) publish entries without any
# date field. Treat those as fresh instead of silently dropping
# every item from the feed.
```

后果：任何日期解析失败的条目都变成「此刻」，必然通过 24 小时闸门，
且下游拿不到「这条日期是猜的」这个信息。测试
`test_empty_or_filtered_feed_is_successful[undated]` 期望 `items == []`，
就是这条行为变更留下的红。

## 查点 3：7 天闸门在哪层

- **抓取层**：`orchestrator._determine_time_window()` 取
  `config.collection.time_window_hours`，CLI 传 `--hours 24`。各 scraper 在 fetch 内部按
  `published_at < since` 过滤。没有 7 天。
- **RSS 例外**：`EXTENDED_WINDOW_HOURS` 只对三个源额外放宽——Semianalysis 48 小时、
  Fabricated Knowledge 72 小时、More Than Moore 72 小时。
- **news_pool**：只有 `write_news_pool` 和 `prune_news_pool`，**没有读取入口**，
  `KEEP_DAYS = 14` 只是留档天数，不参与当日取数。所以「滞后 14 天」与它无关。
- 代码中搜不到 7 天/168 小时口径，渲染层也没有单独的时效过滤。

## 待确认的处置方案

1. **保留 24 小时抓取闸门不动**，不加 7 天抓取窗口。
2. **无日期条目不丢，但要打标**：`metadata` 记 `date_missing=True`，
   `updated` 兜底时记 `date_source="updated"`。理由是直接丢弃会让 GitHub Trending
   这类源整源空掉，而打标能让下游区分「真新」和「日期是猜的」。
3. **渲染层加硬闸门**：按 AUDIT 的验收，超 7 天不进当日要闻；被 fallback 的条目
   强制标注日期未知，不参与时效排序。
4. 第 2 条改代码与测试，第 3 条改渲染规则，二者与 P0 内容侧分开提交。

## 处置落地（2026-12-10）

- **第 2 条已实现**：无日期条目不丢，`metadata["date_source"]="fallback_now"`（`a08f786`）。
- **第 3 条前半已实现**：`drop_stale_items()` 在 fetch 之后、跨源合并之前丢弃超 7 天条目
  （`a8e380b`，配 4 个用例：超期丢弃、无日期保留、边界日、naive datetime）。
- **第 3 条后半已实现**：渲染层对 `date_source="fallback_now"` 的条目把日期位写成
  「日期未知」/「date unknown」，不再印出抓取时刻冒充发布时间（`src/ai/summarizer.py`，
  两个用例锁住：打标条目必须标注、正常条目不得出现该标注）。
- **仍未做**：`updated` 当发布时间的洗新。要挡住得跟踪条目首次出现时间，
  成本高，先记在这里。

## 还没查清的

- Neuralink（14 天）、VinFast（9 天）、F5（6 天）具体从哪个源、哪个日期字段进来的，
  现有 `docs/_posts` 只剩 12-09 一篇且不含这些词，无法回溯样本。
  要定位需保留一份当日原始抓取结果（含 source 与 published_at），建议下次运行时留档。
