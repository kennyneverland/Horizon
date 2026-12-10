# uv.lock 每次被改写：锁格式降级 + 锁已过期（2026-12-10）

## 现象

每次 `uv run` 之后 `uv.lock` 都变：`revision` 从 5 掉到 3，删掉 `brotli`、`brotlicffi`、
`fake-useragent`、`h2`、`hpack`、`hyperframe`、`socksio`，`ddgs 9.10.0 -> 9.16.1`、
`primp 1.0.0 -> 2.0.2`。`git checkout -- uv.lock` 还原后，下次运行又出现同样的改动。

## 根因（两层，处置方向相反）

**第一层：锁本身已过期。** `pyproject.toml` 要求 `ddgs>=9.16.1`，而仓库锁里是 9.10.0。
`uv lock --check` 直接报：

```
error: The lockfile at `uv.lock` needs to be updated, but `--check` was provided.
```

这层是真的该更新，与工具版本无关。

**第二层：本机 uv 落后于锁格式。** 仓库锁是 `revision = 5`（`git show HEAD:uv.lock`
第 2 行），本机 uv 0.12.5（2026-08-14）只支持到 revision 3，读到更高版本后按
`pyproject.toml` 重新解析、并以自己的旧格式写回，于是 revision 5 掉到 3。
上游 main 分支当前的测试快照全部是 `revision = 5`，说明 5 是现行格式。

## 判别方法

| 检查 | 命令 | 判读 |
|---|---|---|
| 仓库锁格式 | `git show HEAD:uv.lock` 看第 2 行 | 得 `revision = 5` |
| 锁是否过期 | `uv lock --check` | 报 needs to be updated = 过期 |
| 是否持续冲突 | 连续跑两次 `uv lock` | 第二次无变更 = 一次性同步 |

本次实测（uv 0.12.5）：第一次 `uv lock` 产生 revision 3 与 8 项包变更；第二次输出
`Resolved 159 packages in 1ms`、无任何变更。说明 revision 3 的写法本身稳定，
问题只是格式被降级，不是「每次都被反复重算」。

## 处置

1. 升级本机 uv。它是 pip 装在 `C:\Users\kenny\AppData\Roaming\baidu\KuKu\sandbox-envs\python`
   里的，`uv self update` 会拒绝（提示仅支持 standalone 安装），改用
   `python -m pip install --upgrade uv`，从 0.12.5 升到 **0.13.13**（2026-12-04，上游最新）。
2. 还原 `uv.lock` 到 HEAD（revision 5），再用新 uv 跑一次 `uv lock`。
3. 结果：`revision` 保持 5，只发生实质依赖更新——`ddgs 9.10.0 -> 9.16.1`、
   `primp 1.0.0 -> 2.0.2`，并移除 `brotli`、`brotlicffi`、`fake-useragent`、`h2`、
   `hpack`、`hyperframe`、`socksio`（`ddgs` 9.16.1 不再依赖它们）。共 37 增 / 173 删。

## 验证

- `uv lock --check` 通过（`Resolved 159 packages in 2ms`）。
- 第二次 `uv lock` 无变更。
- `uv run --with pytest python -c "print('uv-run-ok')"` 正常输出，`git status` 只剩
  `M uv.lock` 一项。
- 升级后全量测试 20 个失败，逐个定性另行记录；其中 `test_webhook` 三个是断言绑定旧实现
  （多一个空行、标题模板已改、3xx 提示语已改），与依赖升级无关。

## 影响与边界

- CI 用 `astral-sh/setup-uv@v6`（默认最新 uv）加 `uv sync`、`uv run horizon`，都没加
  `--locked`，锁格式新旧都能通过。所以这个问题只在本地产生噪声，不会让 CI 红。
- 噪声的真实危害是掩盖真正的依赖变更：不查清的话，`ddgs` 的实际升级会混在一堆格式变更里
  被忽略。
- 本机 uv 属于产品沙箱环境，若被产品更新覆盖回旧版本，需按「处置」第 1 步重做。
