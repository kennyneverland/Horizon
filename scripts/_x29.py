# -*- coding: utf-8 -*-
"""追加 PROGRESS 一节，保持 LF 行尾，不覆盖历史。"""
import io, sys
sys.path.insert(0, ".")

P = "docs/PROGRESS.md"
b = io.open(P, "rb").read()
print("追加前 CRLF=%d 纯LF=%d" % (b.count(b"\r\n"), b.count(b"\n") - b.count(b"\r\n")))

SECTION = """
## 2026-12-12 深夜（七）：隔日回验补「题材名即成员表概念」一层

用户诉求：DeepSeek、华为昇腾、人形机器人三条线必须能被共振块与隔日回验同时有效使用，
不允许出现「题材在动、模块取不到」。

核查结果（`theme_next_day.resolve_members` 三层解析：map → pool → unresolved）：

| 题材名 | 改前 | 改后 |
|---|---|---|
| 人形机器人 | unresolved（成员表 502 只取不到） | ths 502 |
| DeepSeek应用 | unresolved（成员表 365 只取不到） | ths 365 |
| 华为昇腾 | unresolved（成员表 115 只取不到） | ths 115 |
| 机器人概念 | ths 人形机器人 502 | 不变（map 优先） |
| 人工智能(DeepSeek) | ths DeepSeek应用 365 | 不变 |
| 华为概念(华为昇腾) | ths 华为昇腾 115 | 不变 |
| 华为概念 / 华为 | unresolved | 仍 unresolved（见下） |

根因：回验只查「题材名 -> 概念名」的映射，缺「题材名本身就是成员表里的概念」这一层。
回验的题材名可能直接来自新闻侧或 `--from-history` 的盘面叫法，不经过 map，于是取空。
三条线共用这一个断点。

改动：`src/processing/theme_next_day.py` 的 `resolve_members` 在 map 层之后、pool 层之前
加一层「`name` 本身在成员表」的判断，命中记 `source=ths`、`concept=name`，
note 写「题材名即成员表概念」。放在 map 之后是为了不改变既有映射结果——
`机器人概念`、`机器人`、`人工智能(DeepSeek)` 等已有映射的名字仍以 map 为准。

未处理（保持原决策）：「华为概念」「华为」两个汇总名仍 unresolved。同花顺无对应板块，
12-12 已裁定不映射（37 家泛华为链算成昇腾会错归）。华为这条线在回验里按
`mainline_map` 的 5 个子方向走，实测均能取到成员：华为欧拉 pool 15、华为汽车 ths 174、
华为海思 pool 45、华为鲲鹏 pool 141、鸿蒙概念 pool 94。取不到时 `check_themes`
会汇总 WARNING，不静默。

验证：

- 三条线解析实测：人形机器人 502 / DeepSeek应用 365 / 华为昇腾 115，均为 ths
- 已有映射未被改变：机器人概念仍 502、机器人仍 23、人工智能(DeepSeek) 仍 365
- 新增用例 2 项（题材名即概念、map 优先于同名概念）
- 全量测试 **1706 项通过，0 失败 0 错误**
"""

src = io.open(P, encoding="utf-8", newline="").read()
if "隔日回验补「题材名即成员表概念」一层" in src:
    print("已存在，跳过")
else:
    if not src.endswith("\n"):
        src += "\n"
    src += SECTION
    io.open(P, "w", encoding="utf-8", newline="").write(src)
    print("已追加")

b2 = io.open(P, "rb").read()
print("追加后 CRLF=%d 纯LF=%d" % (b2.count(b"\r\n"), b2.count(b"\n") - b2.count(b"\r\n")))
