# -*- coding: utf-8 -*-
"""2026-12-29：资金承载覆盖率分母改为早报正文实际渲染成员行（rendered_pairs）。"""
import importlib.util
import json
import re
from pathlib import Path

import pytest

from src.ai import summarizer
from src.processing import morning_history as mh

ROOT = Path(__file__).resolve().parents[1]


def _load():
    path = ROOT / "scripts" / "compute_gate_metrics.py"
    spec = importlib.util.spec_from_file_location("compute_gate_metrics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_rows(theme, members, board, root="data", today=""):
    rows = []
    for m in members or []:
        hit = re.search(r"(\d{6})", str(m))
        code = hit.group(1) if hit else ""
        name = re.sub(r"[（(].*", "", str(m)).strip()
        rows.append({"name": name, "code": code, "note": "", "bits": ["指标"]})
    return rows


def test_stock_lines_records_rendered_pair(monkeypatch, tmp_path):
    monkeypatch.setattr(summarizer, "_stock_metric_rows", _fake_rows)
    theme = {"name": "测试", "members": ["寒武纪（688256）"], "board": {"date": "20261223"}}
    rendered = []
    lines = summarizer._stock_lines(
        theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224", rendered=rendered
    )
    assert lines[0] == "  - 寒武纪 688256"
    assert rendered == [["测试", "688256"]]
    # 不传 rendered 行为不变
    plain = summarizer._stock_lines(
        theme, theme["members"], theme["board"], root=str(tmp_path), today="20261224"
    )
    assert plain == lines


def test_render_theme_annotation_dedupes_and_skips_neutral(monkeypatch):
    monkeypatch.setattr(summarizer, "_stock_metric_rows", _fake_rows)
    seen = {}
    rendered = []
    first = [{"name": "机器人", "direction": summarizer.POSITIVE, "members": ["寒武纪（688256）"], "board": {}}]
    summarizer._render_theme_annotation(
        first, None, seen=seen, index=1, item=None, section="中国股市", rendered=rendered
    )
    second = [
        {
            "name": "机器人",
            "direction": summarizer.POSITIVE,
            "members": ["寒武纪（688256）", "中际旭创（300308）"],
            "board": {},
        },
        {"name": "医药", "direction": summarizer.NEUTRAL, "members": ["恒瑞医药（600276）"], "board": {}},
    ]
    text = summarizer._render_theme_annotation(
        second, None, seen=seen, index=2, item=None, section="中国股市", rendered=rendered
    )
    # 同题材第二次只出索引行（含新增名单），不重印成员，也不重复记录
    assert rendered == [["机器人", "688256"]]
    assert "同题材：见「中国股市」第 1 条" in text
    assert "新增：中际旭创（300308）" in text
    # neutral 方向不在正文渲染，不计入
    assert "恒瑞医药" not in text


def test_write_rendered_pairs_keeps_items(tmp_path):
    d = tmp_path / "morning_history"
    d.mkdir()
    f = d / "2026-12-30.json"
    f.write_text(
        json.dumps({"date": "2026-12-30", "items": [{"title": "x"}]}, ensure_ascii=False), encoding="utf-8"
    )
    out = mh.write_rendered_pairs(
        d,
        "2026-12-30",
        [["贸易", "000626"], ["贸易", "000626"], [" 医药 ", "600276"], ["坏", "123"], ["", "000001"]],
    )
    assert out == f
    doc = json.loads(f.read_text(encoding="utf-8"))
    assert doc["items"] == [{"title": "x"}]
    assert {tuple(x) for x in doc["rendered_pairs"]} == {("贸易", "000626"), ("医药", "600276")}
    # 文件不存在只告警返回 None
    assert mh.write_rendered_pairs(d, "2026-12-31", []) is None


_DEFAULT_MD = (
    "**影响**\n\n"
    "- **贸易** · 受益方：x\n"
    "  - 远大控股 000626（主营无对应，属资金承载）\n"
    "  - 五矿发展 600058（主营无对应，属资金承载）\n"
)


def _run_main(cgm, tmp_path, monkeypatch, doc, date="2026-12-30", md=_DEFAULT_MD, rows=None, md_names=None, theme="贸易"):
    monkeypatch.chdir(tmp_path)
    log_dir = tmp_path / "log"
    log_dir.mkdir(exist_ok=True)
    if rows is None:
        rows = [
            {"date": date, "theme": theme, "code": "000626", "tier": "carrier"},
            {"date": date, "theme": theme, "code": "600058", "tier": "carrier"},
        ]
    (log_dir / "gate_shadow.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8"
    )
    mh_dir = tmp_path / "data" / "morning_history"
    mh_dir.mkdir(parents=True, exist_ok=True)
    (mh_dir / f"{date}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    if md is not None:
        posts = tmp_path / "docs" / "_posts"
        posts.mkdir(parents=True, exist_ok=True)
        for name in md_names or [f"{date}-summary-zh.md"]:
            (posts / name).write_text(md, encoding="utf-8")
    # classify 上下文：题材池「贸易」主导行业为半导体，两张票二级行业都是半导体 → carrier
    ctx = (
        {theme: {"members": [{"code": "000626"}, {"code": "600058"}]}},
        {},
        {"000626": "半导体", "600058": "半导体"},
        {},
    )
    monkeypatch.setattr(cgm.gs, "build", lambda: ctx)
    monkeypatch.setattr("sys.argv", ["compute_gate_metrics.py", "--date", date])
    cgm.main()
    out = tmp_path / "data" / "gate_metrics" / f"{date}.json"
    return json.loads(out.read_text(encoding="utf-8"))["fund_label_coverage"]


_ITEMS = [{"themes": [{"name": "贸易", "members": ["远大控股(000626)", "五矿发展（600058）"]}]}]


def test_compute_gate_metrics_prefers_rendered_pairs(tmp_path, monkeypatch):
    cgm = _load()
    cov = _run_main(
        cgm,
        tmp_path,
        monkeypatch,
        {"items": _ITEMS, "rendered_pairs": [["贸易", "000626"]]},
    )
    assert cov["denominator"] == "rendered_member_rows"
    assert cov["rendered_pairs"] == 1
    assert cov["rendered_pairs_all"] == 2
    assert cov["carrier_rows_total"] == 1
    assert cov["carrier_rows_all_pairs"] == 2
    # 2026-12-30：分子按去重 (题材, 代码) 对 ∩ 分母计
    assert cov["labeled_pairs"] == 1
    assert cov["coverage_pct"] == 100.0
    assert cov["carrier_rows_logged"] == 1
    assert cov["carrier_rows_log_gap"] == []


def test_compute_gate_metrics_fallback_without_rendered_pairs(tmp_path, monkeypatch):
    cgm = _load()
    cov = _run_main(cgm, tmp_path, monkeypatch, {"items": _ITEMS})
    assert cov["denominator"] == "morning_history_all_pairs_fallback"
    assert cov["rendered_pairs"] == 2
    assert cov["carrier_rows_total"] == 2
    assert cov["carrier_rows_all_pairs"] == 2
    assert cov["labeled_pairs"] == 2
    assert cov["coverage_pct"] == 100.0


def test_coverage_counts_deduped_pairs_not_occurrences(tmp_path, monkeypatch):
    cgm = _load()
    # 同一对在 zh / en 两个 md 文件里各出现一遍：出现 4 次、去重对 1 个，覆盖率不超 100%
    md = (
        "**影响**\n\n"
        "- **贸易** · 受益方：x\n"
        "  - 远大控股 000626（主营无对应，属资金承载）\n"
        "  - 远大控股 000626（主营无对应，属资金承载）\n"
    )
    cov = _run_main(
        cgm,
        tmp_path,
        monkeypatch,
        {"items": _ITEMS, "rendered_pairs": [["贸易", "000626"]]},
        md=md,
        md_names=["2026-12-30-summary-zh.md", "2026-12-30-summary-en.md"],
    )
    assert cov["carrier_rows_total"] == 1
    assert cov["labeled_pairs"] == 1
    assert cov["coverage_pct"] == 100.0
    assert cov["labeled_occurrences"] == 4
    assert cov["coverage_occurrences_pct"] == 400.0
    assert cov["labeled_pairs_extra"] == []
    assert cov["carrier_pairs_unlabeled"] == []


def test_denominator_recomputed_when_log_missing_pair(tmp_path, monkeypatch):
    cgm = _load()
    # 日志只记了 000626（题材池成员表外票漏记），渲染对有两对：分母按渲染口径复算为 2
    rows = [{"date": "2026-12-30", "theme": "贸易", "code": "000626", "tier": "carrier"}]
    cov = _run_main(
        cgm,
        tmp_path,
        monkeypatch,
        {"items": _ITEMS, "rendered_pairs": [["贸易", "000626"], ["贸易", "600058"]]},
        rows=rows,
    )
    assert cov["carrier_rows_total"] == 2
    assert cov["carrier_rows_logged"] == 1
    assert cov["carrier_rows_log_gap"] == [["贸易", "600058"]]
    assert cov["labeled_pairs"] == 2
    assert cov["coverage_pct"] == 100.0


def test_label_pair_not_in_denominator_is_listed_as_extra(tmp_path, monkeypatch):
    cgm = _load()
    cov = _run_main(
        cgm,
        tmp_path,
        monkeypatch,
        {"items": _ITEMS, "rendered_pairs": [["贸易", "000626"]]},
    )
    assert cov["labeled_pairs"] == 1
    assert cov["coverage_pct"] == 100.0
    assert cov["labeled_pairs_extra"] == [["贸易", "600058"]]


def test_missing_markdown_leaves_pair_coverage_empty(tmp_path, monkeypatch):
    cgm = _load()
    cov = _run_main(
        cgm,
        tmp_path,
        monkeypatch,
        {"items": _ITEMS, "rendered_pairs": [["贸易", "000626"]]},
        md=None,
    )
    assert cov["labeled_pairs"] is None
    assert cov["coverage_pct"] is None
    assert cov["labeled_occurrences"] == 0


def test_normalize_theme_label_unescapes_markdown_and_html():
    cgm = _load()
    assert cgm.normalize_theme_label(r"飞行汽车\(eVTOL\)") == "飞行汽车(eVTOL)"
    assert cgm.normalize_theme_label("智算中心（AIDC）") == "智算中心（AIDC）"
    assert cgm.normalize_theme_label(r"A&amp;B\(eVTOL\)") == "A&B(eVTOL)"


@pytest.mark.parametrize("theme", ["飞行汽车(eVTOL)", "智算中心（AIDC）", "车联网(车路云)", "A&B(eVTOL)"])
def test_escaped_theme_title_matches_rendered_pair(tmp_path, monkeypatch, theme):
    cgm = _load()
    title = summarizer._escape_markdown(theme)
    md = (
        "**影响**\n\n"
        f"- **{title}** · 受益方：x\n"
        "  - 测试股 000626（主营无对应，属资金承载）\n"
    )
    doc = {
        "items": [{"themes": [{"name": theme, "members": ["测试股(000626)"]}]}],
        "rendered_pairs": [[theme, "000626"]],
    }
    cov = _run_main(cgm, tmp_path, monkeypatch, doc, md=md, theme=theme)
    assert cov["carrier_rows_total"] == 1
    assert cov["labeled_pairs"] == 1
    assert cov["coverage_pct"] == 100.0
    assert cov["labeled_pairs_extra"] == []
    assert cov["carrier_pairs_unlabeled"] == []
