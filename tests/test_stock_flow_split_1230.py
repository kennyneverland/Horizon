# -*- coding: utf-8 -*-
"""2026-12-29 夜：stock_flow 改两批 3000×2（单批失败只丢一半），失败/部分失败写 errors 并留痕。"""
import json
import sys

from src.processing import ths_stock_metrics as sm


class _FakeThs:
    """按 offset 返回不同批次的假 thsdk；fail_offsets 里的批每次都超时。"""

    def __init__(self, rows_by_offset, fail_offsets=()):
        self.rows_by_offset = rows_by_offset
        self.fail_offsets = set(fail_offsets)
        self.calls = []

    def auth(self):
        return True

    def all_a_share_quotes(self, offset=0, limit=0, timeout=None):
        self.calls.append((offset, limit))
        if offset in self.fail_offsets:
            raise TimeoutError("request timed out")
        return [dict(r) for r in self.rows_by_offset.get(offset, [])]


def _codes(tmp_path, *codes):
    (tmp_path / "stock_codes.json").write_text(
        json.dumps({"rows": {str(i): {"code": c} for i, c in enumerate(codes)}}),
        encoding="utf-8",
    )


def _install(monkeypatch, fake):
    monkeypatch.setitem(sys.modules, "thsdk", fake)
    monkeypatch.setattr(sm.time, "sleep", lambda s: None)


def test_split_two_batches_merges_like_single(monkeypatch, tmp_path):
    _codes(tmp_path, "600000", "000001")
    fake = _FakeThs({
        0: [{"code": "600000", "main_force_net_inflow": 200000000}],
        3000: [{"code": "000001", "main_force_net_inflow": 100000000}],
    })
    _install(monkeypatch, fake)
    st = {}
    rows = sm.fetch_stock_flow_ths(str(tmp_path), status=st)
    assert rows == {"600000": {"y_net": 2.0}, "000001": {"y_net": 1.0}}
    assert fake.calls == [(0, 3000), (3000, 3000)]
    assert st == {"batches": 2, "ok_batches": 2, "failed": []}


def test_one_batch_failed_keeps_other_batch(monkeypatch, tmp_path):
    _codes(tmp_path, "600000", "000001")
    fake = _FakeThs({
        0: [{"code": "600000", "main_force_net_inflow": 200000000}],
        3000: [{"code": "000001", "main_force_net_inflow": 100000000}],
    }, fail_offsets=(3000,))
    _install(monkeypatch, fake)
    st = {}
    rows = sm.fetch_stock_flow_ths(str(tmp_path), status=st)
    assert rows == {"600000": {"y_net": 2.0}}
    # 第一批 1 次成功；第二批失败后 3s 重试一次仍失败 → 共 3 次调用
    assert fake.calls == [(0, 3000), (3000, 3000), (3000, 3000)]
    assert st["ok_batches"] == 1 and st["batches"] == 2
    assert len(st["failed"]) == 1 and st["failed"][0].startswith("batch2:")


def test_both_batches_failed_returns_empty(monkeypatch, tmp_path):
    _codes(tmp_path, "600000")
    fake = _FakeThs({}, fail_offsets=(0, 3000))
    _install(monkeypatch, fake)
    st = {}
    rows = sm.fetch_stock_flow_ths(str(tmp_path), status=st)
    assert rows == {}
    assert len(fake.calls) == 4
    assert st["ok_batches"] == 0 and len(st["failed"]) == 2


def test_post_market_partial_writes_errors_and_history(monkeypatch, tmp_path, capsys):
    import scripts.post_market as pm

    hist = tmp_path / "market_history"
    hist.mkdir()
    (hist / "2026-12-30.json").write_text(
        json.dumps({"date": "2026-12-30"}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(pm, "HISTORY_DIR", hist)

    def fake_fetch(root, status=None):
        if status is not None:
            status.update({
                "batches": 2, "ok_batches": 1,
                "failed": ["batch2: TimeoutError: request timed out"],
            })
        return {"600000": {"y_net": 2.0}}

    saved = {}
    monkeypatch.setattr(sm, "fetch_stock_flow_ths", fake_fetch)
    monkeypatch.setattr(sm, "save_stock_flow_ths", lambda root, date, rows: saved.update(
        {"date": date, "rows": rows}))

    payload = {}
    pm._stock_flow_post_market("2026-12-30", payload, root=str(tmp_path))
    assert saved == {"date": "2026-12-30", "rows": {"600000": {"y_net": 2.0}}}
    assert payload["errors"] and "部分落盘" in payload["errors"][0]
    rec = json.loads((hist / "2026-12-30.json").read_text(encoding="utf-8"))
    assert rec["date"] == "2026-12-30"
    assert rec["stock_flow"]["status"] == "partial"
    assert rec["stock_flow"]["ok_batches"] == 1 and rec["stock_flow"]["n"] == 1
    out = capsys.readouterr()
    assert "::warning::stock_flow: 部分落盘" in out.out
    assert "source failed: stock_flow: 部分落盘" in out.err


def test_post_market_missing_writes_errors_and_history(monkeypatch, tmp_path, capsys):
    import scripts.post_market as pm

    hist = tmp_path / "market_history"
    hist.mkdir()
    (hist / "2026-12-30.json").write_text(
        json.dumps({"date": "2026-12-30"}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(pm, "HISTORY_DIR", hist)

    def fake_fetch(root, status=None):
        if status is not None:
            status.update({
                "batches": 2, "ok_batches": 0,
                "failed": ["batch1: TimeoutError: request timed out",
                           "batch2: TimeoutError: request timed out"],
            })
        return {}

    called = []
    monkeypatch.setattr(sm, "fetch_stock_flow_ths", fake_fetch)
    monkeypatch.setattr(sm, "save_stock_flow_ths", lambda *a, **k: called.append(1))

    payload = {}
    pm._stock_flow_post_market("2026-12-30", payload, root=str(tmp_path))
    assert called == []
    assert payload["errors"] and "未落盘" in payload["errors"][0]
    rec = json.loads((hist / "2026-12-30.json").read_text(encoding="utf-8"))
    assert rec["stock_flow"]["status"] == "missing"
    assert rec["stock_flow"]["ok_batches"] == 0 and len(rec["stock_flow"]["failed"]) == 2
    out = capsys.readouterr()
    assert "::warning::stock_flow: 未落盘" in out.out


def test_post_market_ok_has_no_error(monkeypatch, tmp_path):
    import scripts.post_market as pm

    hist = tmp_path / "market_history"
    hist.mkdir()
    (hist / "2026-12-30.json").write_text(
        json.dumps({"date": "2026-12-30"}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(pm, "HISTORY_DIR", hist)

    def fake_fetch(root, status=None):
        if status is not None:
            status.update({"batches": 2, "ok_batches": 2, "failed": []})
        return {"600000": {"y_net": 2.0}}

    monkeypatch.setattr(sm, "fetch_stock_flow_ths", fake_fetch)
    monkeypatch.setattr(sm, "save_stock_flow_ths", lambda *a, **k: None)
    payload = {}
    pm._stock_flow_post_market("2026-12-30", payload, root=str(tmp_path))
    assert "errors" not in payload
    rec = json.loads((hist / "2026-12-30.json").read_text(encoding="utf-8"))
    assert rec["stock_flow"]["status"] == "ok" and rec["stock_flow"]["ok_batches"] == 2


def test_post_market_fetch_exception_records_missing(monkeypatch, tmp_path, capsys):
    import scripts.post_market as pm

    hist = tmp_path / "market_history"
    hist.mkdir()
    (hist / "2026-12-30.json").write_text(
        json.dumps({"date": "2026-12-30"}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(pm, "HISTORY_DIR", hist)

    def boom(root, status=None):
        raise RuntimeError("auth failed")

    monkeypatch.setattr(sm, "fetch_stock_flow_ths", boom)
    payload = {}
    pm._stock_flow_post_market("2026-12-30", payload, root=str(tmp_path))
    assert payload["errors"] and "未落盘" in payload["errors"][0] and "auth failed" in payload["errors"][0]
    rec = json.loads((hist / "2026-12-30.json").read_text(encoding="utf-8"))
    assert rec["stock_flow"]["status"] == "missing"
    assert "auth failed" in rec["stock_flow"]["failed"][0]
    out = capsys.readouterr()
    assert "::warning::stock_flow: 未落盘" in out.out
