# 主营闸门交接说明（2026-12-05）

> 下次开新上下文先读本文件，不重读历史对话。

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
- 题材词表：`data/theme_keywords.json` 633 组；人工别名 `data/theme_keywords_manual.json` 36 组
- 题材池：`data/theme_pool/pool.json`，759 题材、5383 成员
- 备份：`data/cache_backup/` 下均有副本（含旧的 push2 版本 `log/member_profiles_push2.bak.json`）

## 三、脚本清单

- `scripts/mine_theme_terms.py`：从主营抽题材词表（整段产品名，同一题材至少 2 家共现）
- `scripts/fetch_industry_em.py`：东财 datacenter 拉全市场行业（50 页）
- `scripts/refetch_all.py`：emweb 拉主营，支持区间参数，自动跳过已有代码
- `scripts/industry_audit.py`：四档回测统计
- `scripts/gate_shadow.py`：影子模式，提供 build / tops / classify / record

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
- board_theme_map 目前为空：data/market_history 的 12-03、12-04 两档无 board_in / board_out，等周一晚报真跑

 docs/PROGRESS.md 的「早报与晚报状态汇总」一节。


### 早报晚报关系与选股原则（硬约束，来源：用户纠正）

- **早报与晚报必须相互反哺，但不得自洽**：晚报用真实盘面反向校准早报；早报不得变成晚报复述，两者不得互相印证形成闭环
- 判断标准：D+1 回填与盘面是否一致，而非早报与晚报说法是否一致
- **市场炒作的是题材与业绩预期，不是过往营收**：不得以历史营收、绩优蓝筹作为默认优先
- 主营闸门只回答「是否在做题材相关的事」，不回答「过去赚不赚钱」；这也是只分档不剔除的底层原因
- 配套：carrier 每题材最多 2 只且需资金证据；5 项回看指标任一触发即退回只保留行业一级；上线先跑影子模式

完整表述见 docs/PROGRESS.md 的「用户纠正的判断错误」一节。

## 四、下一步（按顺序，约 10 分钟）

1. 定位候选票产出点：读 src/ai/ 下文件。**已排除** theme_picker.py（441 行，选题材）与 src/processing/ashare_brief.py（73 行，查询转换），候选票在别处
2. 候选票确定后加一行：from gate_shadow import record，然后 record(codes, date)
3. 用当天数据跑一次，确认 log/gate_shadow.jsonl 出现当天候选票记录
4. 提交，commit message 写明改了哪个文件哪一行
5. 周一开始累积；15-20 个交易日后回填 D+1/D+3/gain10，比较 drop 档是否真的跑输 benefit；若 drop 不跑输，说明闸门无效，退回只保留行业一级

## 五、踩坑记录（勿重复）

- 东财 push2.eastmoney.com 对本地与云端 IP 均返回 502，不要重试。改用 datacenter.eastmoney.com（行业）与 emweb.securities.eastmoney.com（主营），两者均可用
- Windows 命令行 -c 中：中文可写，但竖线、大于号、与号、等号、反引号会破坏解析；含这些字符的字符串用 chr() 拼
- 抓取脚本必须「拿到数据才写、与旧缓存合并」，曾因空结果写回覆盖掉 2373 条行业数据
- git push 被 CI 提交挡下时，先 pull --rebase origin main 再推

## 六、本地环境（新会话必看，别再问路径）

- **仓库根目录**：C:\Users\kenny\AppData\Roaming\baidu\KukuAI\workspace\9790e0087a6566ec102de2bd960590c69fc3d82f\output\Horizon
- **git 不在 PATH**：用相对路径 ..\tools\git\cmd\git.exe（相对仓库根）
- **python**：..\tools\python\python.exe；无 pydantic / pytest / pyyaml / pip
- **本地工具名**：local_exec_command（用 RunTool 调用）；断连时返回「调用尚未执行」，不是脚本报错
- **工作方式**：所有读写都走本地仓库与本地 git，**不要用 kuku_github 连接器拉仓库内容**（慢、且可能与本地不一致）
- **推送**：push 前先 pull --rebase origin main，否则会被 CI 提交挡下
- **文档优先**：先读本文件，再按需读 docs/PROGRESS.md 的相关节，不要重读历史对话
