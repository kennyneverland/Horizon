# 2026-12-15 晚报内容质量审计处置记录

第三方对 2026-12-15 已发布晚报页面出审计：P0 2 项、P1 6 项、P2 4 项，结论不通过。本记录逐条列处置；已发布页面不回改，改动从下一期（12-16）晚报起生效。

## 逐条处置

| 编号 | 审计现象 | 处置 | 落点 |
| --- | --- | --- | --- |
| P0-1 | 昨日回验引用了 12-14 页面不存在的信号 | 台账落盘只记页面展示的推荐：主线/活跃按当日成员过滤，主线只有补涨的题材 shown=false 且不存 signal；次日回验跳过 shown=false；12-15 台账同步补齐标记 | src/processing/focus_ledger.py、data/focus_ledger/2026-12.jsonl |
| P0-2 | 标题「冰点期宽度修复」与涨跌比 40.0%（前值 69.1%）方向相反 | 新增标题校验：涨跌比较前值下降时，标题含修复/回升/回暖/反弹 一律改写（宽度修复→宽度走弱） | scripts/post_market.py::_validate_headline |
| P1-3 | 面板「较昨日」连板 14，正文「15 减至 6」 | 昨日值统一取上一期页面冻结 kpi（data/market_history/<prev>.json），再叠东财回算 | scripts/post_market.py::_frozen_kpi、breadth_prev |
| P1-4 | 机器人概念同一页出现 13 家与 14 家 | 池未收录涨停单独存 bonus，不再加到题材家数；页面另起标签「另有 N 只涨停（池未收录）」 | scripts/post_market_page.py::_theme_meta/_focus_html |
| P1-5 | 已涨停票信号仍写「若晋级首板」、板数写错 | 池内票 signal 的（首板）/（N连板）按涨停池实际板数修正；「晋级首板」改为「继续晋级」；修正留痕 board_claims_fixed | scripts/post_market.py::_prune_focus_signal_names |
| P1-6 | 首板票 note 写「昨日已封板」「今日看溢价」 | 新增 note 清洗：首板票删「昨日已封板」，「今日看溢价/承接」改「明日看溢价/承接」 | scripts/post_market.py::_sanitize_focus_notes |
| P1-7 | 隔日回验「机器人 0 家」与主线追踪 13 家同名不同表 | 与主线矩阵同名的题材标「（早报名单）」，并加小注说明与主线追踪成员表不同、家数不可直接对比 | scripts/post_market_page.py::_theme_next_day_html |
| P1-8 | 12-14 昨日推荐算 9 个，把只在「主线低位补涨」出现的电力也算进推荐 | 台账只把页面「明日关注」展示的题材计入兑现分母；补涨单列 pullback_only，页面注明「不纳入上方兑现统计」 | src/processing/focus_ledger.py、scripts/post_market.py::_prior_result、scripts/post_market_page.py::_prior_result_html |
| P2-9 | 成交额数值与审计引用值不一致 | 未改。本地冻结行情 12-15 成交额 13,515.5 亿元（页面取 1.35 万亿元），审计引用 13,605 亿元，差约 0.7%，属数据源口径差；页面维持单一数据源，不混用两套口径 | 仅记录差异 |
| P2-10 | 资金面归因出现「存量搬家」结论化措辞 | SUMMARY_PROMPT 资金面改为先列事实；成交额较前一日下降只写缩量，不写「存量搬家」 | scripts/post_market.py 提示词 |
| P2-11 | 共振计数分项与合计对不上 | 计数改写为「盘面连续 N 个：两侧都有证据 a 个，仅盘面 b 个（新闻方向相反 x、未找到相关报道 y、有报道但未成共振 z），盘面未过资金关 d，未判定 u」；修正「新闻方向相反」同时被计入「未找到相关报道」的重复计数，各分项互斥且合计等于盘面连续数 | scripts/post_market_page.py::_resonance_html |
| P2-12 | 隔日回验把早报筛除后走强直接写成结论 | 放大条目加注「属早报筛除后走强，记为漏报线索，连续 3 日累积后再校准阈值」 | scripts/post_market_page.py::_theme_next_day_html |

## 口径说明

- **同一指标只出现一个值**：题材涨停家数只引用主线追踪家数；池未收录涨停只作附注，不进家数、不进全市场涨停合计；昨日值只取上一期冻结快照。
- **回验只评读者看到的推荐**：页面「明日关注」展示的题材才进兑现统计；只在「主线低位补涨」出现的题材单列，不进分母。12-15 台账中天然气（仅补涨）已标 shown=false，12-16 晚报昨日推荐兑现只评 机器人概念 / 芯片 / 特高压。
- **不同源不互证**：成交额口径差保留记录，不改页面数值。

## 验收

- 新增 tests/test_audit_1215_pm.py 16 条，覆盖上述 P0/P1/P2 各项；tests/test_third_party_audit_1215.py 中「池未收录涨停计入题材家数」的旧断言按 P1-4 新口径更新（行为变更，非放宽）。
- 全量测试通过；scripts/version_table.py --check 一致。
- 生效范围：下一期晚报起；2026-12-15 已发布页面不回改、未重推。
