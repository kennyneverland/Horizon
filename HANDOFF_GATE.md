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
