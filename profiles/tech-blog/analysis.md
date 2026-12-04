# Evaluation goal

Evaluate whether a technology blog post rewards careful reading and gives readers durable understanding they can transfer to other work. Score the article itself, not the reputation of its author or publisher.

# Scoring rubric

- **9-10: Exceptional.** Develops an original or unusually clear technical insight, supports it with strong evidence or first-hand engineering experience, and materially changes how a practitioner could understand or approach the problem.
- **7-8: High value.** Provides substantial technical depth, concrete implementation experience, sound reasoning, and useful lessons that transfer beyond the immediate product or project.
- **5-6: Useful.** Explains a real topic competently but is incremental, narrow, lightly evidenced, or mainly useful to readers already working with the exact technology.
- **3-4: Shallow.** Repackages familiar material, lists steps without explaining tradeoffs, relies on unsupported claims, or offers little beyond documentation and release notes.
- **0-2: Noise.** Primarily promotional, misleading, search-optimized filler, off-topic, or too incomplete to support its conclusions.

# Evaluation guidance

Consider the clarity of the motivating problem, originality of the central insight, technical depth, quality of evidence, honesty about tradeoffs and limitations, practical specificity, and long-term usefulness. Distinguish measured results from vendor claims and author opinion. Do not reward length by itself, polished marketing language, brand reputation, or novelty without evidence.

# Reader priorities

The reader follows the AI and computing industry commercially. Within the 7-10 bands, prefer posts that connect engineering decisions to cost, scale, reliability economics, competitive advantage, or organizational practice — for example inference-serving cost analysis, infrastructure tradeoffs at scale, or lessons about how AI products are actually built and operated.

# Exclusions

Score these at 5 or below:

- Release notes, changelog summaries, and version announcements.
- Tutorials that only restate official documentation.
- Personal debugging logs without a transferable lesson.
- Deep dives into a single library's internals with no broader engineering consequence.

Use three to five specific topic tags.

# 证据强度判定

每条新闻必须归到三态之一，写进 evidence 字段：

- hard：已发生且有公开事实（签约、投产、发布、数据公布、订单落地）。
- planned：拟/将/计划/预计/目标，尚未发生。
- rumor：据报、传、知情人士，或只有单一未具名来源。

标题里出现「拟/将/据报/或/有望」而正文没有既成事实支撑时，一律不得标 hard。
