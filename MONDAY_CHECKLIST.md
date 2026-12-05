# 2026-12-07（周一）首跑验收清单

首个影子记录日、首个真实验证日。逐项打勾，任一项不过先查原因，不要叠加改动（通用纪律第 2 条）。

## 1. 闸门影子记录（A 口径）

- [ ] 日志里出现 `Gate shadow: N codes, M rows`
- [ ] M 等于 `log/gate_shadow.jsonl` 当日新增行数
- [ ] N 在几百量级；N 只有个位数 → 查 `metadata['ashare_themes']` 在 enrich 之后是否已被清空
- [ ] 当日行数不应到万级；出现三万行说明又走了 `main()` 全池入口
- [ ] `tier` 分布 unknown 应为 0（定稿 50% / 最多 3 个行业）；unknown > 0 说明跑的是旧 30% 参数
- [ ] `log/gate_shadow.jsonl` 不在 git 跟踪内（`git status -s` 干净）

## 2. 晚报 board_theme_map

- [ ] 行业层已上线（`data/industry_theme_map.json`）：unmatched 应只剩业绩／持仓／区域类（如业绩预降、基金重仓、深圳本地），这类本就不该映射，不是故障
- [ ] 三档都有输出，且 **unmatched 占比是否仍然压倒性**（crosswalk 只覆盖 8/759 个题材，其余全进 unmatched，属已知缺口、不是当日故障）
- [ ] 若因无浏览器没产出，在清单上显式写「未验证」，不能留空当作通过
- [ ] 输出与当日盘面对得上，不是渲染残留

## 3. 空值处理

- [ ] 东财限流导致取不到的数，ledger 里不能是 0 或空串；晚报侧缺值为 null（post_market.py:1444 约定）
- [ ] 早报侧 gain10 缺值为空字符串 + gain10_ok=False（price_stage.py:164-171），属既定降级，不需改

## 4. data/verify 落盘（晚报后）

- [ ] `data/verify/2026-12-07.json` 存在
- [ ] rows 数等于当日 `summary["focus"]` 的票数（按 code 去重后）
- [ ] 四个字段非空：net／net_pct_fmcap／vol_ratio／turnover
- [ ] 若文件没生成，看 stderr：`verify: 落盘 N 只` 的 N>0 说明写盘正常；N=0 是 focus 里没票（上游空），与写入失败要分开判断
- [ ] `data/verify` 已随 market history 步骤提交入库（`post-market.yml:351` 的 `$paths`），第二天能从仓库取到
- [ ] 影子记录 36,125 与 pool 36,128 差的 3 条：确认是不是 3 个成员没有六位代码

## 5. 收尾

- [ ] `scripts/version_table.py --check` 一致
- [ ] 数据、功能、文档分三次提交，commit message 写明文件与行号
