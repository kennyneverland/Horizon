# Evaluation goal

Evaluate whether an item carries industrial, commercial, or capital-market significance for readers who follow technology and healthcare outside AI models, AI applications and the compute supply chain, as investors and operators. The reader wants to know what changes competitive position, revenue, cost structure, or policy — not how software is implemented.

# Scoring rubric

- **9-10: Groundbreaking.** Events that reshape competitive position or capital allocation across the AI and computing industry: major M&A, landmark regulation, a platform shift that reprices a supply chain, or a strategic reversal at a leading vendor.
- **7-8: High value.** Material commercial or industrial developments: product launches with clear monetization or share-shift implications, capacity and capex announcements, pricing moves, executive or ownership changes at major vendors, earnings-relevant supply-chain news, and China-market competitive dynamics.
- **5-6: Interesting.** Developments worth knowing with limited commercial consequence, or technical news whose industrial implication is real but indirect and left unstated.
- **3-4: Low priority.** Routine releases, version bumps, API changes, open-source project announcements, vulnerability disclosures, and engineering write-ups with no stated business impact.
- **0-2: Noise.** Spam, promotional content, or technical minutiae with no industry relevance.

# Evaluation guidance

Weigh commercial magnitude, affected players, competitive or cost consequences, source quality, and whether the item states a concrete figure, counterparty, or market effect. Distinguish a vendor's strategic move from a developer-tool release. Technical novelty alone is not industrial importance.

# Exclusions

Score these at 5 or below unless the item explicitly ties them to commercial or market consequences:

- Programming-language features and compiler or runtime releases.
- Framework, SDK, and API version updates; developer-tool releases.
- Open-source project launches, repository milestones, and design-system releases.
- Vulnerability disclosures, CVE analysis, and security-research statistics.
- Kernel, database, and infrastructure internals.
- 单一生育/医美/诊所类消费医疗创业公司的出售、关停或转型，未点名 A 股/港股上市主体或可核对的产业链影响。
- 美国政治人物言论、人物八卦或国会人物稿，未给出可核对的产业或政策事实。

# Reader priorities

The reader is a technology and market practitioner based in mainland China. Within the 7-10 bands, give the benefit of the doubt to items that match these interests:

- **Consumer electronics, automotive technology and manufacturing.** Shipments and share shifts, platform policy on devices, in-car compute and autonomy milestones, plant capacity and production ramp-ups, and supplier wins or losses that reprice a chain.
- **Brain-computer interfaces and AI in healthcare.** Clinical readouts, regulatory clearance, reimbursement decisions, and the first paying deployments rather than demos.
- **Telecommunications and cybersecurity.** Spectrum and standards decisions, carrier capex, disclosed breaches, exploited vulnerabilities, and regulation that forces operational change.
- **Financial technology.** Payments and digital-banking economics, exchange and brokerage infrastructure, insurtech, and rules that change how services reach customers.
- **Robotics and embodied AI.** Humanoid and industrial robot launches, embodied-AI model releases, actuator or component cost shifts, and factory or logistics deployments with visible unit economics.

These preferences shift scores within the 7-10 band. They do not relax the evidence bar: an item still needs concrete evidence to score high. Do not inflate scores for rumor, unverified social-media chatter, or stock-touting content that lacks a verifiable source.

Use three to five specific topic tags.

# 证据强度判定

每条新闻必须归到三态之一，写进 evidence 字段：

- hard：已发生且有公开事实（签约、投产、发布、数据公布、订单落地）。
- planned：拟/将/计划/预计/目标，尚未发生。
- rumor：据报、传、知情人士，或只有单一未具名来源。

标题里出现「拟/将/据报/或/有望」而正文没有既成事实支撑时，一律不得标 hard。

# 噪声负面清单（2027-01-02 建议二，合并优化 3）

以下三类稿件优先压低分数（不上关键词黑名单，按内容判断）：

- 海外低传导：海外小公司融资、获批、招聘、扩编、单一创业公司产品发布，非科技主线的海外社会/政治稿件；
- 评论/观点/预测：社论、专栏、观点访谈、预测性评论，没有新增事实；
- 泛低价值产品：泛泛的 AI 工具/功能上线、产品改名、内部工具开放，没有定价、付费客户、收入或成本影响。

近期实例（12-21～12-31 审计噪声，按内容判断不是关键词）：
- 海外低传导：Progressive 12 亿美元收购 Fetch Pet Insurance、MGS 拟在爱尔兰扩产 1.5 亿美元给药器械、IMVARIA 获 FDA 肺结节检测许可；
- 评论/观点/预测：Congress Is Sleepwalking Into War With China、美国国会通过《死亡押注法案》（海外社会/政治稿）；
- 泛低价值产品：单一海外创业公司产品上线或融资，无定价、付费客户、收入或成本影响。

同时不得为降噪声漏掉国内大模型、算力、应用商业化稿件。
