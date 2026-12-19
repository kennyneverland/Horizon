# 昨日观点回验模型（Prior Review）

> 名称说明：用户口语中的「训练模型回验」（2026-12-19 确认）即本专项，不是另一件独立事项。

> 用途：记录“让模型重复核验自己昨日观点以优化下次判断”的口径、实现、落盘、验收与待改项。正式生效：2026-12-18 晚报起。代码：`src/processing/prior_review.py`；调用：`scripts/post_market.py:8979-8989`；测试：`tests/test_prior_review_model.py`。

## 一、为什么做

- 昨日晚报的 `signal` 是自然语言，常见“若无法晋级 3 板，则需警惕板块退潮风险”这类否定/风险句；正则只能覆盖少数正向模板，容易把“未晋级”误判成条件未成立。
- 因此把昨日原句与今日已落盘事实交给模型，让模型逐条核对“昨日条件今日是否触发、昨日结论今日是否出现”；数字与题材名仍由代码校验，失败回退页面原有确定性文案，不阻断出报。
- 这是**提示词层的每日回验**，不是模型微调；每两周复盘再把教训回灌 prompt。

## 二、流程与口径

1. `post_market` 先回填上一交易日台账并生成 `payload["prior_result"]`。
2. `prior_review.build_input(payload, prior_result)` 只送昨日原句与今日已落盘事实，不送旧的条件判定，避免锚定错误。
3. 模型（默认 `qwen3.8-flash`，`temperature=0.1`，`max_tokens=2000`）只输出 JSON：`reviews` 数组。
4. 代码逐条校验：题材名一致、状态枚举合法、`review` 非空且 ≤160 字、句中所有数字必须能在输入中找到（按归一化值与绝对值比对）、`triggered` 不得写成“条件未成立”等。
5. 通过则写回原条目的 `ai_review` 并落盘；不通过记入 `rejected`，该条不挂 `ai_review`，页面走旧文案。
6. 不修改 `focus_ledger` 兑现统计；回验只做观点对照，不自动改阈值。

## 三、输入结构（落盘 `input` 快照）

`data/prior_review/{checked_on}.json` 保存当天送给模型的原句与事实快照，便于两周后逐条复核：

- `checked_on`：今日日期；`source_date`：昨日日期。
- `items[]`：
  - `theme`、`bucket`、`signal`（昨日晚报原句）、`stocks`（推荐成员名）。
  - `stock_today[]`：`name`、`pct`、`boards`、`limit_up`（成员今日涨跌幅、连板数、是否涨停）。
  - `theme_today`：`zt_count`、`zt_names`、`sector_pct`、`net_yi`、`in_mainline`、`code_why`（题材今日涨停家数、板块涨幅、主力净额、是否进主线追踪、代码按推荐兑现口径记的依据）。

## 四、模型输出与校验

- 输出：`{"reviews":[{"theme":"...","condition_status":"triggered|not_triggered|unknown","conclusion_status":"occurred|not_occurred|unknown","review":"..."}]}`。
- `review`：一句话、60 字以内为目标（代码上限 160 字），必须同时点明昨日条件今日是否触发、昨日结论今日是否出现，并带关键事实；只能使用输入里的数字与股票名，不得编造、四舍五入或新增。
- 拒绝原因示例：`数字不在输入中：328`（模型把输入里的 `-328.15` 写成 `328`，违反“不得四舍五入/新增数字”）、`模型未返回该题材`、`condition_status 非法`、`review 为空`、`review 过长`、`条件已触发却写成条件未成立`。
- 状态：`ok`（至少一条通过）、`rejected`（全部被拒）、`failed`（模型未返回）、`invalid`（输出结构异常）、`no_items`（无昨日可回验条目）。

## 五、落盘结构

`data/prior_review/{checked_on}.json`：

- `checked_on`、`source_date`、`model`、`status`。
- `reviews[]`：通过校验的条目，含 `theme`、`condition_status`、`conclusion_status`、`review`、`source="model"`。
- `rejected[]`：`{theme, reason}`。
- `errors[]`：模型/调用错误。
- `input`：当天送给模型的完整输入快照（见第三节）。

## 六、2026-12-18 首日结果

- 12-18 晚报首次运行，`checked_on=2026-12-18`、`source_date=2026-12-17`、`status=ok`，**3 条接受、1 条拒绝**。
- 拒绝：`机器人概念`，原因 `数字不在输入中：328`（输入 `theme_today.net_yi=-328.15`，模型写 328）；该条回退确定性文案。
- 已暴露待改项：12-18 输入里 `stock_today[].pct` 全为 `null`，模型回验出现“涨跌数据缺失无法核对溢价”；对应 `docs/TODO_2026-12-18.md` 第 3/19 条（补个股当日行情，把“数据缺失”改“取数失败（已重试）”并告警）。

## 七、与 12-18 晚报审计的待改项

以下均列在 `docs/TODO_2026-12-18.md`，12-18 已发页面不回改，自 12-21 晚报起生效：

- 第 3/19 条：`stock_today` 补个股当日行情（涨跌幅、是否涨停、成交额/量比）；“数据缺失”改“取数失败（已重试）”并加告警；`limit_up` 以行情字段为准。
- 第 1 条：回检结论句写明确方向词（偏多/偏空/中性），按方向词对照当日事实。
- 第 2/18 条：回检模板改为“整体结论 1 条 + 每个观察点/风险各 1 条”，按上期 then 句切分。
- 第 4 条：兑现计数统一取主线追踪口径，同花顺概念口径只作参考并标注。
- 第 5 条：非涨停不写“晋级/溢价”。

## 八、每两周复盘与回灌

- 频率：每两周周末复盘一次；首次窗口 **2027-01-02（周六）—01-03（周日）**，覆盖 2026-12-18 至 2026-12-31 共 10 个交易日；之后每两周顺延。
- 产出：每两周最多提炼 3–5 条教训回灌 prompt；逻辑错误率与观点命中率分开记录，不自动改阈值。
- 依据：`docs/TODO_2026-12-17.md` 第二十四节；`docs/ACCEPT_2026-12-17.md` 第 15–18 节。

## 九、验收与排查入口

- 12-21 晚报验收：`data/prior_review/2026-12-21.json` 的 `input.items[].stock_today[].pct` 不再全空；通过/拒绝条数与页面回验段一致；失败时页面仍出确定性文案。
- 代码：`src/processing/prior_review.py`；测试：`tests/test_prior_review_model.py`（含输入保留、落盘、拒绝编造数字、拒绝条件误写、无 key 回退、页面优先用 ai_review 等）。
- 历史记录：`docs/ACCEPT_2026-12-17.md` 第 15–18 节、`docs/TODO_2026-12-17.md` 第 16–17 节、`docs/PROGRESS.md` 对应 12-18 条目。
