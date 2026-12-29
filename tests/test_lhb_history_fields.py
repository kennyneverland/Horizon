# -*- coding: utf-8 -*-
"""2026-12-28：锁住「_ths_lhb 产出的字段必须落进 market_history 的 lhb 行」。

12-27 A4 给 _ths_lhb 加了 seat_org_ratio / seat_total / seat_org_count 等字段，
但 _save_market_history 另有一份白名单拷贝，没同步 → 落盘时字段被丢掉且不报错。
这里用一条含全部字段的 lhb 条目验证落盘后字段仍在。
"""
from __future__ import annotations

import json

import scripts.post_market as pm  # noqa: F401 - 先把 scripts 目录加入导入路径


def test_market_history_lhb_keeps_every_field_from_ths_lhb(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "HISTORY_DIR", tmp_path)
    item = {
        "name": "示例股份",
        "code": "600000",
        "chg": "+10.00%",
        "net": "+1.00 亿",
        "reason": "测试原因",
        "seat": "机构专用",
        "range_days": 1,
        "org_net_value": 1.0,
        "org_buy_num": 1,
        "org_sell_num": 0,
        "seat_total": 4,
        "seat_org_count": 2,
        "seat_org_ratio": "50.0%",
        "seat_buy_pct": "5.06%",
        "sector": "银行",
        "theme": "金融",
    }
    payload = {
        "extra": {"board_flow": {"source": "lianban", "industry": [], "concept": []}},
        "lhb": {"items": [item]},
        "matrix": {"lines": [], "dates": []},
    }
    pm._save_market_history(payload, "2026-12-28")
    rec = json.loads((tmp_path / "2026-12-28.json").read_text(encoding="utf-8"))
    row = rec["lhb"][0]
    for key in ("seat_org_ratio", "seat_total", "seat_org_count", "seat_buy_pct", "code"):
        assert row.get(key) == item[key], key
    for key in ("name", "net", "chg", "reason", "seat", "sector", "theme"):
        assert row.get(key) == item[key], key
