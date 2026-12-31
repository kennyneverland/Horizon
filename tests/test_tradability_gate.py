"""tradability = 0 的条目封顶 4.0：判定、开关、落盘三处同一口径。

2026-12-11 的评估报告 P0-1/P0-2：tradability 从 12-04 起就产出，但过滤不看它、
news_pool 不落它。三条当日反例（戴安娜王妃拍卖 6.0、本田换 CEO 7.0、瑞银下调
评级 6.7）都是规则写在提示词里、模型没遵守、代码侧没有校验。

这里锁住三件事：
1. 封顶只对明确的 0 生效，缺字段按原分走（把 None 当 0 会误杀全部旧数据）；
2. 判定与埋点用同一个封顶，否则「过线」与「没过」对不上；
3. 落盘补 tradability / evidence / tags，被拦下的原因可复盘。
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from rich.console import Console

from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    ProcessingConfig,
    ProcessingResult,
    ProfileSettingsConfig,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator
from src.processing.analysis_log import write_analysis_log
from src.processing.digest_rules import _tradability_gated
from src.processing.news_pool import write_news_pool
from src.processing.tradability import CAP, capped_score, gated


def make_item(
    item_id: str,
    score: float,
    *,
    tradability=None,
    evidence=None,
    tags=None,
    profile: str = "china-market",
) -> ContentItem:
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=item_id,
        url=f"https://example.com/{item_id}",
        published_at=datetime.now(timezone.utc),
        metadata={"category": "finance"},
        profile=profile,
        processing=ProcessingResult(
            classification=ClassificationResult(profile=profile, method="source_override"),
            analysis=ContentAnalysis(
                score=score,
                reason="test",
                summary=item_id,
                tradability=tradability,
                evidence=evidence,
                tags=tags or [],
            ),
        ),
    )


def make_orchestrator(*, gate: bool = True) -> HorizonOrchestrator:
    orchestrator = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orchestrator.config = SimpleNamespace(
        processing=ProcessingConfig(
            tradability_gate=gate,
            profile_settings={"china-market": ProfileSettingsConfig(threshold=6.0)},
        ),
    )
    orchestrator.console = Console(record=True)
    return orchestrator


# ---- 纯函数 ---------------------------------------------------------------


def test_zero_tradability_is_capped() -> None:
    assert capped_score(9.0, 0) == CAP
    assert capped_score(2.0, 0) == 2.0


def test_only_explicit_zero_is_capped() -> None:
    """1/2/缺字段都按原分走。缺字段当 0 会把 12-04 之前的旧数据全拦掉。"""
    assert capped_score(9.0, 1) == 9.0
    assert capped_score(9.0, 2) == 9.0
    assert capped_score(9.0, None) == 9.0
    assert capped_score(None, 0) is None


def test_gated_needs_the_switch() -> None:
    analysis = SimpleNamespace(tradability=0)
    assert gated(analysis, enabled=True) is True
    assert gated(analysis, enabled=False) is False
    assert gated(None, enabled=True) is False


# ---- 判定 -----------------------------------------------------------------


def test_zero_tradability_fails_the_threshold() -> None:
    orchestrator = make_orchestrator()
    assert not orchestrator.passes_profile_filter(make_item("diana", 6.0, tradability=0))
    assert not orchestrator.passes_profile_filter(make_item("honda", 7.0, tradability=0))


def test_tradable_items_keep_their_score() -> None:
    orchestrator = make_orchestrator()
    assert orchestrator.passes_profile_filter(make_item("a", 6.5, tradability=1))
    assert orchestrator.passes_profile_filter(make_item("b", 6.5, tradability=2))
    assert orchestrator.passes_profile_filter(make_item("c", 6.5, tradability=None))


def test_switch_off_restores_old_behavior() -> None:
    """置 false 即回到「只记录、不拦截」，对照实验用。"""
    orchestrator = make_orchestrator(gate=False)
    assert orchestrator.passes_profile_filter(make_item("diana", 6.0, tradability=0))


def test_backlog_fill_skips_gated_items() -> None:
    """补位池不回收被闸门拦下的条目：它不是「差一点没过阈值」。"""
    orchestrator = make_orchestrator()
    assert _tradability_gated(orchestrator, make_item("x", 5.8, tradability=0))
    assert not _tradability_gated(orchestrator, make_item("y", 5.8, tradability=1))
    assert not _tradability_gated(make_orchestrator(gate=False), make_item("z", 5.8, tradability=0))


# ---- 落盘 -----------------------------------------------------------------


def test_analysis_log_records_tradability_and_agrees_with_the_gate(tmp_path: Path) -> None:
    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    items = [
        make_item("diana", 6.0, tradability=0, evidence="hard"),
        make_item("real", 6.0, tradability=2, evidence="hard"),
    ]
    path = write_analysis_log(
        items,
        settings,
        tmp_path,
        today="20261213",
        console=Console(record=True),
    )
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    by_id = {row["id"]: row for row in rows}
    # 6.0 过 6.0 的阈值，但 tradability=0 封顶 4.0 → 埋点必须说「没过」。
    assert by_id["diana"]["tradability"] == 0
    assert by_id["diana"]["passed"] is False
    # 基线双记：闸门前后的分并排留档，一周后不必重跑就能算入选差异。
    assert by_id["diana"]["gated"] is True
    assert by_id["diana"]["score_gated"] == CAP
    assert by_id["diana"]["score"] == 6.0
    assert by_id["real"]["gated"] is False
    assert by_id["real"]["score_gated"] == 6.0
    assert by_id["real"]["passed"] is True


def test_analysis_log_switch_off_keeps_the_old_verdict(tmp_path: Path) -> None:
    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    items = [make_item("diana", 6.0, tradability=0)]
    path = write_analysis_log(
        items,
        settings,
        tmp_path,
        today="20261213",
        tradability_gate=False,
        console=Console(record=True),
    )
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert row["passed"] is True


def test_news_pool_keeps_the_three_judgement_fields(tmp_path: Path) -> None:
    items = [make_item("diana", 6.0, tradability=0, evidence="hard", tags=["拍卖", "奢侈品"])]
    path = write_news_pool(items, tmp_path, today="2026-12-13", console=Console(record=True))
    row = json.loads(path.read_text(encoding="utf-8"))["items"][0]
    assert row["tradability"] == 0
    assert row["evidence"] == "hard"
    assert row["tags"] == ["拍卖", "奢侈品"]


def test_tech_blog_is_out_of_scope():
    """tech-blog 是工程深度长文，本来就不落 A 股，闸门不约束它。

    它的默认阈值 4.0 正好等于封顶值——按作用域做白名单，这个板块根本不该进来，
    不必再为「封顶无效」打补丁。
    """
    orchestrator = HorizonOrchestrator.__new__(HorizonOrchestrator)
    orchestrator.config = SimpleNamespace(
        processing=ProcessingConfig(
            tradability_gate=True,
            profile_settings={"tech-blog": ProfileSettingsConfig(threshold=4.0)},
        ),
    )
    orchestrator.console = Console(record=True, width=200)
    item = make_item("blog", 4.5, tradability=0, profile="tech-blog")
    assert orchestrator.passes_profile_filter(item)


def test_in_scope_profile_below_the_cap_is_reported_every_run(tmp_path: Path):
    """白名单内的板块阈值掉到封顶值以下时，每次运行都要在汇总里报出来。"""
    settings = {"china-market": ProfileSettingsConfig(threshold=4.0)}
    console = Console(record=True, width=200)
    write_analysis_log(
        [make_item("a", 6.0, tradability=1)],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "无效" in text
    assert "tradability 拦掉 0" in text


def test_cross_check_prints_counts_without_a_verdict(tmp_path: Path, monkeypatch):
    """交叉校验只报数：T 既非 0 也不等于 G 时，不打退化提示，也不下误杀结论。"""
    import src.processing.analysis_log as log_mod

    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    seen = {"a": ["AI硬件"], "b": [], "c": []}
    monkeypatch.setattr(
        log_mod, "_theme_matcher", lambda: (lambda item: seen[item.id])
    )

    console = Console(record=True, width=220)
    write_analysis_log(
        [
            make_item("a", 9.0, tradability=0),
            make_item("b", 6.5, tradability=0),
            make_item("c", 6.5, tradability=0),
        ],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "原分≥8 的 1 条" in text
    assert "落题材的 1 条" in text
    assert "交叉校验失效" not in text
    assert "交叉校验空转" not in text
    assert "误杀" not in text


def test_cross_check_flags_a_matcher_that_themes_everything(tmp_path: Path, monkeypatch):
    """被拦条目全部挂上题材：匹配器把一切都挂上，这个信号失去区分力。"""
    import src.processing.analysis_log as log_mod

    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    monkeypatch.setattr(log_mod, "_theme_matcher", lambda: (lambda item: ["AI硬件"]))

    console = Console(record=True, width=220)
    write_analysis_log(
        [
            make_item("a", 6.5, tradability=0),
            make_item("b", 6.5, tradability=0),
            make_item("c", 6.5, tradability=0),
        ],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "交叉校验失效" in text
    assert "交叉校验空转" not in text


def test_cross_check_flags_a_signal_that_never_fires(tmp_path: Path, monkeypatch):
    """被拦条目一条都没挂上题材：题材表与被拦集合没有交集，信号空转。"""
    import src.processing.analysis_log as log_mod

    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    monkeypatch.setattr(log_mod, "_theme_matcher", lambda: (lambda item: []))

    console = Console(record=True, width=220)
    write_analysis_log(
        [
            make_item("a", 9.0, tradability=0),
            make_item("b", 6.5, tradability=0),
            make_item("c", 6.5, tradability=0),
        ],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "交叉校验空转" in text
    assert "交叉校验失效" not in text


def test_cross_check_stays_quiet_on_a_single_gated_item(tmp_path: Path, monkeypatch):
    """单条被拦不做退化判断：样本太小，任何结论都不成立。"""
    import src.processing.analysis_log as log_mod

    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    monkeypatch.setattr(log_mod, "_theme_matcher", lambda: (lambda item: []))

    console = Console(record=True, width=220)
    write_analysis_log(
        [make_item("a", 9.0, tradability=0)],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "交叉校验" not in text


def test_missing_tradability_is_reported_as_a_failure(tmp_path: Path):
    """模型不产出 tradability 时，闸门条件永不成立，必须报成缺失而不是「拦掉 0」。"""
    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    console = Console(record=True, width=220)
    write_analysis_log(
        [make_item(str(i), 6.5) for i in range(3)],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "tradability 全部缺失" in text
    assert "闸门未生效" in text


def test_summary_prints_g_h_t_and_missing_denominator(tmp_path: Path, monkeypatch):
    """日志直接写 G/H/T 字母；缺失分母只算应判板块，不拿全样本凑数。"""
    import src.processing.analysis_log as log_mod

    settings = {
        "china-market": ProfileSettingsConfig(threshold=6.0),
        "finance-news": ProfileSettingsConfig(threshold=6.0),
    }
    monkeypatch.setattr(log_mod, "_theme_matcher", lambda: (lambda item: ["AI硬件"]))
    console = Console(record=True, width=220)
    write_analysis_log(
        [
            make_item("a", 9.0, tradability=0),
            make_item("b", 6.5, tradability=0),
            make_item("c", 6.5),
            make_item("d", 6.5, profile="finance-news"),
        ],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "G=2 / H=1 / T=2" in text
    assert "tradability 缺失 1 条（应判板块 1/3，全样本 4 条）" in text


def test_partial_missing_tradability_is_counted_only(tmp_path: Path):
    """部分缺失只报数，不升级成故障：旧数据混在新数据里是正常情况。"""
    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    console = Console(record=True, width=220)
    write_analysis_log(
        [make_item("a", 6.5, tradability=1), make_item("b", 6.5)],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "tradability 缺失 1 条" in text
    assert "全部缺失" not in text


def test_cross_check_prints_the_overall_baseline_next_to_the_gated_rate(
    tmp_path: Path, monkeypatch
):
    """被拦条目的挂题材率要和整体挂题材率并排印，否则读不出分歧有多大。"""
    import src.processing.analysis_log as log_mod

    settings = {"china-market": ProfileSettingsConfig(threshold=6.0)}
    seen = {"a": ["AI硬件"], "b": ["算力"], "c": [], "d": [], "e": [], "f": []}
    monkeypatch.setattr(
        log_mod, "_theme_matcher", lambda: (lambda item: seen[item.id])
    )

    console = Console(record=True, width=220)
    write_analysis_log(
        [
            make_item("a", 9.0, tradability=0),
            make_item("b", 6.5, tradability=0),
            make_item("c", 6.5, tradability=0),
            make_item("d", 6.5, tradability=1),
            make_item("e", 6.5, tradability=1),
            make_item("f", 6.5, tradability=1),
        ],
        settings,
        tmp_path,
        today="20261213",
        console=console,
    )
    text = console.export_text()
    assert "被拦 3 条里落题材 2 条（67%）" in text
    assert "整体 2/6（33%）" in text


def test_only_china_market_is_in_scope():
    """2026-12-17 用户确认：tradability 只保留在中国股市版块，其他版块不做这项判断。"""
    orchestrator = make_orchestrator()
    item = make_item("fin", 6.0, tradability=0, profile="finance-news")
    assert orchestrator.passes_profile_filter(item)
    assert not _tradability_gated(orchestrator, item)
