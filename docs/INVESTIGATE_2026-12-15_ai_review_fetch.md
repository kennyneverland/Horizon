# 2026-12-15 连板网 AI 复盘连续两日未出现在晚报：排查与修复

## 现象

- 12-14、12-15 晚报页面均无「第三方复盘」正文；`data/ai_trace/2026-12-14.json` 与 `2026-12-15.json` 的 `third_party_review` 长度均为 0。
- 12-15 晚间实测站点 MCP `get_daily_review` 可返回 12-15 复盘 486 字、12-14 复盘 402 字，日期、页码、正文计数均通过校验。

## 原因

1. **抓取方式变了**：晚报此前从 `https://lianban.net/days/<date>.html` 的 `#airv` 读 AI 复盘正文；站点现已把「今日AI复盘」放到 `today.html` 上由「AI复盘」按钮弹出的浮层里，`days` 页解析不到正文。`render_day` 还要等 `days` 页的 `.aisig .sgr`，页面改版时整段可能超时，连 MCP 兜底也不会触发。
2. **兜底通道要求 final**：代码里原有的 MCP `mcp_review` 只收 `status=final`。站点页面头部显示「更新 18:30」，但最终定版标记 12-15 为 20:30:12、12-14 为 21:30:14；18:30 晚报跑时即使正文已出、status 尚未 final，也会被拒。

## 已改

- `scripts/lianban_extra.py`：`_check_day` / `mcp_review` 新增 `require_final` 参数；默认仍要求 final，调用方可关闭。日期（kpi.date、page 日期、updated_at 同日）与正文计数校验不变。
- `scripts/post_market.py`：新增 `_review_fallback(date)`，当页面解析拿不到 AI 复盘（页面改版或渲染超时）时，走站点 MCP 取同日复盘，传 `require_final=False`，仍须通过日期与正文计数校验才收；页面与模型输入继续共用 `payload["lianban"]["ai_review"]`。
- 新增 `tests/test_ai_review_fallback_1215.py` 4 条：默认要求 final、允许非 final 时仍校验日期、MCP 兜底接受已校验正文、未通过校验时整块不印。

## 定时与验收

- 定时未改：主路径仍是 18:30 触发，20:00 cron 兜底；本次修复让 18:30 时「正文已出但未 final」也能收。
- 若下一期 18:30 日志显示 MCP 仍无正文，说明站点正文确实晚于 18:30 才生成（final 在 20:30/21:30），届时需要另设补抓时点，不能靠放宽 final 解决。
- 2026-12-15 已发布页面不回改、未重推；修复从下一期晚报起生效。
- 全量测试通过；`scripts/version_table.py --check` 一致。

## 实测（2026-12-15 晚间）

用已提交的 `post_market._review_fallback` 直连站点实测：

- 2026-12-15：取回 486 字，日期/计数校验通过（`date_verified=true`），百分数精度统一后 481 字。
- 2026-12-14：取回 402 字，日期/计数校验通过，精度统一后 397 字。
- 两次实测时站点状态均为 `final`。18:30「正文已出但非 final」的分支目前只有单测覆盖，尚未在 18:30 实盘观察到；下一期晚报日志可验证。
