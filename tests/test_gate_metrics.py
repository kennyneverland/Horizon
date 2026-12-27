from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    path = ROOT / "scripts" / "compute_gate_metrics.py"
    spec = importlib.util.spec_from_file_location("compute_gate_metrics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rendered_pairs_extracts_theme_and_code(tmp_path):
    cgm = _load()
    p = tmp_path / "2026-12-28.json"
    p.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "themes": [
                            {
                                "name": "贸易",
                                "members": [
                                    "远大控股(000626)",
                                    "五矿发展（600058）（近 10 日走弱）",
                                ],
                            }
                        ]
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert cgm.rendered_pairs(str(p)) == {("贸易", "000626"), ("贸易", "600058")}


def test_scan_label_hits_lists_zero_hit_files(tmp_path, monkeypatch):
    cgm = _load()
    monkeypatch.chdir(tmp_path)
    posts = tmp_path / "docs" / "_posts"
    posts.mkdir(parents=True)
    summary = posts / "2026-12-28-summary-zh.md"
    summary.write_text("**积极影响**\n\n- **贸易**\n", encoding="utf-8")

    hits, files = cgm.scan_label_hits("2026-12-28")
    assert hits == 0
    assert len(files) == 1
    assert files[0]["hits"] == 0

    summary.write_text(
        "**积极影响**\n\n- **贸易**\n  - 乙 000002（主营无对应，属资金承载）\n",
        encoding="utf-8",
    )
    hits, files = cgm.scan_label_hits("2026-12-28")
    assert hits == 1
    assert files[0]["hits"] == 1
