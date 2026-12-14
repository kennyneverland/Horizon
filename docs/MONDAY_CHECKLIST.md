# 2026-12-07（周一）首跑验收清单

> **2026-12-13 标注：本文件是 12-07 首跑的验收清单，已完成、不再维护。**
> 现行待验收与待办以 `TODO_2026-12-14.md` 为准（12-14 夜起取代 `TODO_2026-12-13.md` 第一、二节）。
> 保留本文件只为留痕——`HANDOFF_GATE.md`、`ROADMAP_AND_OPS.md` 仍引用它，直接移走会断链。


首个影子记录日、首个真实验证日。十项逐项打勾，任一项不过先查原因，不要叠加改动（通用纪律第 2 条）。

## 十项

| # | 检查项 | 通过标准 |
| --- | --- | --- |
| 1 | 影子记录行数一致 | 日志 `Gate shadow: N codes, M rows` 的 M 等于 `log/gate_shadow.jsonl` 当日新增行数 |
| 2 | tier 分布 | 当日记录里 `unknown` 为 0 |
| 3 | 当日量级 | 几十到几百行；到几千要查 items 数或题材数，不是成员数 |
| 4 | jsonl 入库 | 已回仓库（`.gitignore` 无此项、早报 workflow 随归档提交）；**不再要求「不在跟踪」** |
| 5 | board_theme_map | 三档（strong／partial／weak）都出现，`unmatched` 不再压倒性 |
| 6 | 空值写法 | 缺值写 `null`，不写 `0` |
| 7 | 回验样本落盘 | 当日 focus 有票时 `data/verify/2026-12-07.json` 生成且 rows 数等于 focus 票数；无票时不生成属正常 |
| 8 | verify 日志 | 有票时出现 `verify: 落盘 N 只 -> 路径`；无票时出现 `verify: 0 rows, focus 里没有可回验的票, data/verify/<date>.json 未生成` |
| 9 | 另两行日志 | `from_high:` 与 `fund_note:` 都出现，哪怕都是 0 |
| 10 | 共振块渲染 | 块出现；三条件逐条印出（涨停家数、资金净额、新闻条数）；被资金剔掉的单独列出；新闻侧为空时有明确文字说明 |

## 逐项说明（不过时查什么）

**1. 行数一致**。M 是落盘行数，不是去重票数，两者对不上说明日志和写盘脱节。N 只有个位数 → 查 `metadata['ashare_themes']` 在 enrich 之后是否已被清空。

**2. tier 分布**。`unknown > 0` 说明跑的是旧 30% 参数（定稿是 50% ／ 最多 3 个行业）。

**3. 当日量级**。到万级、三万行说明又走了 `main()` 全池入口，不是题材层。成员上限已锁在 `enricher.py:67` 的 `MEMBER_LIMIT=5`，所以量级异常先看 items 数和题材数。

**4. jsonl 入库（口径已反转，最容易误判）**。最初清单写的是「不在 git 跟踪」，那时为了清理 3 MB 全池基线才加进 `.gitignore`；后来 `b32fab3` 把它改回入库，改由 `daily-summary.yml:152` 的 `paths` 随归档自动提交。所以现在查 `git ls-files log/gate_shadow.jsonl` 应该**有结果**。照旧句去查会得出相反结论。

**5. board_theme_map**。行业层已上线（`data/industry_theme_map.json`），unmatched 应只剩业绩／持仓／区域类（业绩预降、基金重仓、深圳本地等），这类本就不该映射，不是故障。crosswalk 覆盖 360/759（47.4%），其余进 unmatched 属已知缺口。若因无浏览器没产出，在清单上显式写「未验证」，不能留空当作通过。

**6. 空值写法**。东财限流导致取不到的数，ledger 里不能是 0 或空串；晚报侧缺值为 `null`（`post_market.py:1444` 约定）。早报侧 gain10 缺值为空字符串 + `gain10_ok=False`（`price_stage.py:164-171`），属既定降级，不需改。空串、0、null 三种写法在 `--eval` 里落到的组不一样，0 会被当真实数值参与分档。

**7. 回验样本落盘**。rows 数等于当日 `summary["focus"]` 的票数（按 code 去重后），不只是「文件存在」。

**8. verify 日志**。代码里是两套文案：有票 `verify: 落盘 N 只 -> path`（`post_market.py:868`），无票 `verify: 0 rows, focus 里没有可回验的票, data/verify/<date>.json 未生成`（`:850`）。**N=0 时文件本来就不生成**，第 7 项相应放宽。零数据行缺失才是接线问题——`_save_verify_rows` 没被调用。

**9. 另两行日志**。`from_high: 0 只（无面板票）` 与 fund_note 都要出现。fund_note 四种字样分开记：`业绩面板拉取失败`（数据源问题，换源或重试）、`fundamentals 未就绪`（import 挂了，代码问题）、`业绩面板为空`（当天没数据，正常）、`无票命中业绩行`（有面板但没票对上）。

**10. 共振块**。三条件是并列的：涨停家数够、资金流入为正、有新闻支撑，少一条就不进块。所以“块没出现”本身不是故障，要看是不是真的没有题材同时过三条。
12-04 回测已经出现过这种情形：华为概念 5 家涨停但资金 −0.17，被剔掉；芯片 −0.58 也剔掉。这正是块该做的事，不是漏报。但剔掉的必须写在页面上，否则读者会以为没看到这个题材。
新闻侧有一个明确的观察点：**loose 占比**。标题命中原名才算 full，正文命中、别名命中、核心词命中一律 loose。首跑后看这个比例：**超 80% 说明核心词太宽**，要收紧后缀表或加长度阈值；接近 0 则反过来说新闻池里没人用题材原名，匹配形同虚设。
这个比例只能首跑后算，此前所有验证都是内存样本，`data/news_pool` 还没有真实数据。
另一个口径：`write_news_pool` 的 counts 里有 `with_excerpt`，是带正文的条数。它不是修饰数字——`ContentItem` 只有 `content` 字段，且 `extra="forbid"`，没有 description 可退；GDELT 这类源明确置 `content=None`，那些条目的 excerpt 恒为空，匹配只剩标题。所以看 **with_excerpt / pool**：接近 0 说明正文命中这条路等于没开，不是匹配算法的问题。

## 收尾

- [ ] 验收完在本地 `git pull`，确认 `data/news_pool/2026-12-07.json` 与 `data/morning_history/` 已拉到；pull 前先清掉本地未提交的已跟踪改动（CI 是 rebase 后强推 HEAD，`post-market.yml:360-366`）
- [ ] `scripts/version_table.py --check` 一致
- [ ] 数据、功能、文档分三次提交，commit message 写明文件与行号
- [ ] `with_excerpt` / `pool` 比例记下来，接近 0 则正文匹配未生效
- [ ] 共振块的 loose 占比记下数值，作为 12-08 `--eval` 的对照基线
- [ ] 影子记录 36,125 与 pool 36,128 差的 3 条：确认是不是 3 个成员没有六位代码
