# 主营闸门交接说明（2026-12-05）

> 最新交接入口见 `docs/HANDOFF_2026-12-18.md`；本文件保留主营闸门口径、本地环境沿革与踩坑，不重读历史对话。

## 一、四档口径（已定稿，不再调参）

- **benefit**：主营字符串命中题材词表
- **carrier**：词不中，但个股行业在题材主导行业集合内（需资金证据才能晋级）
- **drop**：词不中，行业有值但不在集合内
- **unknown**：行业缺失（当前为 0）

**主导行业参数：按占比降序累加覆盖到 50%，最多取 3 个行业。**

参数对比（tot 12465，顺序 benefit/carrier/drop/unknown）：

- 30% 单一主导 → 30.8 / 25.5 / 18.2 / 25.5
- 60% / 4 个 → 30.8 / 42.5 / 26.8 / 0
- **50% / 3 个（采用）→ 30.8 / 37.8 / 31.4 / 0**

## 二、数据现状（2026-12-05 收盘后）

- 行业分类：`log/industry_em.json`，5383/5383 全覆盖，字段 em（东财三级）/csrc（证监会）
- 主营构成：`log/member_profiles_audit.json`，5381/5383 有值（99.96%），全部 emweb 口径
- 题材词表：`data/theme_keywords.json` 633 组（version 3）；人工别名 `data/theme_keywords_manual.json` 37 组
- 题材池：`data/theme_pool/pool.json`，759 题材、5383 成员
- 备份：`data/cache_backup/` 下均有副本（含旧的 push2 版本 `log/member_profiles_push2.bak.json`）

## 三、脚本清单

- `scripts/mine_theme_terms.py`：从主营抽题材词表（整段产品名，同一题材至少 2 家共现）
- `scripts/fetch_industry_em.py`：东财 datacenter 拉全市场行业（50 页）
- `scripts/refetch_all.py`：emweb 拉主营，支持区间参数，自动跳过已有代码
- `scripts/industry_audit.py`：四档回测统计
- `scripts/gate_shadow.py`：影子模式薄封装（sys.path 注入后 `from src.ai.gate_shadow import *`，20 行）；实现与常量在 `src/ai/gate_shadow.py`，提供 build / tops / classify / record / main

## 三之二、早报与晚报状态（交接必读，原因见 PROGRESS）

### 早报 · 已完成

- MEMBER_RANK_PROMPT：前 12 只按近 3 月强度 top12，第 13 只起按代码序
- 消费端三档门槛：_tier_of / _board_theme_map / prompt 说明，6 例测试通过
- 题材池改每晚三趟 x40（22:00 / 22:55 / 23:50，UTC 14:00 / 14:55 / 15:50）
- 新增 theme-crosswalk.yml：每周日北京 10:00 + guard 判月未
- 删除 theme-pool-boost.yml
- build_theme_pool.py 加新增/下架统计（new_themes / retired，RETIRED_AFTER=3，缩水保护），7 例验证通过

### 早报 · 待优化

- 主营闸门接入选股流程（见本文件第四节）
- 桥接全量跑前：indent=1 改紧凑；--top 200 改为按题材截或不截
- 北交所行情在 _quote_extras 仍按 sz 拼接（既有边界，未修）

### 晚报 · 已完成

- ledger 补 gain60 与 from_high60
- 监管异动从降权改为直接剔除

### 晚报 · 待验证（周一 12-07）

- 早报三态分布是否正常；核验块是否真输出；长图标签是否消失
- 晚报端到端：data/verify/ 首份 + from_high / 题材闸门 / fund_note / verify 四行日志
- board_in／board_out 已落盘（2026-12-03、12-04 两份均含各 8 条；post_market.py:2183-2184 写入、:2109 `_save_market_history` 落盘）；board_theme_map 已生效（:2326 定义、:2785 写入 payload，tests/test_board_theme_map.py 6 例），**对照表 data/theme_crosswalk.json 的 by_theme 2026-12-06 已重建到 360/759 个题材**（汽车、智能驾驶、电力设备、小米概念、新材料、基金增仓、化学制品、食品饮料），池子 759 个，其余 399 个仍进 unmatched，根因是 stock_concepts 只覆盖 1411 只股票，不是 crosswalk 逻辑。

完整表述见 docs/PROGRESS.md 的「早报与晚报状态汇总」一节。


### 早报晚报关系与选股原则（硬约束，来源：用户纠正）

- **早报与晚报必须相互反哺，但不得自洽**：晚报用真实盘面反向校准早报；早报不得变成晚报复述，两者不得互相印证形成闭环
- 判断标准：D+1 回填与盘面是否一致，而非早报与晚报说法是否一致
- **市场炒作的是题材与业绩预期，不是过往营收**：不得以历史营收、绩优蓝筹作为默认优先
- 主营闸门只回答「是否在做题材相关的事」，不回答「过去赚不赚钱」；这也是只分档不剔除的底层原因
- 配套：carrier 每题材最多 2 只且需资金证据；任一项连续 3 个交易日触发或 20 日均值触发，才退回只保留行业一级；上线先跑影子模式

完整表述见 docs/PROGRESS.md 的「用户纠正的判断错误」一节。

## 四、下一步（2026-12-06 更新：原「约 10 分钟」清单已完成）

### 已完成，勿重做

- 接入点：`src/orchestrator.py:1455` 的 `self._record_gate_shadow(items)`，方法体 1458–1485，record 导入在 1479，取 `metadata['ashare_themes'][*]['members']` 的六位代码，日期用北京时间（c58a70f）
- 实现迁到 `src/ai/gate_shadow.py`（唯一实现，`ROOT = parents[2]`），`scripts/gate_shadow.py` 改为薄封装
- 0 codes 会打一行 `Gate shadow: 0 codes, skipped`（orchestrator.py:1476），不再静默
- `log/gate_shadow.jsonl` **已改回入库**（2026-12-06，见 PROGRESS §22）：runner 销毁即丢，年增量不到 5 万行，由 `daily-summary.yml:152` 随归档提交；早期「不入库」的决定作废，历史在 caa33d8／ca4a761

### 口径（2026-12-05 定，勿再改）

影子记录对象是**当日资讯题材关联票池**（A 口径），不是早报上版的那 5 只。回填结论只能判断「闸门分档是否区分了强弱」，不能判断「上版票表现」；A 的 drop 多是资讯题材里的冷门票，B 的 drop 是可能上版却被降档的热门票，两者结论方向相反。

### 下一步

1. 周一 12-07 首跑，按 `docs/MONDAY_CHECKLIST.md` 逐条验收（N/M 一致、tier unknown 为 0、行数不该到万级、board_theme_map 的 unmatched 占比、空值不写 0）
2. 15–20 个交易日后回填 D+1／D+3／gain10，比较 drop 档是否真的跑输 benefit；若 drop 不跑输，说明闸门无效，退回只保留行业一级

## 五、踩坑记录（勿重复）

- 东财 push2.eastmoney.com 对本地与云端 IP 均返回 502，不要重试。改用 datacenter.eastmoney.com（行业）与 emweb.securities.eastmoney.com（主营），两者均可用
- Windows 命令行 -c 中：中文可写，但竖线、大于号、与号、等号、反引号会破坏解析；含这些字符的字符串用 chr() 拼
- 抓取脚本必须「拿到数据才写、与旧缓存合并」，曾因空结果写回覆盖掉 2373 条行业数据
- **中文检索不要用 findstr**：无 BOM 的 UTF-8 中文文件会被它判成二进制直接跳过；`findstr /S` 配通配符路径（`src\*.py`）也会漏。曾因此把 `gain10`（price_stage.py:164-171）与 `board_in`／`board_out`（post_market.py:2183-2184）误判为“零命中”。中文检索统一用 python 遍历文件；搜不到不等于不存在，要换工具复验
- git push 被 CI 提交挡下时，先 pull --no-rebase origin main 再推
- **版本表是 CI 硬闸**：改动 src/ 下任一被 docs/version-table.md 收录的文件后，必须先跑 python scripts/version_table.py --write 再提交，否则 ci.yml:24 的 --check 会失败。2026-12-05 已因漏跑导致 #166 起 114 次 CI 全红，且 version-table 排在第一个 blocking step，后面的 workflow_contract 与 11 组 pytest 全部 skipped，从未执行

## 六、本地环境（新会话必看，别再问路径）

- **仓库根目录**：C:\Users\<用户名>\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon
- **git 不在 PATH**：用相对路径 ..\tools\git\cmd\git.exe（相对仓库根）
- **python**：..\tools\python\python.exe；无 pydantic / pytest / pyyaml / pip
- **本地工具名**：local_exec_command（用 RunTool 调用）；断连时返回「调用尚未执行」，不是脚本报错
- **工作方式**：所有读写都走本地仓库与本地 git，**不要用 kuku_github 连接器拉仓库内容**（慢、且可能与本地不一致）
- **推送**：push 前先 pull --no-rebase origin main（merge，不 rebase），否则会被 CI 提交挡下
- **文档优先**：先读本文件，再按需读 docs/PROGRESS.md 的相关节，不要重读历史对话
- **提交前自检**：跑一次 python scripts/version_table.py --check，确认版本表没有落后

## 七、抓取与运维经验（成功路径，直接复用）

### 7.1 lianban 题材页抓取

- **配额**：每个出口 IP 每天约 40 个题材页，不要硬刷
- **定位**：按文本实际条数定位，不要假设每个题材页成员数一致（曾因假设固定数导致截断）
- **兼容**：短名单保护 + JSON-LD 并集 + 文本兜底三路合并，任一页结构变化不影响整体
- **节奏**：改每晚三趟 x40（22:00 / 22:55 / 23:50），错开降低单点被封风险
- **换 IP**：被封时改走夜间独立出口；换 IP 后由用户确认再开始，长时间被封立即告知

### 7.2 自动任务（GitHub Actions）

- cron 用 UTC，与北京时间差 8 小时（北京 22:00 = UTC 14:00）
- 跨天/跳周任务加 guard 判断（例：theme-crosswalk.yml 每周日北京 10:00 跑，guard 判月未）
- 新增排程前先查是否已有同类 workflow，避免同一时段叠加请求（曾因此删除 theme-pool-boost.yml）
- 工作流改动后用 git log 核对是否真被 CI 执行，不只看 yml 写对了

### 7.3 东财换源（封一个域名不等于封整个东财）

- **判断方法**：分别测不同域名。实测 push2.eastmoney.com 对本地与云端 IP 均 502，但 datacenter.eastmoney.com 与 emweb.securities.eastmoney.com 均可用
- **行业数据**：datacenter 的 RPT_F10_BASIC_ORGINFO 报表，50 页 x 500 拿全市场 24871 条，池内 5383 只 100% 覆盖，字段 EM2016（东财三级）/ INDUSTRYCSRC1（证监会）
- **主营构成**：emweb 的 PC_HSF10/BusinessAnalysis/PageAjax，取 zygcfx 中 MAINOP_TYPE=2（按产品），按最新 REPORT_DATE 拼接
- **教训**：push2 的 f127 字段只能覆盖 44%（深市大面积空），f100 与 datacenter 才是对的选型；字段选错会把数据缺口误判成市场特征
- **两个接口口径一致**：抽样 4 只（600519/688981/002230/300750）逐字相同；差异主要是 push2 截断条目、emweb 含其他项
- **偶发失败**：emweb 会返回 JSONDecodeError，重试 2-3 次即可，不是数据错

### 7.4 数据丢失事故（绝不重犯）

- **事故**：`fetch_industry.py` 早期版在接口 502 时把空结果写回，覆盖掉 2373 条行业数据，且未入库无法恢复
- **铁律**：抓取脚本必须「拿到数据才写 + 与旧缓存合并 + 失败不动文件」，当前三个抓取脚本均已遵守
- **备份**：关键缓存均复制到 `data/cache_backup/`（主营、行业、词表、池子），双重保险
- **恢复手段**：若被覆盖但曾 commit 过，用 git checkout 旧提交号 -- 路径 取回
- **写入前先看写入路径**：新写抓取脚本先确认输出文件，再跑，不先跑再补保护
