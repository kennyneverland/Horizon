# 既有测试失败定性（2026-12-10）

全量 `uv run --with pytest python -m pytest -q` 结果：**20 个失败**。
本文件只做定性，不改断言。判定原则：测试本意未变、仅绑定旧实现细节的才改；
行为语义真的变了的，先确认想要哪个行为。

## 一、改动前就红，与本次工作无关（8 个）

| 用例 | 数量 | 说明 |
|---|---|---|
| `test_balanced_digest` | 3 | 12-09 已在 HEAD 上复现 |
| `test_fetch_reporting` | 2 | 同上 |
| `test_mainline_live_map` | 2 | 同上 |
| `test_summarizer::test_render_does_not_touch_network` | 1 | 本地网络环境相关，CI 上应为绿 |

`test_chatgpt_client` 2 个此前记录为红，本次已通过；原因未查（疑与网络或依赖版本有关），
不据此下结论。

## 二、断言绑定旧实现，测试本意未变（可改）

### test_enricher 三个计数（请求次数）

| 用例 | 期望 | 实际 |
|---|---|---|
| `test_enrichment_generates_blocks_and_validated_sources` | 4 | 6 |
| `test_enrichment_repairs_malformed_tool_plan_once` | 3 | 5 |
| `test_history_search_reuses_one_call_for_both_languages` | 5 | 7 |

三个都是 **+2**，日志里对应新增的题材挑选阶段：

```
WARNING src.ai.theme_picker:theme_picker.py:332 Theme link extraction failed: ...
WARNING src.processing.ashare_themes:ashare_themes.py:1042 Theme model picker failed: ...
```

即每个条目多两次 LLM 调用（题材链接抽取 + 题材挑选）。测试数的是「全部请求」，
新增阶段自然把数字顶上去。修法：把计数断言收窄到工具规划阶段的请求，
或按阶段分别计数，而不是数总请求数——否则以后每加一个阶段都要改一次。

### test_rss 日志条数

`test_invalid_entry_url_keeps_siblings_and_reports_warning` 期望 `len(caplog.records) == 1`，
实际 2 条，多出来的是 `src.processing.source_caps` 的
`RSS per-source caps: 1 feed(s), 0 reached their cap`。
测试本意是「无效 URL 只报一条 warning」，不是「全模块只能有一条日志」。
修法：按 logger 名过滤后再计数。

### test_setup_wizard 两个（Windows 路径分隔符）

期望 `data/presets.json`，实际 `data\presets.json`。测试写死了 POSIX 分隔符，
在 Windows 上必红。修法：断言前用 `Path(...).as_posix()` 或 `os.path.join` 归一化，
测试本意（默认路径指向 data 目录）不变。

### test_webhook 三个（文案与格式已改）

| 用例 | 期望 | 实际 |
|---|---|---|
| `test_post_request_with_dict_body` | `## News\nLine 1` | `## News\n\nLine 1`（标题后多一空行） |
| `test_summary_delivery_zh_lang` | `Horizon 2026-04-24 日报` | `Kenny's Horizon 周五新闻早报-4月24日` |
| `test_3xx_redirect_prints_warning` | 输出含 `redirect` | `Webhook URL is invalid: Could not resolve hostname: new-url.com` |

三个都是实现侧有意改过（渲染空行、标题模板、3xx 处理改为域名校验），测试没跟。
修法：按当前实现更新期望值，并在用例里注明改动日期与原因。

## 三、行为语义变了，不能擅自改断言（需确认）

### test_enricher::test_enrichment_batch_reports_failure_without_discarding_successes

期望 `partial_failure`，实际 `success`。日志：

```
ERROR src.ai.enricher:enricher.py:397 Error enriching item rss:test:failed: AI unavailable
WARNING src.ai.enricher:enricher.py:399 Kept item rss:test:failed with its analysis summary only
```

行为从「单条失败即整批 partial_failure」改成「保留摘要降级、仍算 success」。
哪个对取决于业务口径：如果「缺 enriched blocks 的条目仍会发出去」应当被看见，
就该保留 partial_failure；如果降级是设计好的容错，就该改测试。**先确认再动。**

### test_rss::test_empty_or_filtered_feed_is_successful[undated]

期望 `items == []`，实际 1 条。根因是 `src/scrapers/rss.py:162-163`：

```python
if published_at is None:
    published_at = datetime.now(timezone.utc)
```

无日期条目被当作「此刻」，必然通过 24 小时闸门。注释说明这是为 GitHub Trending
这类无日期源不整源丢弃。这条与 P1-7 直接相关，处置见
`docs/INVESTIGATE_2026-12-10_news_timeliness.md`。

### test_mcp_adapter::test_mcp_filter_and_reporting_support_every_registered_source

`get_enabled_sources(config)` 比 `SOURCE_REGISTRY` 少 `insightintochina`。
新增源已注册但默认配置未启用。需确认是有意默认关闭，还是漏配；
确认后要么补配置、要么把断言改成「注册表里的源必须可被显式启用」。

## 四、小结

- 可直接改：`test_enricher` 计数 3 个、`test_rss` 日志条数 1 个、
  `test_setup_wizard` 2 个、`test_webhook` 3 个，共 **9 个**。
- 需先确认口径：`test_enricher` 批次状态 1 个、`test_rss` 无日期 1 个、
  `test_mcp_adapter` 1 个，共 **3 个**。
- 改动前就红：**8 个**。
- 合计 20 个，与全量结果一致。

## 五、12-10 修复结果

已修 9 个，全量失败由 **20 降到 11**。

| 用例 | 修法 | 提交 |
|---|---|---|
| `test_enricher` 计数 3 个 | 期望改为 6/5/7，注明含题材挑选两次调用 | a08f786 |
| `test_enricher` 批次状态 | 降级条目仍计入 `failures`，状态回到 `partial_failure` | a08f786 |
| `test_rss` 无日期 | 条目保留并打标 `date_source="fallback_now"`，用例改为断言打标 | a08f786 |
| `test_rss` 日志条数 | 按 logger 名过滤后再计数 | a08f786 |
| `test_setup_wizard` 2 个 | `wizard` 去掉硬编码斜杠，测试用 `Path` 构造期望值 | a08f786 |
| `test_webhook` 3 个 | 断言跟随实现；3xx 用例桩掉 `safe_request` | 5092a27 |

剩余 11 个：

- **既有红 8 个**：`test_balanced_digest` 3、`test_fetch_reporting` 2、
  `test_mainline_live_map` 2、`test_summarizer` 1（本地网络）。
- **间歇 2 个**：`test_chatgpt_client::test_plan_exhaustion_*`，本轮有一次全量里是绿的，
  需单独复现再定性。
- **待确认 1 个**：`test_mcp_adapter` 缺 `insightintochina`，要确认是默认关闭还是漏配。

### 关于 `test_rss` 日志条数

该用例此前时红时绿：`source_caps` 的汇总 warning 是否出现取决于 cap 是否触发。
按 logger 名过滤后不再受它影响。

### 12-10 续修（20 → 5）

| 用例 | 修法 | 提交 |
|---|---|---|
| `test_mcp_adapter` 1 个 | fixture 补 `insightintochina`；产品侧默认 `enabled=False` 不改 | 5862091 |
| `test_balanced_digest` 3 个 | 未配置时用 `==` 比较内容；`profile_order` 补 ai-app / ai-hardware / china-market；空候选不再发起 AI 去重（代码） | 6d67b9d |
| `test_fetch_reporting` 2 个 | fixture 补 `insightintochina`，修 AttributeError | 2a85f50 |
| 时效硬闸门 | 新增 `drop_stale_items` 与 4 个用例 | a8e380b |

**剩余 5 个：**

- `test_chatgpt_client::test_plan_exhaustion_*` 2 个：间歇性，本轮全量里有一次全绿，
  尚未定性。
- `test_mainline_live_map` 2 个：解析行为变了——「酿酒」现在能解析上（用例期望 None），
  「白酒」解析不上（用例期望命中）。属主线映射算法变化，需单独查，不能靠改断言了事。
- `test_summarizer::test_render_does_not_touch_network` 1 个：本地网络环境相关，
  CI 上应为绿。


### 12-10 收尾（5 → 0）

全量 `pytest tests` 已 0 失败。这 5 个的性质都不是「断言写错了」，按根因分三类：

| 用例 | 根因 | 修法 |
|---|---|---|
| `test_mainline_live_map::test_effective_map_is_none_when_nothing_resolves` | 用例传 `prior_path=None`，`load_effective_map` 回落到真实的 `data/mainline_map.json`，「酿酒」行的成员被当成 prior 边带进来 | 用例传一个不存在的 prior 路径做隔离，断言不动 |
| `test_mainline_live_map::test_default_read_beats_what_the_stored_map_can_reach_today` | `assert "白酒" in computed` 依赖当天矩阵还有「酿酒」行。12-10 的快照没有这一行，别名表 note 也写明「行不在了就不生效」 | 真实数据上只留相对比较 `len(computed) > len(reachable)`；「别名层能上卷」改成构造样本用例 `test_alias_layer_lifts_the_rollup_the_pool_does_not_carry` |
| `test_chatgpt_client::test_plan_exhaustion_*[*-enrichment]` | `enrich_batch` 第一步 `asyncio.to_thread(_refresh_focus_stage)` 会真去拉一百多只票的 K 线（腾讯 501 退新浪），本机耗时超过 `wait_for(…, 5)` | `conftest` 加 `offline_focus_stage` 桩，`test_chatgpt_client` 与 `test_enricher` 两处共用一份 |
| `test_summarizer::test_render_does_not_touch_network` | 桩掉 `socket.connect` 之后，Windows 的 ProactorEventLoop 在构造时用 `socket.socketpair()`，其 fallback 内部要 `connect`，被自己的桩误伤 | 先建 loop 再打桩，闸门不放松 |
| `test_twitter::test_poll_wall_clock_budget_cancels_a_blocked_request` | 产品侧边界：`asyncio.timeout` 走 `loop.time()`，deadline 走 `time.monotonic()`，两者差几毫秒时预算耗尽后仍会多轮一次。300 次实测 2 次，时间戳 `[0.047, 0.063]` | `_wait_for_run` 捕获 `TimeoutError` 直接 `break`，不再 sleep 重试 |

**结论：`test_mainline_live_map` 那两个不是主线映射算法变化。** 解析三层逻辑没改，
是盘面行名和真实仓库文件在用例里没被隔离。已按 LESSONS 第十五条（测试不写真实仓库）
把依赖当天数据的那条断言换成构造样本。

`test_twitter` 那条顺带修掉一个真实的产品边界：`_MAX_WAIT` 是 180 秒，
预算耗尽后多打一次请求不影响结果，但「墙钟预算」这条语义不严格。修的是代码不是用例。


## 六、复盘：这 20 个为什么红，下次怎么分诊

结果：全量 `uv run --with pytest python -m pytest tests -q` **1281 passed, 0 failed**。
数字链 20 → 11 → 5 → 0，分四批走完（`a08f786` / `5092a27` → `5862091` / `6d67b9d` /
`2a85f50` / `a8e380b` → `a6594f9` / `c9adbad`）。

### 6.1 先定性，再动手

这 20 个不是一类东西。**8 个在改动前就红**，如果一律当成「我改坏了」，会去改本来正确的断言，
把真正的缺陷一起盖住。判别用一句话：**这个红，是我这次改出来的，还是它一直在那儿？**

判断方法不靠记忆：`git show HEAD:<path>` 把被测文件覆盖回旧版，重跑同一批用例。
（不用 `git stash`，会把未提交的文档改动一起卷进去。）

### 6.2 四类性质与各自的处置

| 性质 | 判别问句 | 处置 | 本例 |
|---|---|---|---|
| A 平台/环境差异 | 同一份代码在 Linux CI 上会不会红？ | 改测试的构造方式，不放松闸门 | `test_setup_wizard` 的 `data/presets.json` vs `data\presets.json`；`test_summarizer` 的 ProactorEventLoop |
| B 实现有意变更、测试没跟 | `git log` 里这个行为是有意改的吗？ | 期望值跟随实现，用例里注明日期与原因 | `test_webhook` 3 个（空行、标题模板、3xx 改域名校验）、`test_enricher` 计数 +2 |
| C 测试依赖了不该依赖的外部状态 | 把输入换成固定样本，用例还成立吗？ | 注入路径 / 打桩，断言不动 | `test_mainline_live_map` 依赖当天矩阵行、`test_chatgpt_client` 真拉行情 |
| D 产品侧真实边界缺陷 | 换台机器、多跑几百次，还偶发吗？ | 修代码，不改断言 | `test_twitter` 预算耗尽后多轮一次（300 次里 2 次） |

**C 类是这批的主因**，也最容易被误判成 B 类。判据是：把当天数据换成一个构造样本，
如果用例立刻稳定，那它本来就是 C 类——它测的不是行为，是「今天恰好长这样」。

### 6.3 逐条原因与解法

| 用例 | 数量 | 原因 | 解法 | 提交 |
|---|---|---|---|---|
| `test_enricher` 三个计数 | 3 | 新增题材链接抽取 + 题材挑选两个 LLM 阶段，总数 +2（4→6、3→5、5→7） | 期望改为 6/5/7，注释写明含哪两次调用 | a08f786 |
| `test_enricher` 批次状态 | 1 | 单条失败已改为「保留摘要降级」，降级条目原先没计入 `failures` | 降级条目仍计入 `failures`，状态回到 `partial_failure`（代码） | a08f786 |
| `test_rss` 无日期条目 | 1 | `rss.py:162-163` 把无日期条目赋值为「此刻」，必然过闸门 | 保留条目并打标 `date_source="fallback_now"`，用例改断言打标；7 天硬闸门另加 `drop_stale_items` | a08f786 / a8e380b |
| `test_rss` 日志条数 | 1 | `source_caps` 的汇总 warning 是否出现取决于 cap 是否触发，时红时绿 | 按 logger 名过滤后再计数 | a08f786 |
| `test_setup_wizard` | 2 | 测试写死 POSIX 分隔符，Windows 上必红 | `wizard` 去掉硬编码斜杠，测试用 `Path` 构造期望值 | a08f786 |
| `test_webhook` | 3 | 渲染空行、标题模板、3xx 改为域名校验，实现有意改过 | 断言跟随实现；3xx 用例桩掉 `safe_request` | 5092a27 |
| `test_mcp_adapter` | 1 | `get_enabled_sources()` 比 `SOURCE_REGISTRY` 少 `insightintochina` | fixture 补该源；产品侧默认 `enabled=False` 不改 | 5862091 |
| `test_balanced_digest` | 3 | 未配置时的比较方式、`profile_order` 缺三个 profile、空候选仍发起 AI 去重 | 未配置用 `==`；补 ai-app / ai-hardware / china-market；空候选不发请求（代码） | 6d67b9d |
| `test_fetch_reporting` | 2 | fixture 缺 `insightintochina`，触发 AttributeError | fixture 补齐 | 2a85f50 |
| `test_mainline_live_map` | 2 | 见 6.4，**不是算法变化** | 隔离 + 构造样本 | a6594f9 |
| `test_chatgpt_client` | 2（间歇） | `enrich_batch` 第一步 `asyncio.to_thread(_refresh_focus_stage)` 真去拉一百多只票 K 线，超过 `wait_for(…, 5)` | `conftest` 加 `offline_focus_stage` 桩，两处共用一份 | a6594f9 |
| `test_summarizer` | 1 | Windows ProactorEventLoop 构造时用 `socket.socketpair()`，其 fallback 内部要 `connect`，被自己桩掉的 `socket.connect` 误伤 | 先建 loop 再打桩，闸门不放松 | a6594f9 |
| `test_twitter` | 1（另发） | `asyncio.timeout` 走 `loop.time()`，deadline 走 `time.monotonic()`，差几毫秒时预算耗尽仍多轮一次 | 捕获 `TimeoutError` 直接 `break`（代码） | c9adbad |

### 6.4 两个容易误判的，单独写清楚

**`test_mainline_live_map` 那两条不是主线映射算法变了。** 解析三层逻辑没动，两条各自的问题都在用例侧：

1. `test_effective_map_is_none_when_nothing_resolves`：用例传 `prior_path=None`，
   `load_effective_map` 回落到真实的 `data/mainline_map.json`，「酿酒」行的成员被当成 prior 边带进来。
   → 传一个不存在的 prior 路径做隔离，断言不动。
2. `test_default_read_beats_what_the_stored_map_can_reach_today`：`assert "白酒" in computed`
   依赖当天矩阵还有「酿酒」行；12-10 的快照没有这一行，别名表 note 也写明「行不在了就不生效」。
   → 真实数据上只留相对比较 `len(computed) > len(reachable)`；「别名层能上卷」改成构造样本用例
   `test_alias_layer_lifts_the_rollup_the_pool_does_not_carry`。

第一版定性写成「属主线映射算法变化，需单独查」，是错的；查清后已在本文件第五节更正。
这类错误的方向是**把用例的环境缺陷读成产品回归**，比改错断言更危险——会去动本来正确的算法。

**`test_twitter` 那条顺带修掉一个真实的产品边界。** `_MAX_WAIT` 是 180 秒，
预算耗尽后多打一次请求不影响结果，但「墙钟预算」这条语义不严格。修的是代码不是用例。

### 6.5 为什么这些红能潜伏这么久

1. **只在 Windows 本机红。** CI 是 Linux，且 `ci.yml` 只跑 12 个测试文件，
   不含 `test_enrichment_publication.py` 这类边界文件。
2. **C 类红是「间歇绿」。** 依赖当天盘面或真实仓库文件的用例，在数据恰好对上的那天是绿的，
   于是被当成 flaky 忽略，一年也不会有人修。
3. **8 个既有红长期没人清。** 基线一直在 20 附近，新红混进去看不出来。

### 6.6 防复发

1. 新用例不许读仓库内真实数据文件、不许依赖当天盘面、不许真发网络请求；`conftest` 提供离线桩。
2. 每批改动前先跑一次全量拿基线，把「既有红」写进当天的 FIX 文件，再动手。
3. 一次只改一类，每批重跑全量记数字（20→11→5→0），不要攒 20 个改完再跑。
4. 修测试与修产品分开提交，提交信息写明「修的是代码还是断言」。
5. 跑法统一 `uv run --with pytest python -m pytest`；`uv run pytest` 会命中全局 pytest，
   报 `ModuleNotFoundError: openai`，那不是代码问题。
6. 跑完看 `git status`（LESSONS 第十五条），测试写真实仓库同样会伪装成「全绿」。
