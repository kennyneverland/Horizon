# Horizon 进度台账

最后更新：2026-12-06。本文件用于跨会话交接，避免重复返工；每条均对应仓库内可核对的提交。

## 0. 口径更正（2026-12-05）

**旧设定作废**：「早报议题独立于昨日晚报主线」。

**新设定**：晚报与早报要互相正确反哺。晚报推荐的「主线／蓄势／活跃」题材与个股，早报必须**点名核验「今天还成不成立」**，用当天新闻给结论，替读者省掉在 33 条里自己翻的功夫；同时必须设约束，防止早报新闻变成晚报推荐的复述与自洽。

## 1. 反哺的六条硬约束

| 编号 | 约束 | 防的是什么 |
|---|---|---|
| C1 | 核验只引当天新闻原文，不得引晚报结论句；新闻发布时间须晚于晚报；与晚报正文引用过的 URL／标题重合度 > 0.8 视为转述 | 自洽：拿晚报自己的话证明晚报对 |
| C2 | 三态优先级固定 adverse > new > none，一条反向证据即否决「成立」 | 只挑好消息 |
| C3 | 每条核验必须给「成立／转弱／待观察」+ 一条推翻条件 | 复述：只会重复看好，写不出推翻条件 |
| C4 | 核验为独立块，不占 33 条名额；条数不超过三档题材总数，不与正常选题混排 | 整个早报被核验占满 |
| C5 | 晚报推的票只写「新增催化／新增风险」一句，不重述晚报推荐理由 | 换句话说的复述 |
| C6 | 核验引用的新闻若与晚报引用的是同一批，直接判「今日新闻中性」 | 自洽循环 |

## 2. 早报 · 已完成（11-25～12-05）

| 主题 | 落点 | 提交 |
|---|---|---|
| 休市三态与原因表 | market_calendar.py 新建 + next_day.py | 2012bff f37b233 14326df |
| 不开市不印「今日建议关注题材」，题材块标来源日期 | next_day.py | cabf2da 316540c |
| 个股排序：gain10 排序键 → 每行排序 → 四档权重 → 主线命中闸门 | price_stage.py focus_history.py | f48d027 d730327 990f86c dc070a7 |
| 十日发酵窗口、题材与个股按发酵强度排序 | focus_history.py enricher.py | 73cdcc3 5c7e9e0 |
| 监管点名 10 日内剔除、四档个股池重构 | focus_history.py | 8917165 d8e2075 |
| 成员上限统一 5 只，无成员题材不挂出 | next_day.py | 6c34b38 |
| 同主体最多 2 条 | digest_rules.py cap_by_subject | 240231c |
| evidence／tradability 字段、证据强度判定、开盘异动推 09:50 | digest_rules.py | 9b0464a |
| 版式收紧：题材行单一分隔、开头三组拆行、目录去 /10 | 渲染层 | 9e84d0b |
| 晚报题材三态回验（增量／无新消息／反向），复用候选新闻不新增抓取 | theme_verify.py 新建 + next_day.py:385 | 7e7fc50 26971dd 8d0bf34 |
| 早报落盘「新闻→题材→个股」清单，次日回填命中率 | next_day + data/history | 34bfd9c |
| 同题材合并、亚太外盘补雅虎第三级兜底 | summarizer.py | 3954f70 |
| 早报长图补中文字体 | CI | f5aa974 5548cd5 |
| price_stage.py 共享模块，早报晚报同一份 60 日位置 | 新建 | 212a434 |
| 传导闸门补英文环节与桥词 | conduction.py | 22b6ede d447bd7 |

## 3. 早报 · 待优化

| 项 | 状态 | 依据 |
|---|---|---|
| data/theme_verify/ 首份样本 | 零样本，目录不存在 | 等周一 12-07 自然出报 |
| 三态验收判据 | 未跑过：new 占比过高＝增量判定太松；adverse 恒为 0＝词表没生效 | 需两周样本 |
| 定向条目封顶 2 条 | 已搁置 | 早报无定向条目通道，grep「定向」零命中 |
| 选题 33 条上限／24 小时窗口 | 既定要求，本轮未改未验 | — |
| 「昨日主线今日核验」块 | 已做：render_verify_block 四列（题材／三态／结论／证据来源），接在坐标块后 | 2026-12-05 实测输出 |
| name→code 兜底 | 已做：resolve_codes 用东财搜索按名字反查，27 条全部补回，剩 0 条 | 2026-12-05 实测 pool.json |
| 题材池覆盖 | 已核：759 个题材、36125 成员；members 与 total 全部一致（27 条未解析已按名字反查补回） | 2026-12-05 实测 pool.json |

## 4. 晚报 · 已完成（11-25～12-05）

| 主题 | 提交 |
|---|---|
| 明日风险一节，正文数字先过校验 | a39a7d0 27bfee7 |
| 今日催化块、人气榜、主线矩阵形态字段、10 日全量序列与资金历史 | 6406328 47f3cc5 74f1eff 771930b |
| 资金换赛道改三步判定，分题材／资金两种判据 | a774518 0daf2d4 |
| 龙虎榜净额按流通市值归一、席位类型标记 | 4481469 |
| from_high 统一到本地 60 日收盘口径，龙虎榜按占比排序 | 50ed653 |
| prompt 四规则：两句理由、触发条件、概念外溢、距 60 日高 | e12b4da |
| 题材外溢标记、verify 快照、业绩只作风险注记 | 55895ff |
| fundamentals.py（东财 RPT_LICO_FN_CPD，5843 只 2.6 秒，1 天缓存） | f806d0c a5f3a16 1f19aa6 |
| 诗句跨日去重 30 天、周五强制自创、空诗重试 | 09634a1 cda2ab1 7524ca3 |
| 休市日出休市版、外盘休市只报原因 | 6d3d02d 81ab602 |
| 题材池早间六趟 boost（6×40，08:10–11:30） | badafad |

## 5. 晚报 · 待优化

| 项 | 状态 | 依据 |
|---|---|---|
| theme_flag／fund_note 渲染层 | 已接：post_market_page._focus_html 回填 | d86fddd |
| data/verify/ 首份样本 + 三组统计 | 未生成，目录不存在 | 实测 |
| 晚报端到端真跑 | 从未真跑，from_high／题材闸门／fund_note／verify 四行日志无真实输出 | 无样本 |
| 主营／行业一级闸门 | 已定稿（四档、主导行业 50%/3），2026-12-05 已接入早报选股流程，影子模式只记不拦 | §18、§19、docs/HANDOFF_GATE.md |
| 推荐票六字段落盘 | 已闭环，已有 net_pct_fmcap／seat_kind／turnover／vol_ratio／vol_today／vol_ma20／vol_vs_ma20／seat_buy_pct，2026-12-04 实测六项齐（000158 量 515.1 万手、20 日均量 78.6 万手、倍数 6.55、席位占比 2.78%） | 对照要求 |
| data/focus_themes/<date>.json | 已完成 0646342，C1／C6 的数据基础 | 见第 7 节 |

## 6. 未闭环单列

1. 早报三态埋点零样本（等周一）。
2. 晚报四个新特性均无真实运行日志。
3. （已闭环）核验块已上，但真数据要等周一晚报落盘。
4. （已闭环）27 条未解析代码已按名字反查补回，池内 members 与 total 全一致。
5. （已闭环）主营／行业一级闸门已定稿并接入；影子记录从 2026-12-07 起累积，15-20 个交易日后回填。

## 7. 下一步顺序

1. 周一 12-07 早报自然出报：验三态分布（new 占比过高＝增量判定太松；adverse 恒为 0＝利空词表没生效）、核验块真输出、长图不再出标签块。
2. 周一 18:30 晚报端到端真跑：data/verify/ 首份样本 + 三组统计，from_high／题材闸门／fund_note／verify 四行日志要有真实输出。
3. 主营闸门影子记录：2026-12-07 起累积，每日看 log/gate_shadow.jsonl；15-20 个交易日后回填 D+1/D+3/gain10。
4. 两周样本后再定是否加一层只判相关性不判多空的模型复核。
5. 选题 33 条上限／24 小时窗口：既定要求，本轮未改未验。
6. （已实现 2153e2b、74525e3）消费端三档门槛见 §15；周一晚报验证的是真实 board_in／board_out 下的效果，不是代码是否就位。

注：1、2 两步都要真实出报才有样本，周末无法提前判定。
## 8. 2026-12-05 下午更新（反哺核验已落地）

- theme_verify_brief.py：dedup_against_brief / verify_stock / verify_brief / conclusion_of / falsify_of / decorate
- theme_verify_store.py：早报侧只读 data/focus_themes/YYYY-MM-DD.json，不跨包导入
- next_day.cross()：先剔晚报当晚已引新闻再 annotate，C1/C6 在线上生效
- render_matrix：三态标签后补结论，块尾补推翻条件（C3）；表头改为〔〕内为今日新闻的回验
- tests/test_theme_verify_brief.py：六组用例（去重、三态、个股、推翻条件）
- 未做：post_market_page.py 的 theme_flag / fund_note 渲染回填

## 9. 2026-12-05 口径更正：三态标签改事实口径

- 旧表述作废：成立／转弱／待观察——那是判断；代码只能确认有没有新闻、是利好还是利空。
- 新表述：今日有利好新闻／今日新闻中性／今日有利空新闻，直接打在早报题材行行尾。
- 块尾推翻条件改为观察点，不再暗示结论。
- 影响面：theme_verify.STATE_LABELS、theme_verify_brief 的结论表与 decorate、两处测试、summarizer 日志。

## 10. 2026-12-05 中性态拆分（已确认）

- 今日无相关新闻：当天没有任何报道与这条线相关。
- 今日新闻中性：有报道，但全是复述、盘点、观点或研报，没有新事实。
- 两者都不给多空判断；区分它们是因为前一种是没新闻，后一种是新闻不偏多空。

## 11. 2026-12-05 渲染回填与题材池实况

- 已完成：post_market_page._focus_html 回填 theme_flag 与 fund_note；next_day 个股行补〔核验标签〕（cross 新增 stock_verify）。
- 题材池实况（2026-12-05 11:52 构建）：740 个题材，unresolved 27，成员 35589 只，无码成员 0；成员数与 total 不一致的只有 13 个题材；ranked 是页面强度序那句里点名的只数（通常 12 只），不是成员总数，不能当覆盖率看。
- 推荐票六字段已闭环（7943d68）：net_pct_fmcap／seat_kind／turnover／vol_ratio／vol_today／vol_ma20／vol_vs_ma20／seat_buy_pct，2026-12-04 实测六项齐（000158 量 515.1 万手、20 日均量 78.6 万手、倍数 6.55、席位占比 2.78%），口径见 §5。

## 12. 2026-12-05 ranked 字段定性（已确认，不要再查）

- lianban 题材页正文只枚举「按近3月强度降序」的 top 12，后面跟「等 N 只」；ranked 恒为 12（小题材更少），这是数据源口径，不是抓取缺陷。
- 不要为拿全量强度排序去扒接口或上 Playwright，意义不大（已确认）。
- 强度值仍由本地 price_stage 自算；成员全量取自页面完整名单。740 个题材里只有 13 个题材 members 与 total 不一致，这才是真实缺口。

## 13. 2026-12-05 早报核验块与长图标签

- 核验块：next_day.render_verify_block，四列一行一条（题材·档位 ／ 三态 ／ 结论 ／ 证据来源），不用 Markdown 表格（Server酱 不渲染表格）；结论取 verify.reason，证据给首条标题，条数已在结论里。
- 长图：新闻下的「标签」details 与「参考链接」一样直接删除（long_image.DETAILS_JS），不再展开 hashtag。
- 关掉三态回验时两块都等于不存在（verify 缺失则整块不印）。

## 14. 题材池排序口径（2026-12-05 定）

模型只需知道一条：**每个题材的成员名单前 12 只，是该题材近 3 个月相对强度 top12，按强度降序**。

- 来源：lianban 题材页正文只枚举强度序 top12（759 个题材里 584 个正好 12 只），不是我们截的。
- 落盘：build_theme_pool.merge() 先按强度序落前 12 只并打 rank=1..12，再把完整名单剩下的按代码序追加、rank=None。
- 第 13 只起是代码序，没有强弱含义，不得当成「从强到弱」。
- 补涨筛选扫 members[:80]（PULLBACK_SCAN_LIMIT=80）：759 个题材里 133 个超过 80 只，尾部不参与补涨，但 top12 不受影响。
- 按名字反查补回的 27 只 rank=None，落在代码序，不在 top12 里。
- 早报侧 enricher.MEMBER_RANK_PROMPT 已写明同一口径（前 12 只为强度 top12，其余代码序，顺序仅作参考）；早报选股仍按与新闻的相关度排。
- 消费方：enricher 只用 name→code 映射（与顺序无关）；post_market 的 mainline_pullback 按池内顺序输出，prompt 已写明前 12 只的含义。
- 若要全量按强度排，需页面给全量 RS，或用本地 price_stage 自算 60 日强度重排（未做）。

## 15. 题材↔同花顺概念对照表口径（2026-12-05 定，勿再改）

- 表：`data/theme_crosswalk.json`；脚本 `scripts/build_theme_crosswalk.py`；输入 `data/theme_pool/pool.json` + `data/stock_concepts.json.gz.b64`；方法是成员共现（hit/share/rev_share），不手写映射。
- **生成端维持现状**：`MIN_HIT=3`、`MIN_SHARE=0.10` 全留；`by_theme` 每题材取 share 前 10；`pairs` 不截（`--top` 默认 200 只作用于 `pairs`）。理由：信息不丢，阈值可回测。
- **旧设定作废**：「生成端只保留 share ≥ 0.3」作废。
- **旧设定作废**：「share ≥ 0.3 写资金对应、0.1–0.3 写仅部分重合」这种只看 share 的展示门槛也作废，改按下一条的 share+rev_share 组合。
- **消费端三档门槛**（`post_market._board_theme_map`，**已实现 2026-12-05**）：
  1. `rev_share ≥ 0.5`，或 `share ≥ 0.5` 且 `rev_share ≥ 0.3` → 写「资金对应此题材」（强证据）；
  2. `share ≥ 0.2` 或 `rev_share ≥ 0.3` → 写「板块资金部分重合（share x%）」；
  3. share 与 rev_share 都低 → 不进正文，只留 payload。
- 实现：`post_market._tier_of` + `_board_theme_map`；每行带 `rev_share` 与 `tier`，排序先 tier 后 share，payload 增 `tiers` 计数；`tests/test_board_theme_map.py` 6 例全过。
- 为何不看单一 share（智能驾驶 38 对实测）：share 低有两种相反原因，一是概念太宽（专精特新 share 0.39 / rev_share 0.15，只算沾边），二是概念更细分（毫米波雷达 share 0.12 / rev_share 0.67，概念里 67% 是本题材成员）。只看 share 会把第二种当第一种砍掉，而第二种是最有用的资金线索。
- 全量跑前两件事：① `indent=1` 改紧凑序列化（8 题材 174 对，759 题材估算约 1.6 万对）；② `--top 200` 截断改按题材截或不截。
- 现状更正（2026-12-06 实测）：12-03、12-04 两份**均已落盘** `board_in`／`board_out` 各 8 条（post_market.py:2183-2184 写入、:2109 落盘）；`board_theme_map` 已生效，**但 `data/theme_crosswalk.json` 的 by_theme 只有 8 个题材**（pairs 174），池子 759 个，其余全进 unmatched。真正的缺口是扩 crosswalk，不是等真跑。
- 2026-12-06 全量重建（三步单独提交）：① 0df30fe 改紧凑序列化（indent=1 → separators），② 8e394f5 TOP 默认 200→0（:141 本来就支持 top=0 不截），③ 9f76840 全量跑。结果：**pair_count 2145、pairs 不截、文件 708,608 字节（0.68 MB）、by_theme 360/759 = 47.4%**，覆盖率从 8/759 提到 360/759。
- 剩余 399 个题材 unmatched 的根因不在 crosswalk：`data/stock_concepts.json.gz.b64` 只覆盖 **1411 只股票**（142,599 字节，2026-12-04 22:33 生成），远少于池内 5383 只。要再提高覆盖率得先跑一次带 `--save-concepts` 的 post_market 拿全市场概念，单独立项。
- 小样本验证结论：与旧表逐题材比 `by_theme`，42 处 share 微差（例 化学制品 0.405→0.403），但 hit 与 concept 完全一致，差异来自 pool 成员更新（化学制品 148→149、基金增仓 211→212、新材料 291→293），**不是序列化改坏**。share 分母就是题材成员数，pool 每晚三趟在长，crosswalk 不可能与它逐日同步。
- 未完成：`theme-crosswalk.yml` 的 workflow_dispatch 未执行——本地无 GH_TOKEN／GITHUB_TOKEN 也无 gh CLI，需手动在 Actions 页点一次，确认 CI 上能跑通、产物体积没超 data-size.yml 阈值。

## 16. 抓取与桥接的节奏（2026-12-05 用户拍定，执行完毕）

- **旧设定作废**：题材池「每晚两趟（22:00 / 23:30）、每趟 60 个」作废，改为每晚三趟、每趟 40 个。
- 题材池：`.github/workflows/theme-pool.yml`，北京 22:00 / 22:55 / 23:50（UTC 14:00 / 14:55 / 15:50），每趟 `--batch 40`；三趟共用 `concurrency: theme-pool` 且 `cancel-in-progress: false`，串行不并发；每晚上限 120 个，759 个题材约 6–7 晚轮完一轮。抓取方法与 429 逐档退避（20/45/90/180 秒）不变。
- 桥接：新增 `.github/workflows/theme-crosswalk.yml`，每月最后一个周日 10:00（北京）全量重建 `data/theme_crosswalk.json` 并自动提交。cron 只能表达「每周日」，用 guard 步骤判断「今天加 7 天是否跨月」，跨月才是最后一个周日；`workflow_dispatch` 可随时手动跑，不受 guard 限制。
- 桥接生成口径不变：`MIN_HIT=3`、`MIN_SHARE=0.10` 全留，`by_theme` 每题材前 10，`--top` 默认 200 只作用于 `pairs`（全市场 share 前 200，小题材在 `pairs` 里会消失；消费端只读 `by_theme`）。
- 月更的已知滞后：题材池每晚增量 120 个，桥接月更意味着当月新增或补齐的题材没有映射，晚报资金面板上 unmatched，属预期行为，不是错误。
- 已删除（2026-12-05 用户确认）：`theme-pool-boost.yml`（每天 08:10–11:30 六趟乘 40）是 12-05 补抓临时文件，夜间已有 120 晚，该文件已移除。

## 17. 新题材与下架题材（2026-12-05 实现）

- 发现：`build_theme_pool.py` 每次运行都重抓 lianban `/ticai/` 列表页（`LISTING`），新题材自动进入 `rows`，不需要单独的索引任务。仓库里没有「每周日 9 点更新索引」的 cron，索引刷新已并入每晚三趟。
- 判断与排队：池里没有的题材 entry 为空，`_priority` 返回 `(0, ")"` 最高优先级，当晚第一趟 40 个名额内即被抓；抓失败 `fetched_at` 不更新，次日继续排最前。
- 新增输出：日志 `listing: new=N retired=M`；`pool.json` 增 `new_themes`（本轮新增名单）、`active_count`、`retired_count`。`theme_count` 语义不变（含 retired）。
- 下架判定：连续 `RETIRED_AFTER=3` 轮不在列表页才标 `retired`；重新出现则清零。列表页比池子短过一成（`short` 判定）时本轮不累计，防抓取截断误标整池。
- 已测：7 组用例（新增计数、miss 1/2/3、回正清零、缩水保护、空池全新增），均通过。

## 18. 主营闸门的已知风险与后续验证（2026-12-05 记，待跑一段时间后回看）

- 用户判断（2026-12-05 原话大意）：闸门可能让有资金推动、但主营未完全对应题材的小票失去被推荐机会，模型会更多转向绩优题材股或机构蓝筹，违背 A 股「业绩预期与市场热点题材优先，而非已公布经营指标」。
- 因此约束：闸门只能做**分档**（benefit / carrier / drop），不能做剔除；carrier 档必须带资金证据，每题材上限 2 只，并强制标注「主营无对应，属资金承载」。
- 后续验证指标与阈值（2026-12-06 定，跑 2–4 周后看，基线取 12 月首周）：

| 指标 | 阈值 | 分子 / 分母 |
|---|---|---|
| carrier 占推荐票比例 | ≥5%（20 日均值） | 推荐票中 carrier 档只数 / 当日推荐票只数（推荐票 codes 与 `log/gate_shadow.jsonl` 当天记录求交取 tier） |
| 推荐票市值中位数 | **暂缓**（ledger 无市值字段） | 待补市值数据源后重定 |
| 绩优滞涨占比 | **暂缓**（同上市值／涨幅字段缺口） | 同上 |
| 涨停漏判率 | ≤10% | 当日涨停或连板票中在池内且有题材映射、被判 drop 的票数 / 当日涨停或连板票中在池内且有题材映射的票数 |
| 资金承载标注覆盖率 | ≥95% | 带「主营无对应，属资金承载」的 carrier 行 / carrier 行总数 |

- **2026-12-06 口径修正（用户拍定）**：原表「carrier 档占比」把分子分母写成全池行数，那样算出来是 37.8%（定稿参数下的分档均衡度），永远不会低于 5%，指标失效。真正的信号是推荐票里 carrier 还剩多少——全池 37.8% 而推荐票里只剩 2%，才说明选股环节系统性地避开了 carrier 票，也就是「闸门把小票挤出去」。这条要回看时才能算，因为推荐票得先有 gate_shadow 匹配。
- **先算三项**：carrier 占推荐票比例、涨停漏判率、资金承载标注覆盖率。市值与绩优滞涨两项因 `data/focus_ledger/2026-12.jsonl` 无市值字段（现只有 date／lianban／model／risk／verify，票级字段是 name／code／sector／gain60／from_high60）暂缓，避免「有指标没数据」的空转；补市值走 datacenter 或本地行情，push2 已挂。

- 回退口径（2026-12-06 修订，原「任一项触发即退回」作废）：任一项**连续 3 个交易日触发**，或 **20 日均值触发**，才退回只保留行业一级闸门；单日触发只记录不动作。理由：单日样本只有 5 只票，中位数随便换一只就跳 20%，日频判定会被噪声带走；代价是慢 3 天。
- 回测脚本：`scripts/theme_tier_audit.py`（离线，抽 pool.json 的 N 个题材乘 M 只，抓东财 F10 主营构成，缓存在 `log/member_profiles_audit.json`，按题材名 3-gram 与主营字符串做字面重合判定）。
- 首轮结果（2026-12-05，12 题材乘 20 只）：benefit 17 / mismatch 125 / empty 30，字面重合率 9.9%。
- **结论：字面匹配不能当闸门判据**。样本里明显误判：稀土永磁对正海磁材「钕铁硼永磁材料」、印制电路板对骏亚科技「PCB」、MLCC 对片式多层陶瓷类都判成了无关。若拿它做 drop，正好把小票误杀。
- 下一步：先建「行业别名表 + 主营关键词词典」（永磁/钕铁硼→稀土永磁，PCB/线路板→印制电路板，片式多层/陶瓷电容→MLCC 等），重跑后再以新重合率为基线。

## 19. 主营关键词词典第一版（2026-12-05，助手把关）

- 脚本 `scripts/build_theme_keywords.py`：从 `log/member_profiles_audit.json` 抽 2–4 gram 产品词，按「题内频次/全样本频次」打分，候选写到 `log/theme_keyword_candidates.json`（草稿）。2026-12-06 已删除该脚本：emit() 里 if 语句缺语句体，整脚本编译失败；且它确实会 DICT.write_text() 覆盖正式表，与“不覆盖正式表”的说法不符。现行实现是 scripts/mine_theme_terms.py。
- 自动把关：剔除 STOP、全样本 top20 噪音词、通用词（服务/产品/业务/材料/智能/综合/数字/收入/技术/开发/解决方案等），以及被更长词包含的 2 字截断词。
- 人工复核：17 个题材出词，只留 8 组——苹果概念、工业母机、半导体设备、云计算、汽车芯片、数据确权、环保、金属回收。剔除原因是样本污染：数字水印→电缆、金属铜→拆解、基金增仓/社保新进→封装，属题材与主营本就无关或非产业型题材。
- 局限：语料仅 190 只（每题材 3 只命中），稀土永磁类样本里没有磁材企业，正海磁材等误判本轮无法救回；需先跑全量 member_profiles 缓存再重抽。
- 2026-12-05 全量缓存：`scripts/fetch_member_profiles.py` 跑完 5383 只，落盘 4834 只有主营构成（89.8%），缓存 `log/member_profiles_audit.json`。耗时约 25 分钟（并发 3）。
- 全量语料下抽取器出词 756 个题材，但仍混碎片（路晶圆代、制电路、类磁性元），说明按分隔符切产品名的清洗还不干净。**正式表仍维持 8 组经复核的词，不拿未审核的 756 组上闸门**。
- 待修：产品名清洗（去掉占比后缀残留、合并同一产品的变体），修完再重抽、再复核。
- 2026-12-05 修清洗：新建 `scripts/mine_theme_terms.py`，改成按分隔符取**整段产品名**（不再切 n-gram），去掉占比后缀与「其他/补充/其中」类标签，并要求同一词在题材内至少 2 个成员共现。
- 结果：533 个题材出词（覆盖 759 的 70%）。印制电路板→印制电路板/PCB/覆铜板/铜箔，CPO概念→印制电路板/光模块/光通信产品，均正确。
- 已知缺口：稀土永磁、磁性材料 无词——成员各自主营不同（正海钕铁硼、金力磁钢、银河永磁体），没有共同产品词，单家词被「至少 2 家共现」规则滤掉。这类题材需另加人工别名（钕铁硼/永磁体/铁氧体→磁性材料），不能靠自动抽取。
- 旧脚本 `build_theme_keywords.py` 的 n-gram 版本作废，不再使用。
- 2026-12-05 人工别名落地：新建 `data/theme_keywords_manual.json`，22 组同义不同词的题材（稀土永磁/磁性材料→钕铁硼·永磁·磁钢·磁体·铁氧体；MLCC→陶瓷电容·片式多层·瓷介；固态电池；人形机器人；光伏；风电；创新药；军工电子 等）；12-06 扩至 37 组。
- 合并规则：manual 词排在前面（不被自动噪声挤出），自动词仅补位，每组上限 8 词；带 `manual: true` 标记。合并后题材数 533→546；12-06 终值 633 个题材（759 的 83.4%），其中 37 组带 manual 标记。
- 残留：自动词仍有题材污染（固态电池混入「纺织服装」），属题材成员本身不纯，不是词表问题，留给闸门的 carrier 档处理。
- 2026-12-05 关键发现：`theme_tier_audit.py` 之前用题材名自身的 n-gram（`grams(theme)`）匹配主营，新建的题材词表根本没接入，所以两次回测数字完全一样。
- 已改为词表优先：`TERMS.get(theme) or grams(theme)`，未覆盖的题材回退 n-gram。
- 回测对比（12 题材×20 成员，172 只有主营）：benefit 17→46，mismatch 125→96，benefit_ratio 9.9%→26.7%。
- 分题材：印制电路板 7→14，磁性材料 1→7，稀土永磁 1→4，通信线缆 0→4，MLCC 0→2；仍为 0 的是华为欧拉/高带宽内存/IPv6（概念类，符合预期）。
- 代价：集成电路制造 4→2，词表只有「集成电路晶圆代工」一个长词，比 n-gram 严，属精度换召回。
- 2026-12-05 集成电路制造补宽同义词：集成电路/晶圆代工/芯片制造/半导体制造。回测 benefit 46→48，ratio 26.7%→27.9%。
- 该题材 5 只成员：中芯国际、华虹宏力命中「晶圆代工」；晶合集成主营只写「集成电路」、粤芯写「集成电路代工」，补宽后命中；盛合晶微主营为芯粒封装+中段硅片，仍 mismatch（属先进封装而非制造，判定正确）。
- 口径提醒：词表放宽到「集成电路」这类大词会提高召回，但也可能误判，后续接入闸门时需配合行业一级校验。
- 2026-12-05 行业一级口径接入：`scripts/fetch_industry.py`（东财 push2 接口 f127，按 secid 拉所属行业），先抓 12 题材×20 成员去重后 172 只，缓存 `log/member_industry.json`。
- `scripts/industry_audit.py` 做双口径对比（同一批成员）：产品词口径 48/142=33.8%，行业口径 84/142=59.2%，合并 91/142=64.1%，**双否 51/142=35.9%**。
- 关键结论：行业口径不能单独判 benefit。在单一行业题材（印制电路板 i=17/17、通信设备 i=11/11）它几乎全命中，没有区分度；在跨行业概念（CPO概念 i=0、MLCC i=0）因众数行业占比不足 30% 而直接失效。
- 因此闸门口径定为：产品词命中→benefit；产品词不中但行业符合→carrier（需资金证据）；**双否才 drop**。当前双否率 35.9%，即闸门实际降档上限。
- 2026-12-05 事故：`fetch_industry.py` 早期版本在接口 502 时把空结果写回，覆盖了 log/member_industry.json。
- 已从 git（11b2ad5）恢复 165 只行业（12 题材样本，非空率 100%）。逐只 f127 跑出的 5383 只/2373 非空那版未入库，无法恢复；但该版本身 56% 为空，参考价值低。
- 教训：任何抓取脚本必须「拿到数据才写文件 + 与旧缓存合并」，已落实到当前版本。
- 2026-12-05 四档口径落地：`industry_audit.py` 改为 benefit / carrier / drop / unknown 四档。规则：产品词命中→benefit；词不中但行业命中→carrier；词不中、行业有值但不符→drop；词不中且行业无值或题材无众数行业→unknown（不降档）。
- 全池（759 题材，11563 条记录，新浪行业 2991 只）：benefit 2670=23.1%，carrier 1415=12.2%，**drop 835=7.2%**，unknown 6643=57.4%。
- 仅有词题材（555 个，9239 条）：benefit 28.9%，carrier 12.0%，**drop 7.5%**，unknown 51.7%。
- 关键结论：闸门真正降档率只有 **7.2%**，之前算的「双否 59%」里绝大部分是行业数据缺失（unknown），不是真的不符。
- 数据缺口：新浪行业只覆盖 2991/5383（55.6%），东财 f100 接口持续 502（换 IP 后仍 502，判断为东财对该机器封禁或接口故障），待恢复后补全。
- unknown 占比偏高时，闸门应按「不降档」处理，不能让数据缺失变成利空。
- 2026-12-05 行业数据突破：东财封的是 push2 域名，datacenter.eastmoney.com 未封。新建 `scripts/fetch_industry_em.py`，用 RPT_F10_BASIC_ORGINFO 报表分页拉全市场（50 页 × 500），得到 **24871 条**，池内 5383 只 **100% 覆盖**，含东财三级行业（EM2016）与证监会行业（INDUSTRYCSRC1）。
- 四档重算（东财二级行业，全池 11563 条）：benefit 2670=23.1%，carrier 3212=27.8%，**drop 2202=19.0%**，unknown 3479=30.1%。
- 对比新浪版（drop 7.2%、unknown 57.4%）：unknown 从 57.4% 降到 30.1%，drop 从 7.2% 升到 19.0%，与之前外推的 20-27% 基本吻合（略低）。
- 剩余的 unknown 主要是「题材本身无主导行业」（跨行业概念），不是个股缺数据。
- 2026-12-05 补主营：新建 `scripts/fill_profiles_bj.py`，用 emweb 的 `PC_HSF10/BusinessAnalysis/PageAjax` 取 `zygcfx`（主营构成，MAINOP_TYPE=2 按产品），补了 **543 只**（北交所为主），主营覆盖 4834→**5377/5383（99.9%）**，仅 6 只仍空。
- 词表重建：585 组（原 555）。四档重算（tot 12459）：benefit 2990=24.0%，carrier 3533=28.4%，**drop 2473=19.9%**，unknown 3463=27.8%。
- 对比补主营前（23.1/27.8/19.0/30.1）：benefit +0.9pp，drop +0.9pp，unknown -2.3pp。主营补齐后口径基本稳定，可以上闸门。
- 2026-12-05 push2 主营数据复核（前 1500 只，占 28%）：用 emweb 重抓后逐条比对。主项（第一项主营名+占比）一致 **1355/1427=95.0%**，差异 72 只=5.0%，抓取失败 73 只。
- 差异性质：非抓取错误。两类原因——①报告期不同（600198 本地「集成电路51.4%」vs 新「安全芯片77.7%」）；②条目数不同，push2 只返回主项、emweb 含「其他」及次要项（688981 本地「晶圆代工92.8%」vs 新「…、其他7.2%」）。
- 结论：push2 那批数据**无系统性错误**，可继续使用；但 emweb 更完整、报告期更新，建议后续以 emweb 为准重抓全量替换。
- 脚本：`scripts/verify_profiles.py` 支持区间参数（0 1500），中间结果落 `log/verify_profiles.json`，可续跑。
- 2026-12-05 主营数据全量替换：`scripts/refetch_all.py` 用 emweb 重抓全部 5383 只，成功 **5119**（失败 264，3.6%）；与 push2 旧值合并（emweb 优先、push2 兜底），最终 **5381/5383 有值（99.96%）**。旧数据备份 `log/member_profiles_push2.bak.json`。
- 词表重建：585 → **636 组**（emweb 条目更全，多出产品名）。
- 四档重算（tot 12465）：benefit **3876=31.1%**（+7.1pp），carrier 3173=25.5%（-2.9pp），drop 2267=18.2%（-1.7pp），unknown 3149=25.3%（-2.5pp）。
- 意义：benefit 大幅提升说明之前有相当一部分票被误归 carrier/drop——不是行业不对，是 push2 截断导致主营词匹配不上。口径统一后闸门识别能力明显变好。
- 2026-12-05 词表清洗：`mine_theme_terms.py` 加会计术语过滤（含抵销/合计/小计）与泛词黑名单（仪器/自产产品/商品/商品销售/销售商品）。636→**633 组**，benefit 31.1%→30.6%（-0.5pp），说明泛词蒙对的占比很小，清洗安全。
- 补 264 只失败：`refetch_all.py` 改为只处理缺失代码，重抓成功 **249 只**（仅 4 只仍失败），emweb 覆盖 5119→**5368/5383（99.7%）**，合并后 5381 有值。
- 最终四档（tot 12465）：benefit **3836=30.8%**，carrier 3175=25.5%，drop 2272=18.2%，unknown 3182=25.5%。
- 与替换 push2 前对比（24.0/28.4/19.9/27.8）：benefit +6.8pp，carrier -2.9pp，drop -1.7pp，unknown -2.3pp。
- 2026-12-05 影子模式钩子：新建 `scripts/gate_shadow.py`，提供 `build()` / `tops()` / `classify(theme, code, ...)` 三个函数，可被选股流程调用；独立运行时对当日题材池全量判档，追写 `log/gate_shadow.jsonl`（字段 date/theme/code/tier）。
- 首份基线（2026-12-05，36125 条题材×成员）：benefit 9819=27.2%，carrier 6249=17.3%，drop 5811=16.1%，unknown 14246=39.4%。分母含无主营成员，故与 audit 的 30.8% 不可直接比。
- 设计：钩子只记录不拦截，推荐结果不变；待累积 15-20 个交易日后回填 D+1/D+3/gain10，比较 drop 档是否真的跑输 benefit，再决定是否真拦截。
- 注意：后续每日只记候选票（非全池），避免 jsonl 肨胀；首份全池快照仅作基线。
- 2026-12-05 主导行业口径改宽：从「单一行业占比≥30%」改为「按占比降序累加覆盖到 60%，最多 4 个行业」。`industry_audit.py` 与 `gate_shadow.py` 同步修改。
- 新四档（tot 12465）：benefit 3836=30.8%（不变），carrier **5294=42.5%**，drop **3335=26.8%**，unknown **0**。
- 对比旧口径（30.8/25.5/18.2/25.5）：unknown 的 25.5% 被分到 carrier(+17.0pp) 与 drop(+8.6pp)。
- 待评估：carrier 42.5% 偏高，意味着近一半成员需资金证据才能晋级，闸门偏松；可调 50%/3 个行业再比。
- 2026-12-05 行业集合参数定稿：**累计覆盖 50%、最多 3 个行业**（原 60%/4 太宽）。
- 三版对比（tot 12465）：30%单一主导 → 30.8/25.5/18.2/25.5；60%/4 → 30.8/42.5/26.8/0；**50%/3 → 30.8/37.8/31.4/0**。
- 50%/3 下三档接近三等分（33.3%），benefit 30.8%、carrier 37.8%、drop 31.4%，unknown 为 0。闸门既有判定依据又保留筛选力。
- 参数已定，后续不冉调；如影子模式发现 carrier 占比过高拖慢选股，再回看此项。
- 2026-12-05 影子模式接口完成：`gate_shadow.py` 新增 `record(codes, date, themes=None)`，传代码列表即可自动查所属题材并记录四档，无需依赖选股脚本内部结构。
- 验证：record([688981,300127,600519], 2026-12-05-test) → 19 条记录；茅台在「超级品牌」=carrier，「电商概念/乡村振兴」=drop，判定合理。
- 接入方式：选股产出候选票后加一行 `from gate_shadow import record; record(codes, date)` 即可，不改变任何推荐结果。
- 2026-12-05 定位完成：候选票产出点在 `src/ai/enricher.py` 的 `_attach_members`→`_rank_members`（名单在 `_suppress_negative_members` 之后才定稿），接入点在 `src/orchestrator.py` 的 `_record_gate_shadow`（`enrich_batch` 返回之后调用）。实现迁到 `src/ai/gate_shadow.py`，`scripts/gate_shadow.py` 改为薄封装。
- 2026-12-06 现状核对：data/theme_keywords.json version 3、633 组覆盖 633 个题材；data/industry_theme_map.json 1.79MB 为东财行业与题材的共现表。


## 早报与晚报状态汇总（截至 2026-12-05，交接用）

每节对应的提交号以 git log 为准。

### 早报 · 已完成

- MEMBER_RANK_PROMPT 补规则：前 12 只按近 3 月强度 top12，第 13 只起按代码序（提交 2a273c3）
- 消费端三档门槛落地：_tier_of / _board_theme_map / prompt 说明，6 例测试全过（2153e2b、74525e3）
- 题材池改每晚三趟×40（22:00 / 22:55 / 23:50，UTC 14:00 / 14:55 / 15:50）（9690172）
- 新增 theme-crosswalk.yml：每周日北京 10:00 + guard 判月未（9690172）
- 删除 theme-pool-boost.yml（8d3b443）
- build_theme_pool.py 加新增/下架统计（new_themes / retired，RETIRED_AFTER=3，缩水保护），7 例验证通过（d2a5272）

### 早报 · 待优化

- 主营闸门接入选股流程：已完成（orchestrator._record_gate_shadow → src/ai/gate_shadow.record），具体见 docs/HANDOFF_GATE.md
- 桥接全量跑前两事：indent=1 改紧凑；--top 200 改为按题材截或不截
- 北交所行情在 _quote_extras 仍按 sz 拼接（既有边界，未修）

### 晚报 · 已完成

- ledger 补 gain60 与 from_high60
- 监管异动从降权改为直接剔除

### 晚报 · 待验证（周一 12-07）

- 早报三态分布是否正常
- 核验块是否真输出
- 长图标签是否消失
- 晚报端到端：data/verify/ 首份、from_high / 题材闸门 / fund_note / verify 四行日志
- board_theme_map 已生效但对照表覆盖 360/759 个题材（crosswalk by_theme 360 条、pairs 2145），其余进 unmatched；board_in／board_out 自 12-03 起已落盘各 8 条。周一要看的是 unmatched 占比是否仍压倒性，而不是“有没有数据”

### 原因说明

- 题材池为何三趟：lianban 每 IP 每天约 40 页配额，三趟错开降低单点被封风险，也不硬刷
- 为何删 theme-pool-boost：与三趟排程重复，同一时段叠加请求会抬高封禁概率
- 为何闸门只分档不剔除：避免小票失去推荐机会，carrier 档保留资金承载票
- 为何 carrier 每题材最多 2 只且需资金证据：防止资金票伪装成受益票撑满名额
- 为何行业集合取 50%/3 个：50%/3 下三档接近三等分，闸门既有依据又保留筛选力


## 用户纠正的判断错误（原则，不得再犯）

以下为用户明确纠正过的判断，写入文档作为硬约束，不因后续讨论而放宽。

### 1. 晚报与早报必须相互反哺，不能自洽

- 晚报要用当日真实盘面反向校准早报的选题与选股，这是反哺的正确方向
- 但早报不能变成晚报的复述，也不能让两者互相印证形成闭环、脱离真实市场
- 判断标准是 D+1 回填与盘面是否一致，不是早报与晚报说法是否一致

### 2. 市场炒作的是题材与业绩预期，不是过往营收

- 选股与闸门都不能以历史营收、绩优蓝筹作为默认优先
- 主营闸门只回答「这家公司是否在做题材相关的事」，不回答「这家公司过去赚不赚钱」
- 这也是闸门只做分档、不做剔除的底层原因：避免把小票挤出去、把模型推向绩优蓝筹

### 3. 相关约束（与上述原则配套）

- carrier 档保留资金承载票，每题材最多 2 只且需资金证据（六字段）
- 任一项连续 3 个交易日触发或 20 日均值触发，才退回只保留行业一级闸门（2026-12-06 修订，详见 §18）
- 闸门上线先跑影子模式，不改变推荐结果，累积 15-20 个交易日再判断

## 20. 流程问题：CI 连续 114 次失败无人发现（2026-12-05）

- 事实：localized-tests（ci.yml）从 #166（2026-12-03，feat(theme-pool): 每晚两趟不同 runner 共 76 页额度）起连续失败到 #279，**114 次、零成功**；#165 是最后一次 success。
- 根因一：改完文件没跑 scripts/version_table.py --write，版本表与代码字节脱节（8 个文件）。
- 根因二（更严重）：version-table 是第一个 blocking step，它一红，后面的 workflow_contract 与 11 组本地化 pytest 全部 skipped。**这两组守卫从 12-03 起一次都没执行过**，期间 100 多个提交（ledger 补 gain60/from_high60、监管异动改剔除、board_theme_map 三档、fundamentals 只作风险注记）都没被覆盖。
- 性质：这是流程问题，不是技术问题。一个本地看起来正常的仓库，CI 红 114 次没人发现，说明**没有人看 CI 结论**，on: push 的检查只起装饰作用。
- 修复：f4a3c77 重算版本表（只改 8 行数字）；docs/HANDOFF_GATE.md 五、踩坑记录加硬约束，六、本地环境加「提交前自检 --check」。#280（89d65df）三项全绿。
- 待办：每次推送后主动看一次 Actions 结论；或把失败通知接出来（仓库已有 src/services/webhook.py 与 email.py，可接 workflow 失败事件），不要再依赖人工偶然发现。

## 21. 影子记录口径修正（2026-12-05）

- 旧文件里的 36,125 条不是候选票，是 main() 全池基线（30% 单一主导参数，unknown 39.4%）；另有 19 条 date=2026-12-05-test 是 ca4a761 的 record 验证数据。两者已清空（01f68e9）。
- 口径（2026-12-05 定，勿再改）：影子记录对象是**当日资讯题材关联票池**（A 口径），不是早报上版的那 5 只（B 口径）。入口 src/orchestrator.py 的 _record_gate_shadow → src/ai/gate_shadow.record，取 items 的 metadata[ashare_themes][*][members] 并集去重；上版 5 只发生在后续渲染/选股阶段（五步规则、gain10 降序、组内截断），不在这条链路上。
- 为何写死：A 的 drop 多是「资讯题材里的冷门票」，B 的 drop 是「本来可能上版、被闸门降档的热门票」。同样是 drop 跑输 benefit，A 说明闸门在过滤弱票，B 说明闸门在误杀热门票，结论方向相反。因此回填结论只能判断「闸门分档是否区分了强弱」，不能判断「上版票表现」。
- 入库策略：log/gate_shadow.jsonl 已加 .gitignore 并 git rm --cached，按天累积不入库（2026-12-06 已作废，见 §22 改回入库）；历史保留在 caa33d8 / ca4a761。
- 待办：①晚报脚本加 --out 或 --dryrun 开关，把 ledger／renqi／market_history 一并写进隔离目录，不再依赖先写真实目录再 checkout 还原（要动 scripts/post_market.py 三处固定写入路径，等能真跑一次再动）。
- 口径记录（2026-12-06 更正）：早报侧 gain10 取不到时是空字符串 + gain10_ok=False（src/processing/price_stage.py:164-171 由 closes[-11] 算 10 日涨幅），pick_rules.py:82-119 据此保持原序接在后面，是设计好的降级，不改；晚报侧只有 gain60／from_high，缺值为 null（post_market.py:1444 已写明「为 null 表示没有这个数，不是 0，也不要替它估」），本就符合规范，也不改。此前「gain10 取不到写 null」是把早报字段套到晚报语境，作废。
- 周一（2026-12-07）验收：看日志行 Gate shadow: N codes, M rows；M 应等于当天 jsonl 新增行数，N 在几百量级（A 口径）。N 只有个位数说明取码路径没走通，要查 metadata[ashare_themes] 在 enrich 之后是否已被清空。

## 22. 2026-12-06 配置与口径核对（影子记录入库、词表终值、board 字段）

- **影子记录改回入库**：早报跑在 GitHub Actions（daily-summary.yml，Worker 09:02 北京触发，兜底 cron UTC 02:20），runner 销毁后不入库即丢。A 口径每天几十到几百行，一年不到 5 万行，比 artifact 更适合当长期样本库。已从 .gitignore 去掉 `log/gate_shadow.jsonl`，并在 `Commit daily archives` 步骤（daily-summary.yml:152）的 paths 里加上该路径，复用既有的 fetch/reset/add/commit/重试逻辑。
- **词表终值**：`data/theme_keywords.json` version 3、633 组；`data/theme_keywords_manual.json` themes 键下 37 组。此前文档里的 636 是 emweb 重抓后加泛词黑名单前的中间态，633 是终值；manual 的 36（HANDOFF）与 22（§19）都不对。
- **pool.json 口径**：759 题材、members 行数 36,128、去重代码 5,383。members 是成员×题材对数，同一只票挂几个题材就写几行，所以影子全池 36,125 行是必然的，不是巧合。`industry_audit` 的 tot 12,465 是另一口径，四档占比不能直接比，要比先统一到去重代码 5,383。
- **board_in／board_out 与 board_theme_map 已实现**（此前误记为“零命中”）：post_market.py:2183-2184 写入、:2109 `_save_market_history` 落盘、:2326 定义 `_board_theme_map`、:2785 写入 payload；tests/test_flow_trend.py、tests/test_board_theme_map.py 均有用例。不需要单独立项。
- **verify_watchlist.py 的上游不是缺口**（2026-12-06 更正）：post_market.py:802 `_save_verify_rows`、:5217 调用，数据源是 `summary["focus"].items[].stocks[]`，写入 `data/verify/<date>.json`（:846-862），字段 net／net_pct_fmcap／vol_ratio／turnover／theme_flag 与 --eval 需要的一致。`data/verify/` 不存在是时间差（55895ff 晚于 12-03、12-04 两次晚报），不是缺口。verify_watchlist.py 的 `--save` 是重复实现，已于 2026-12-06 删除，只留 `--eval`；全仓无任何代码或 workflow 调用它。另：`_save_verify_rows` 的 `if not rows: return` 原先静默，已补一行 stderr `verify: 0 rows, focus 里没有可回验的票`，以免把「上游空」误判成「写入失败」。

## 23. 资金面板板块名的两层映射（2026-12-06）

- **量化现状**：12-03、12-04 两份 `board_in`／`board_out` 共 32 条，去重 **28 个**板块名。只靠概念层（crosswalk 360 题材、265 概念）时命中 6 个（21%）。
- **28 个名字分类**：行业板块 11（电子信息、军工航天、国防军工、化工行业、煤炭行业、金融行业、电子器件、家电行业、酿酒行业、有色金属、光伏）；概念 9（重组概念、金融改革、国产软件、白酒概念、锂电池、专精特新、生物育种、奢侈品、央企50）；业绩／持仓 6（业绩预降、业绩预升、基金重仓、保险重仓、含H股、融资融券）；区域 2（深圳本地、开发区）。后两类本就不该映射到题材。
- **行业层（新增）**：`scripts/build_industry_theme_map.py` 复用 crosswalk 的 `rank_pairs`，输入换成 `log/industry_em.json` 的东财行业组（EM2016 三级 + 证监会，按「-」拆段，一至三级都收），产出 `data/industry_theme_map.json`。结果：**492 个行业名、6518 对、406 个有映射**，文件 1.79 MB。不消耗任何抓取配额。
- **消费端两层**：`_board_theme_map` 先查概念层（exact → contains），不中再查行业层；`how` 标 `concept`／`contains`／`industry`。`_norm_board` 补「行业」尾词（原只去概念／板块／指数），这是「化工行业→氟化工」「煤炭行业→煤炭开采」能对上的关键。
- **验收**：28 个里命中 **14 个（50%）**；剔除 8 个不该映射的业绩／持仓／区域类后，可映射 20 个命中 14 个（**70%**），超过 60% 目标。12-04 那 16 个从 2 提到 6。tiers 分布 strong 12／partial 28／weak 0。
- **已知误匹配**：重组概念 → 其他生物制品（partial），源于「重组」被「重组蛋白」包含。tier=partial 会写「部分重合」，量少可接受；若变多，加最短长度限制或人工别名。
- **未做**：concept 索引扩容（1411→5383）单独排期，优先级低于行业层。

## 24. 2026-12-06 收尾口径（用户拍定）

- **data/verify 入库**：加在 `post-market.yml:351` 的 `$paths` 循环里（那组有 `if [ -e "$p" ]` 逐项判断，文件缺席自动跳过），不加 246 行——那里是裸 `git add`，当天没生成会因 pathspec 不存在让整步失败。已核日更产物：早报 calendar／opening／analysis／mainline_snapshot／gate_shadow；晚报 focus_ledger／focus_themes／signals／renqi／market_history／zt_pool／morning_history／stock_codes／verify，无遗漏。旧文档里的 `data/history` 是笔误，实际目录是 `data/morning_history`。
- **record 的 N 量级**：`enricher.py:67` `MEMBER_LIMIT=5`、`:68` `MEMBER_FLOOR=3`、`:1036` `picks = picked[:MEMBER_LIMIT]`，`_finalize_line`（:926）只剔护栏和排序、不截断。所以是几十条 items × 1–3 题材 × ≤5 只，去重后几百，清单里「几百量级」是对的。周一若真到几千，查 items 数或题材数是否异常，不是成员数。
- **verify_watchlist 周一不接自动**：`--eval` 需要「次日」数据，周一才生成 `2026-12-07.json`，周二才有次日涨跌幅。顺序：周二（12-08）晚报跑完后手动 `python scripts/verify_watchlist.py --eval data/verify/2026-12-07.json`，先看三组分组是否分得开、`other` 占比是否过高；口径确认后再接进 `post-market.yml` 末尾。现在接上去第一天必然是空跑。
- **other 组的含义**：`_save_verify_rows` 的 net／net_pct_fmcap／vol_ratio 都取自 lhb 面板，不在龙虎榜的票这三项是空字符串，`--eval` 会归到 other。不是 bug；第一轮要单独看 other 占比，过高说明「明日关注」的票大多没上龙虎榜，那三组对这批票的区分力有限。
- **体积**：data/verify 一年约 250 个文件、每个几 KB，总量小，但要在 `data-size.yml` 的周检里确认它没让仓库体积超阈值。
- **stock_concepts 扩容暂缓**：扩到 5383 只解决的是题材覆盖率（360/759），但 12-04 那 16 个板块名里有 6 个是行业名，同花顺概念索引里装的是概念不是行业，扩了也接不上。行业层已先做（§23）。若仍要扩，先拿 50 只跑一轮，看单 IP 每小时成功率与封禁反应，再定分批规模。
- **零数据也打一行**：`_save_verify_rows`（:844）、`_unify_from_high`（:875）、`_attach_fund_note`（:733）三处原来都是 `if not rows: return` 静默退出，事后分不清「没跑」还是「跑了没数据」。现统一成零数据也打一行，文案以代码为准：`verify: 0 rows, focus 里没有可回验的票, data/verify/日期.json 未生成`（post_market.py:850，N=0 时文件不生成）、`from_high: 0 只（无面板票），不改口径`（:882）、`fund_note: 0 只（fundamentals 未就绪）`／`（业绩面板拉取失败）`／`（业绩面板为空）`／`（无票命中业绩行）`（:736/:741/:744/:764）。这是周一唯一能区分「数据源挂了」和「逻辑没走到」的手段，成本一行 print。
- **早报三态是纯词表，没有阈值**：`src/processing/theme_verify.py:27-33`，new 命中动作词（发布/签约/中标/投产/涨价/获批），adverse 命中利空词（监管/处罚/砍单/跌价/下修/停产），其余归 none，且明确「宁漏不误，没把握一律算 none」。所以 new 天然偏低。经验区间（待首份样本校准，不是标准）：**new 20%–50%、none 40%–70%、adverse 5%–20%**；adverse 恒为 0 才是异常——A 股每天都有减持、监管类新闻，一条都不命中说明词表或匹配没生效。周一先只记分布，跑 3–5 天再看均值定线。

## 25. 后续优化路线（2026-12-06 新增，只留指针）

工程与运维路线、早报与晚报的内容改进、以及题材研究框架下的加强项，统一见 docs/ROADMAP_AND_OPS.md（九节）。本节不重复内容，避免两处各说一套。

该文档开头的产品愿景与口号也作为后续取舍的判据：说不清证据的不上版，判断标准始终是盘面而不是两份报告互相印证。

## 26. 主线映射表覆盖缺口（2026-12-06 记，详见 docs/MAINLINE_MAP_GAP.md）

- **影响面：只影响早报**。`src/ai/enricher.py:253` 加载、`:452 _annotate_mainline` → `:461 annotate`，经 `theme_picker` 到 `theme_direction.py:178 format_state`。晚报走 `scripts/mainline_matrix.py` 读 lianban 页面矩阵，**不读本表**。
- **现状**：16 条线、117 个名字，池内有效 **111 个，覆盖率 111/759 = 14.6%**。**6 个名字已失效**：个护小家电、国产芯片、第四代半导体、网络游戏、航天装备、集成电路封测；它们在 `theme_index` 804 名字全集里还在，只查索引看不出来，必须对 `pool.json` 的 `themes` 查。
- **多线规则不用改**：`mainline.py:332 for_theme()` 遍历全部挂线取 `today` 最大，等价于「任意一条命中、报最强」，不存在挂错线被判成没发酵。
- **方案四步**：① `check_mainline_map.py` 失效校验（对 pool 查，有失效非零退出）；② 用 `industry_theme_map.json` 反推候选到 `log/mainline_map_candidates.json`；③ 人工审，每线 20–40 个、每题材最多 2 条；④ 覆盖率 ≥70%（≥532 个题材）。
- **优先级**：晚报按 code join 当天 `gate_shadow` 的 tier 排在扩容之前——一行 join 把闸门验证从 20 天后提前到每天可见，扩容要人工审几百个题材、周期以周计。

## 2026-12-06

### zt_pool 一直是空的（重大 bug，已修）

`data/zt_pool/*.json` 的 `rows` 从建立起就是 0 条。根因：`post_market.py:2216`
按 `name`/`code`/`boards` 取字段，而 `eastmoney.pool()` 直接透传东财原始短名
（`n`/`c`/`lbc`/`zdp`/`ltsz`/`hs`/`fund`/`fbt`/`lbt`/`zbc`/`hybk`），每行都因缺
`name` 被过滤，写出去永远是空数组。已改为短名优先、规范化名兑底，并回补
12-03（88 只）与 12-04（37 只）。

### 主线映射表出表回验

`scripts/audit_mainline_map.py` 新增指标 D：行挂的题材成员 ∩ 当日涨停股 ÷ 矩阵
该行家数。有了 zt_pool 才能真正算。12-04 首跑：零售 5.0（矩阵 1 家、映射解释
5 家，过宽），数字经济(量子科技) 0.273（11 家只解释 3 家，漏挂）。

B、C 两个指标加了中文名归一化（去括号、去概念/板块后缀），B 从 33.9% 升到
39.4%，C 从 4.5% 升到 50%。`data/theme_aliases.json` 是英文别名，对中文变体
无效，未使用。

### 规则版本标记（P0 已完成）

`src/ai/gate_shadow.py:31` 与 `src/processing/focus_ledger.py:32` 各定义
`RULE_VERSION = 1`，写入路径均带 `rule_version`。用手写整数不用 git hash，
理由见 `docs/ROADMAP_AND_OPS.md` 第二节。

### 主线映射表

- `数字经济(量子科技)` 加 R0 括号别名规则，自动挂上「量子科技」1.00
- `低空经济` 池中无同名题材，用无人机 + 飞行汽车(eVTOL) + 通用航空 拼成，
  去重 229 只，预建等矩阵出现
- `check_mainline_map.py` 覆盖率拆为 reachable now（125/759=16.5%）与
  reachable all（170/759=22.4%），dead line 拆 dormant / preseeded

### 待办

- CI 失败通知（P0 另一件，未动）
- zt_pool 回补更早日期；确认 12-05 为何缺失
- 零售 rate 5.0、数字经济(量子科技) rate 0.273 两个信号待处理

## 题材池抓取分层（2026-12-06）

池内 759 个题材、每晚 120 个配额，轮一遍 6 晚；但晚报补涨只从矩阵内的题材取候选，矩阵外抓了也用不上。

| 改动 | 落点 |
|---|---|
| 新增优先级名单生成 | `scripts/build_priority_themes.py`：读 `data/mainline_map.json` 的 lines + 最近一天 `market_history` 的 `kpi._themes`，归一化用 `build_theme_pool._key()`，与抓取端同一份 |
| 排队逻辑加名单分组 | `build_theme_pool.py` 的 `_priority()`：key 从 `(tier, stamp)` 改为 `(tier, grp, stamp)`，grp=0 为名单内 |
| 新增两个参数 | `--priority-file`、`--dry-run` |
| workflow 接线 | `theme-pool.yml` 抓取前先生成名单，生成失败只告警不挡抓取 |

**grp 是第一键、tier 退到第二**（2026-12-06 定）：矩阵内题材的 Top 12 强度序只有重抓时才刷新，刷新节奏比「个别题材成员暂时不全」更值钱。顽固 incomplete（miss_streak ≥ 3，页面自己截断）仍排最后，抓了也补不齐，不占名单内的配额。

验收（2026-12-06 本地）：

- 名单 181 个名字，池内匹配 **170** 个；`--dry-run` 显示 759 个排队里前 30 个全是名单内。
- 未匹配 11 个是 `market_history` 的粗粒度名（芯片、家电、算力等），池内无同名题材，不影响排序。
- `--batch 3` 实跑：抓的是「印制电路板」「消费电子」，无 429、未触发退避；「新名单短于旧名单则保留」的保护逻辑正常。
- `data/priority_themes.json` 每晚生成，不入库（已加 `.gitignore`）。

**名单变短时不再整份丢弃**（2026-12-06 改）：`crawl()` 原逻辑是「新名单比已有短就保留旧名单」并 `continue`，连 `fetched_at` 都不更新——强度序有变化也一并丢掉。现在保留旧成员，只按新的强度序重排前 12 位，并更新 `fetched_at` 让轮转恢复；新进榜但旧名单没有的票从这次抓到的成员里补，补不到就只重排已有那些。没拿到强度序时仍整份保留。`_reorder_by_rank()` 五个用例（重排／补新票／缺新票／空序／空名单）已验。

## 早报候选池全量存档（2026-12-06）

`data/morning_history` 落的是入报的 33 条，筛掉的那几百条当天就没了。但「新闻与盘面共振」问的是另一个方向：某个题材过去几天有没有新闻、连续几天在发酵。一个题材完全可能每天各有两条新闻、条条都不够格进 33 条，累积起来却是最硬的证据——用「今天什么最重要」的横向榜单去回答「这个题材有没有」，是逻辑错配。

| 改动 | 落点 |
|---|---|
| 新增候选池存档 | `src/processing/news_pool.py`：写 `data/news_pool/YYYY-MM-DD.json` |
| 调用点 | `src/orchestrator.py` 4.8 节，紧跟 `write_morning_history`，传 `analyzed_items`（分析过的全量，不是 `important_items`） |
| 不入库 | `.gitignore` 加 `data/news_pool/` |

**只存事实，不存模型产物。** 字段为 `id/title/url/source/profile/author/published_at/score/excerpt`。`excerpt` 取自抓取源自带的 `content`，空白折叠后截断 400 字，没有就留空，**不用模型补**：摘要一旦落盘就成了二手事实，后面所有共振判断都建在模型输出上，出了问题回不到原文。「背景／影响」这类信息属于呈现层，回查命中时让模型读原文现写，不进池子。

`score` 例外地存了，因为它是筛选阶段的既有产物、不是为落盘新生成的；日后算回查命中率时，靠它区分「有新闻但分低没进榜」和「根本没有新闻」。

**保留 14 个自然日，不是 10。** 主线矩阵的 10 天按交易日算，新闻按自然日产生，周末照样有新闻（PQC 案例里卫报报道就落在周六），按 10 个自然日清会先把周末删掉。14 自然日 ≈ 10 个交易日，跨度与矩阵一致，但计数单位不同，别当成两套口径。`prune_news_pool()` 按文件名日期删，不押 mtime。

体积：600 条 × 400 字中文（UTF-8 约 1.2 KB）+ 字段开销，约 **1 MB/天**，14 天约 13 MB。（早前按字符数估的 240 KB/天是错的，中文 UTF-8 是 3 字节。）

验收（2026-12-06 本地，duck-typed 对象；`tools/python` 无 pydantic，未用真实 `ContentItem`）：截断精确 400、无正文留空、空白折叠为单空格、字段齐全、prune 边界正确（11-22 保留、11-20/21 删除）、同日重写幂等。

**未做**：共振判定本身。下一步是以盘面为锚的连续强度序列——题材连续 2 个交易日涨停家数达阈且超额收益为正才进候选，再回查本池。先验阈值在真实数据里站不站得住，站不住则接新闻也是白接。

## 题材连续强度（2026-12-06）

矩阵能说「这条线今天被买了」，说不出「是不是连着第三天被买」。后者才是能不能续的关键，也是共振判定的盘面侧。

| 改动 | 落点 |
|---|---|
| 归一化提为共享模块 | 新建 `src/processing/theme_key.py`：`normalize_theme_name`，从 `scripts/post_market.py` 的 `_norm_theme` 原样搬出 |
| 矩阵端改导入 | `post_market.py:1960` 一带，`_norm_theme = normalize_theme_name` |
| 连续强度计算 | 新建 `src/processing/theme_streak.py`：`compute_streaks` / `load_history` |
| 薄封装 | 新建 `scripts/build_theme_streak.py`，输出 `data/theme_streak.json`，带 `--dry-run` |

**为什么先提归一化。** 实测两天就撞上了：12-03 叫「数字经济」，12-04 叫「数字经济(量子科技)」，同一个题材。不归一化，连续链断在第一天。`theme_key` 与 `build_theme_pool._key` 是两回事：后者只去空白与 XD/ST 前缀，服务于个股名写法差异；前者去括号内容与「概念/板块/指数」后缀，服务于题材名写法差异，不能合并。`post_market` 侧 13 个用例逐字比对旧实现，完全一致。

**用占比，不用绝对家数。** 涨停总数一周内可以从 417 家掉到 37 家，绝对家数跨日不可比。取「该题材涨停家数 / 当日涨停总数」。这同时处理了 PQC 案例里的陷阱：11-27 三未信安 +13.20% 但大盘普涨，单票不能算题材走强，`min_limit_up=2` 直接把这种挡在外面。

阈值初值：`min_limit_up=2`、`min_share_pct=5.0`、`min_days=2`、`window=10`。**均未经真实数据验证**——本地 `data/market_history` 只有 12-03、12-04 两天（git 里也只有这两份），而「连续 N 天」至少要 N+1 天才验得了。结果里带 `days_available` 与 `enough_history`，样本不够时下游应把结论当观察项。

实测（2 天，`enough_history=false`）：连续 2 天的有四个——数字经济(量子科技) 11 家/29.7%、华为概念 5 家/13.5%、芯片 4 家/10.8%、化工 3 家/8.1%。算力 12-03 只占 3.4%，被 5% 阀值断掉。

边界用例 12 条全过：单票不触发、断一天重置、改名合并、占比不足不触发、聚合项不参与、enough_history 两态、窗口截断、缺 `limit_up` 不崩。

**未做**：呈现。共振块将来要**独立成块**，不占现有任何块的名额，也不与主线/活跃混排。接新闻侧的回查也还没接。

**本地跑不起来的原因**：`tools/python` 没装 pydantic，`src/processing/__init__.py` 一导入就失败，`scripts/build_theme_streak.py` 在本地跑不了；上面的用例是直接加载模块文件跑的。线上 CI 有依赖，不受影响。
