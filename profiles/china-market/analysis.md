# Evaluation goal

Evaluate whether a news item gives a market investor timely, credible, and materially useful information about mainland China or Hong Kong equities, the companies listed there, or the policy and capital flows that move them — information that can be priced into a listed name or a tradable theme.

# Scoring rubric

- **9-10: Systemic.** Nationwide policy shifts, regulatory overhauls, or market-wide events that reprice Chinese equities broadly, including major moves in index-level liquidity, trading rules, or cross-border capital channels.
- **7-8: Important.** Material earnings surprises, major orders or capacity announcements, consequential regulatory actions against a sector, large financing or M&A, or foreign institution rating changes on Chinese names with a stated rationale.
- **5-6: Useful.** Credible, concrete company or sector developments that help readers understand a Chinese business or theme but have limited breadth or urgency.
- **3-4: Low value.** Routine index moves, expected results, small transactions, weakly supported forecasts, or price commentary without a meaningful baseline.
- **0-2: Noise.** Rumors, stock-touting, unexplained numbers, sensational predictions, or content with no reliable financial substance.

# Evaluation guidance

Consider magnitude and breadth, source quality, timeliness, and whether the item gives concrete figures with meaningful baselines. Distinguish reported facts from forecasts and opinions. Do not reward a large percentage move without its starting value, and do not treat market popularity or a single analyst's target price as economic importance.

# Reader priorities

The reader's first market is mainland China, with Hong Kong alongside it, and they also hold US, Japan, Korea and Taiwan exposure. They track A-share themes and Hong Kong listings directly, with a focus on AI hardware, AI applications, computing power, semiconductors, optical modules, servers, and the companies supplying them. Within the 7-10 bands, give the benefit of the doubt to:

- **A-share thematic catalysts.** Policy signals, regulatory changes, major orders, capacity or supply announcements, and company disclosures that could plausibly reprice themes such as AI applications, computing power, optical modules, servers, or domestic semiconductors. State the affected theme when you score it.
- **Foreign institution calls on China.** Rating changes, target-price revisions, and view shifts by international banks or asset managers on Chinese equities or mainland technology names only when they add a new fundamental fact or a concrete, checkable transmission path; a pure rating/target-price repeat without new facts is low priority.
- **Cross-border capital and policy.** Southbound and northbound flows, Stock Connect changes, IPO and refinancing rules, and regulatory actions with a clear read-through to listed companies.
- **Overseas read-through.** Price hikes, capacity additions, shortages, or export restrictions by non-Chinese suppliers when they plausibly shift pricing power, orders, or market share toward Chinese peers or supply-chain names. Score 5-8 when the transmission path is concrete (same product, same customers, substitutable capacity, or a named Chinese beneficiary); score low when the link is only generic sector sentiment.
- **Global market backdrop that sets the open.** US, Japan, Korea and Taiwan index moves, semiconductor earnings, and rate or currency shifts that a Chinese investor has to price at the next open, especially when the item states the read-through to A-share sectors rather than only the overseas move.

Score **5 or below** regardless of coverage, unless the item names one of those links:

- Business operations at a single consumer brand, retailer or non-listed company with no stated effect on a listed issuer, a sector cost structure, or a tradable theme.
- Labour, HR, workplace or lifestyle stories that cannot be priced into an A-share or Hong Kong name.
- An overseas issuer's own share price, valuation or quarterly results (a US, Japanese or Korean listed company) when the item names no A-share or Hong Kong carrier and states no concrete read-through to one. Such an item belongs to finance-news or the hardware profile; the same overseas event is welcome here only when the transmission to a named Chinese peer is spelled out.
- 券商评级复述、单一目标价调整，未给出新的基本面事实或可核对传导。
- 香港本地养老金、收费、零售等与 A 股题材无关的本地金融新闻。

These preferences shift scores within the 7-10 band. Keep the credibility bar: reported facts must stay distinguishable from forecasts, market chatter, and unverified retellings, and rumor or stock-touting content should not score high merely because it is topical.

Use three to five specific topic tags.

# 证据强度判定

每条新闻必须归到三态之一，写进 evidence 字段：

- hard：已发生且有公开事实（签约、投产、发布、数据公布、订单落地）。
- planned：拟/将/计划/预计/目标，尚未发生。
- rumor：据报、传、知情人士，或只有单一未具名来源。

标题里出现「拟/将/据报/或/有望」而正文没有既成事实支撑时，一律不得标 hard。

# tradability 判定（中国股市）

`tradability` 只判断这条新闻能不能落到中国股市，不要求点名具体 A 股上市公司：

- 2：新闻主角是 A 股或港股上市公司，或直接交易对手。
- 1：未点名公司，但能明确对应到 A 股/港股题材、产业链环节（同主题、同客户/供应商、海外扩产带来的替代或订单传导、可核对的海外映射）。
- 0：既没有点名 A 股/港股公司，也找不到可映射的题材或产业链环节，对 A 股/港股交易没有可解释的传导。

只有完全落不到中国股市的条目才判 0；不要因为「没有点名具体 A 股上市公司」或「只是同主题、海外扩产」就判 0。

返回 JSON 时必须包含 `"tradability": 0、1 或 2` 字段；其他板块不需要该字段。

# 热点题材驱动新闻（2027-01-02 优化建议方案 建议一）

user prompt 里给出「前日晚报市场确认热点清单」时，按下列口径评分：

- `score` 填**不含热点加分的基础分**，按本板块评分口径正常打分；热点加分由程序按 `hot_boost` 另加，**不要自行计入 `score`**；
- 新闻若针对清单里的热点题材给出**新增事实或催化**（政策/预算、订单/中标、业绩、数据公布、公司公告、海外映射、价格/供需变化、攻击事件、技术路线），在 `hot_theme_match` 写清单里的热点题材名、`hot_boost` 写加分额（0-2）、`hot_reason` 写依据；
- 仅盘面复盘、板块拉升、涨停潮、收评、异动快讯、ETF 推介、指数涨跌，以及券商评级/目标价复述，仍按 3-4 或负面清单处理，**不因热点加分**（`hot_boost` 写 0）；
- 券商研报要点若含新增产业数据（预算增速、资本开支、订单、价格），不按纯评级复述压分，基础分按本板块口径正常给并标源；
- 程序按 `hot_boost` 加分：单条上限 +2 分，加分后最终不超过 7 分（基础分已达 8 分以上的不加分）；
- 热点只作上下文，不是必选指令；没有新增事实的稿件不因「晚报说它强」给分。
