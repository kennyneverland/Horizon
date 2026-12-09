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
