# 主线映射表覆盖缺口（交接文档）

> 对象：`data/mainline_map.json`。一句话结论：**这个表从建立至今没扩过，题材池 759 个题材里只有 111 个能挂上产业线（14.6%），另有 6 个名字已失效，其余只能不带主线状态。** 本文记录影响面、起因、必要性、当时考量、现状与下一步方案。

## 一、影响面：只影响早报，不影响晚报

两条线用的不是同一份数据，这一点必须先分清，否则会修错地方。

**早报——受影响，且是直接受影响。**

链路（全部可核）：

1. `src/ai/enricher.py:253` 启动时 `self._mainline = load_mainline_state()`，注释写明「The daily mainline matrix rides along with it: which industry line each theme belongs to, and how many limit-ups that line had at the last close.」
2. `enricher.py:452 _annotate_mainline()` → `:461 self._mainline.annotate(theme)`，给每条新闻的 `ashare_themes` 逐个挂上 `mainline` 字段。
3. `enricher.py:268` 把同一个 state 传给 `ThemePicker(ai_client, mainline=self._mainline)`。
4. `src/ai/theme_direction.py:29` 引入 `format_state`，`:178 tag = format_state(theme.get("mainline"))`，把「主线X 涨停N」写进 prompt。

`enricher.py:255` 的注释把为什么要这个字段说得很直：**「早报在开盘前跑，自己没有盘面；这条窗口回答的是『哪条线还在发酵』，而不是『哪条新闻最响』。」**

所以映射表覆盖多少，直接决定早报里有多少题材能带上盘面强度。现在 85.4% 的题材拿不到这个字段。

**晚报——不受影响。**

晚报 `scripts/post_market.py:52` 用的是 `from mainline_matrix import build as build_matrix`，即 `scripts/mainline_matrix.py`——它直接读 lianban `mainline.html` 页面渲染出的矩阵（十日、十八行、每格涨停数），不读 `mainline_map.json`。全文检索 `mainline_matrix.py` 也没有任何 `mainline_map` 引用。

晚报里出现的「主线强攻」「优选蓄势」是 lianban 页面的筛选面板名（`post_market.py:106 FILTER_PANES`），与本文讨论的产业线映射是两回事。

**一句话：这个缺口是早报的，晚报的矩阵是现成的页面数据，不缺。**

## 二、起因

2026-12-05 查早报里题材的主线状态为何大面积缺失时定位到：问题不在代码，在映射表。当时口径是「题材池 353 个题材，只有 76 个（21.5%）能映射到某条产业线」，其余查矩阵必然返回空。

代码本身是通的：`MainlineState.for_theme()` 按名字查 `_line_of`，查到就返回该线的当日状态，查不到返回 `None`。所以能不能用，完全取决于题材名在不在 `data/mainline_map.json` 的 `lines` 里。

## 三、为什么必须补（必要性）

主线状态是「这个题材今天是不是在风口上」的唯一客观依据。`line_state()` 给出的是一组可核对的盘面数字：

- `today` 当日该线涨停家数
- `prev` 前一日、`base3` 前三个交易日均值、`delta3` 相对基准的增量
- `sum10` 十日累计、`streak` 连续有涨停的天数
- `hot` 页面自带的高热标记

没有这组数字，早报判断题材强弱只能靠新闻措辞，而这正是要避免的：市场炒的是题材与业绩预期，不是新闻语气。一个题材有没有资金真金白银在做，涨停家数和连续性是最直接的可核对证据。

覆盖率 14.6% 意味着**八成半的题材在早报里没有盘面强度可言**。池子越大，这个比例越差；而表里已有 6 个名字在池内查无此题材，静默失效已经开始。

## 四、当时的考量

1. **为什么没扩**：这是数据维护，不是代码问题。117 个题材名是逐条手工挑的，扩到 700 个等于重做一遍，当时优先级排在了主营闸门、影子记录、四档定稿之后。
2. **一个题材能挂多条线时怎么办**：当时的实现取「当日涨停数最多」的那条，担心扩表后同一题材挂错线会被判成没发酵，所以提过要不要改成「任意一条命中即可」。
3. **表的自我定位**：`mainline_map.json` 的 `note` 写着「题材库新增题材时不必改这里，未覆盖的题材只是没有主线状态」——设计上把它当成可选项，不是必填项。这个定位直接导致它长期不维护。

## 五、目前现状（2026-12-06 实测）

| 项 | 当时（12-05） | 现在（12-06） |
|---|---|---|
| 产业线条数 | — | **16 条** |
| 题材名 | 117 个 | **117 个（池内有效 111 个，6 个已失效）** |
| 跨线重复挂载 | — | 3 个（合计 120 条挂载） |
| 题材池规模 | 353 | **759**（`pool.json` theme_count，active 也是 759） |
| 覆盖率 | 76/353 = 21.5% | **111/759 = 14.6%** |
| 名字有效性 | — | **6 个已失效**：个护小家电、国产芯片、第四代半导体、网络游戏、航天装备、集成电路封测 |

16 条线分别是：算力、家电、芯片、PCB、电源、通信、机器人、光伏、AI应用、端侧AI、商业航天、文化传媒、光通信、零售、游戏、农业。

**代码现状**（`src/processing/mainline.py`）：

- `:332 for_theme(name)`：取该题材挂的所有线，逐条调 `line_state()`，`:341` 用 `state["today"] > best["today"]` 取涨停数最大的。
- `:353 annotate(theme)`：有状态才写 `theme["mainline"]`，无状态**不写该键**，下游拿到的是「没有这个字段」而不是「值为空」。
- `:37 TOTAL_LABEL = "当日涨停"`：页面侧边十八行里有非产业线行（当日涨停、公司事件类），不参与映射。

**关于当时纠结的多线规则，结论是不用改**：`for_theme()` 是遍历全部挂线取最大值，不是只认第一条。只要任意一条线当天有涨停就会命中，并报最强的那条——等价于「任意一条命中、报最强」。当时担心的「因为挂错线被判成没发酵」不会发生，真正的瓶颈只有覆盖率。

**文档零记录**：`PROGRESS.md`、`HANDOFF_GATE.md`、`ROADMAP_AND_OPS.md`、`NEW_ASSISTANT_BRIEF.md` 全文检索「117」「映射表」「上卷」「主线映射」，只命中一条无关的「十日发酵窗口」。这个缺口从提出到现在没进过任何交接文档，是它被遗忘的直接原因。本文档即补这一条。

## 六、下一步执行方案

按「先校验、再反推、后审词」四步走，不手工写 687 个题材。

### 第 1 步：先加失效校验（半天，优先级最高）

**已经失效了 6 个，不是将来时。** 117 个名字里有 6 个在 `pool.json` 里查无此题材：个护小家电、国产芯片、第四代半导体、网络游戏、航天装备、集成电路封测。它们在 `theme_index` 的 804 名字全集里还找得到，所以只查索引看不出问题——校验必须对 `pool.json` 的 `themes` 键查。

新建 `scripts/check_mainline_map.py`，做三件事：

1. 读 `data/mainline_map.json` 与 `data/theme_pool/pool.json` 的 `themes` 键（不用 `theme_index`，它是名字全集，会漏掉已下架但索引里还在的题材）。
2. 输出：`lines` 数、`themes` 数、池内命中数、失效名单、覆盖率（分母取 `theme_count`）。
3. 有失效就非零退出；同时打印覆盖率，作为后续扩容的基线。

挂到 `workflow_contract.py` 或单独一个 workflow，让它成为 CI 的第一道卡口。这条比扩容更便宜，而且能防止已有覆盖继续流失。

### 第 2 步：用现成数据反推候选（半天）

`data/industry_theme_map.json`（1.79 MB）已经有「东财行业 ↔ 题材」的共现关系和 `share`、`rev_share`、`hit`。新建 `scripts/build_mainline_candidates.py`：

1. 给 16 条线各定义一个「代表行业集合」（芯片→半导体、元件；光伏→光伏设备；通信→通信设备……），行业名取东财三级，`-` 拆段后一至三级都收。
2. 对每个题材，看它在 `industry_theme_map` 里的行业分布，命中代表行业集合且 `share` 达阈值的，挂到该线。
3. 输出到 `log/mainline_map_candidates.json`，每条带 `theme / line / hit / share / rev_share / 来源行业`，**不直接改正式表**。

这条路子和主营词典「先挖词、后审词」是同一套：机器出候选，人只做减法。

### 第 3 步：人工审，宁缺勿滥（1–2 小时）

每条线 20–40 个题材，只保留主营或概念真对应的。挂错线比没挂更糟——会给出错误的发酵强度，比「没有数据」更有害。审核规则：

- 一个题材最多挂 2 条线，避免到处都是「算力」。
- 跨线重复的（如「通信线缆及配套」同时在通信和光通信）保留，取 max 的规则能处理。
- 纯行为类题材（基金增仓、社保新进）不挂，它们不是产业线。

### 第 4 步：验收

- 覆盖率目标 **≥70%**（≥532 个题材有主线状态，分母 759）。不追 100%，剩下的多是概念类，本来就没有对应产业线。
- 抽查 20 个新挂题材，逐个人工确认线归属。
- 跑一次全池 `for_theme()`，统计有状态/无状态的比例，与候选表预期对得上。

### 不要做的事

- 不改 `for_theme()` 的取 max 规则。
- 不改 `mainline_map.json` 的 `{version, note, lines}` 结构，加载器不用动。
- 不把这张表和 `theme_crosswalk.json`（月更、自动生成）混在一起——前者是手工维护的产业归类，后者是机器共现，两者口径不同。

### 预期收益

早报里有主线状态的题材从 111/759（14.6%）到 70%，意味着多数新闻条目的题材能带上「当日涨停 N、连续 M 天、是否过热」，早报判断从「新闻语气」转向「盘面强度」。这是早报里性价比最高的一项数据补齐。

## 七、风险

| 风险 | 后果 | 应对 |
|---|---|---|
| lianban 题材改名 | 映射静默失效，无报错 | 第 1 步的校验 |
| 挂错线 | 给出错误发酵强度，比缺失更有害 | 人工审 + 每题材最多 2 条线 |
| 一次挂太多 | 几乎每个题材都显示「算力涨停 22」，失去区分度 | 每线 20–40 个上限 |
| 只扩不验 | 覆盖率上去了，但没人知道准不准 | 抽查 20 个 + 覆盖率脚本 |

## 八、相关位置

- 映射表：`data/mainline_map.json`
- 快照：`data/mainline_snapshot.json`（lianban.net/mainline.html，每日刷新）
- 状态与标注：`src/processing/mainline.py`（`MainlineState`、`line_state`、`for_theme`、`annotate`、`load_state`）
- 早报消费端：`src/ai/enricher.py:253/452/461`、`src/ai/theme_picker.py`、`src/ai/theme_direction.py:178`
- 晚报消费端：`scripts/post_market.py:52` + `scripts/mainline_matrix.py`（不读本表）
- 可复用的行业共现：`data/industry_theme_map.json`（`build_industry_theme_map.py`）
- 题材名全集：`data/theme_index.json.gz.b64` 四片拼接（`.b64` + `.p2` + `.p3` + `.p4`），base64 解码后 **zlib** 解压
