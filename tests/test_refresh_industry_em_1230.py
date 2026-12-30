# -*- coding: utf-8 -*-
"""2026-12-30：行业表自动维护 scripts/refresh_industry_em.py 的判据与降级。"""
from __future__ import annotations

import json
from pathlib import Path

from scripts import refresh_industry_em as r


def _codes_doc(*codes):
    return {
        "updated": "2026-12-30",
        "rows": {f"股票{c}": {"code": c, "market": "sh"} for c in codes},
    }


def _setup(tmp_path, codes_doc, ind):
    cpath = tmp_path / "codes.json"
    ipath = tmp_path / "ind.json"
    cpath.write_text(json.dumps(codes_doc, ensure_ascii=False), encoding="utf-8")
    if ind is not None:
        ipath.write_text(json.dumps(ind, ensure_ascii=False), encoding="utf-8")
    return cpath, ipath


def test_no_gap_exits_without_fetch_or_rebuild(tmp_path, monkeypatch):
    cpath, ipath = _setup(
        tmp_path,
        _codes_doc("000001", "000002"),
        {"000001": {"em": "金融-银行-股份制与城商行"}, "000002": {"em": "房地产-房地产开发"}},
    )
    calls = []
    monkeypatch.setattr(r, "CODES", cpath)
    monkeypatch.setattr(r, "IND", ipath)
    monkeypatch.setattr(r, "_run", lambda script: calls.append(Path(script).name) or 0)
    assert r.main() == 0
    assert calls == []


def test_gap_triggers_fetch_then_rebuild(tmp_path, monkeypatch, capsys):
    cpath, ipath = _setup(
        tmp_path,
        _codes_doc("000001", "000003"),
        {"000001": {"em": "金融-银行-股份制与城商行"}},
    )
    calls = []

    def fake_run(script):
        name = Path(script).name
        calls.append(name)
        if name == "fetch_industry_em.py":
            ipath.write_text(
                json.dumps(
                    {
                        "000001": {"em": "金融-银行-股份制与城商行"},
                        "000003": {"em": "房地产-房地产服务"},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        return 0

    monkeypatch.setattr(r, "CODES", cpath)
    monkeypatch.setattr(r, "IND", ipath)
    monkeypatch.setattr(r, "_run", fake_run)
    assert r.main() == 0
    assert calls == ["fetch_industry_em.py", "build_industry_theme_map.py"]
    out = capsys.readouterr().out
    assert "缺口 1" in out and "已重抓并重建共现表" in out


def test_gap_remains_after_fetch_warns_and_skips_rebuild(tmp_path, monkeypatch, capsys):
    cpath, ipath = _setup(
        tmp_path,
        _codes_doc("000001", "000003"),
        {"000001": {"em": "金融-银行-股份制与城商行"}},
    )
    calls = []
    monkeypatch.setattr(r, "CODES", cpath)
    monkeypatch.setattr(r, "IND", ipath)
    monkeypatch.setattr(r, "_run", lambda script: calls.append(Path(script).name) or 0)
    assert r.main() == 0
    assert calls == ["fetch_industry_em.py"]
    out = capsys.readouterr().out
    assert "::warning::" in out and "仍缺 1" in out


def test_missing_industry_file_counts_every_code_as_gap(tmp_path, monkeypatch):
    cpath, ipath = _setup(tmp_path, _codes_doc("000001", "000002"), None)
    assert r.current_codes(json.loads(cpath.read_text(encoding="utf-8"))) == ["000001", "000002"]
    assert r.gap_codes(["000001", "000002"], None) == ["000001", "000002"]
    # 只有空 em 才算缺口；csrc 有值也不算覆盖
    ind = {"000001": {"em": "", "csrc": "金融业"}, "000002": {"em": "电子-半导体"}}
    assert r.gap_codes(["000001", "000002"], ind) == ["000001"]
