# 测试污染真实 data 目录：埋点路径修复（2026-12-10）

## 现象

跑测试后工作区出现两个未跟踪文件：

- `data/analysis/20261210.jsonl`（425 字节）
- `data/morning_history/2026-12-09.json`（310 字节）

内容都是构造样本（id/title 为 `first`、`second`，url 为 `https://example.com/...`），不是真实早报数据。两个文件的日期差一天，是因为取日期口径不同：analysis 日志用本地日期（20261210），`morning_history` 用 `run()` 里的 UTC today（当时北京时间 00:04，UTC 仍是 12-09）。

## 根因

`src/orchestrator.py` 的三处埋点把仓库根写死，绕过了 `storage.data_dir`：

- 528 行 analysis
- 581 行 morning_history
- 596 行 news_pool

测试构造 `HorizonOrchestrator` 时传的是临时 `StorageManager`，但埋点不读 `storage.data_dir`，所以照样落到真实仓库。

## 修复

三处改为 `self.storage.data_dir / "analysis" | "morning_history" | "news_pool"`。

生产等价性：`main.py` 的 `--data-dir` 默认 `data`，CI 在仓库根执行 `uv run horizon`，因此归档路径仍是 `<repo>/data/...`，`daily-summary.yml` 的 `git add` 路径不用动；改成跟随配置后，`--data-dir` 指到别处时埋点也跟着走，这才是原本的语义。

## 护栏

`tests/conftest.py` 加 autouse fixture：测试开始/结束比对 `data/analysis`、`data/morning_history`、`data/news_pool` 的文件集合，出现新文件即失败并列出文件名。

## 验证

- 用 HEAD 版 orchestrator 对照跑一次，护栏立即报出 `analysis/20261210.jsonl` 与 `morning_history/2026-12-09.json`，确认泄漏源就是这三处。
- 修复后跑 `test_module_resolution.py`、`test_enrichment_publication.py`，data 下无新增、无改动。
- `test_module_resolution.py` 5 项全过，`posts_dir` 契约未被触碰。

## 顺带发现，本次未修（另排期）

1. **`docs/_posts` 的契约与 2 个用例冲突。** `tests/test_module_resolution.py::test_posts_dir_anchored_to_repo_root` 明确断言 `posts_dir = _REPO_ROOT / "docs" / "_posts"`，并禁止押当前工作目录；而 `tests/test_enrichment_publication.py` 的 2 个用例 `chdir` 到 `tmp_path` 后断言 `tmp_path/docs/_posts` 有文件。这 2 例在 HEAD 上同样红。试过改成 `storage.data_dir.parent / "docs" / "_posts"`（这 2 例会过），但会让契约测试红，已回滚。要修得先定契约：posts 目录是否允许注入。
2. **mainline 快照与日志也在写真实仓库。** 测试会覆盖 `data/mainline_snapshot.json`、新增 `data/member_profiles/` 与 `log/mainline_unresolved.json`。`src/processing/mainline.py` 的 `SNAPSHOT_PATH` 是相对 cwd 的常量，测试未 `chdir` 时直接写仓库。属于另一类隔离问题，本次护栏未覆盖。

## 第二批（同日）：posts 可注入 + mainline 三处隔离

上一节列为「本次未修」的两项，已按决定处理。

### posts 目录可注入

`HorizonOrchestrator.__init__` 增加 `posts_dir` 参数，默认仍是
`_REPO_ROOT / "docs" / "_posts"`，`run()` 改用它而不是硬编码。契约测试从
「源码里必须有那行字面量」改为「默认锚定仓库根 + 允许注入」，原意（不得押
当前工作目录）保留。`test_enrichment_publication.py` 的 fixture 注入
`tmp_path / "docs" / "_posts"`，那 2 个长期红的用例转绿。

### mainline 三类运行产物隔离

护栏扩到 `data/member_profiles`、`data/mainline_snapshot.json`、
`log/mainline_unresolved.json`（后两者按 size + mtime 检测覆盖）。跑全量后
定位到 5 个用例在写真实仓库：

- `test_collection_windows.py` 3 个 CLI 用例：`main()` 会调
  `refresh_mainline("data")`，改为 `chdir(tmp_path)`；
- `test_mainline_live_map.py` 1 个：patch `mainline_resolve.UNRESOLVED_PATH`
  到临时目录；
- `test_chatgpt_client.py` 与 `test_enricher.py` 的用例：成员画像缓存，统一由
  conftest 的 `isolate_member_cache` fixture 把 `ashare_themes.MEMBERS_CACHE_DIR`
  与 `member_profile.CACHE_DIR` 指到临时目录。

### 验证

全量跑 `tests/` 后 `git status` 无 `data/`、`docs/_posts`、`log/` 的新增或
改动，无 teardown error。既有的 2 个 `test_enrichment_publication` 红已转绿；
`test_balanced_digest`、`test_fetch_reporting`、`test_enricher` 等既有失败不在
本次范围，仍是红的。
