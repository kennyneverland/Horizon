# -*- coding: utf-8 -*-
"""2026-12-31：共振边缘带 43 条一次请求被 max_tokens 截断，改为分批 + 截断拆批重试。"""
from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import resonance_shadow as rs  # noqa: E402


def _items(n):
    return [{"concept": f"概念{i:02d}", "C": 0.06, "m": 5, "N": 80} for i in range(n)]


class _Resp:
    def __init__(self, payload):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._body


def _ok_response(items):
    content = json.dumps(
        {"items": [{"concept": it["concept"], "verdict": "升级", "reason": "测试"} for it in items]},
        ensure_ascii=False,
    )
    return _Resp({"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})


def _setup(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-key")
    monkeypatch.setattr(rs, "ROOT", Path(__file__).resolve().parents[1])


def test_call_model_batches_with_larger_max_tokens(monkeypatch):
    _setup(monkeypatch)
    seen = []

    def fake_urlopen(req, timeout=0):
        body = json.loads(req.data.decode("utf-8"))
        batch = json.loads(body["messages"][1]["content"])["items"]
        seen.append((len(batch), body["max_tokens"]))
        return _ok_response(batch)

    monkeypatch.setattr(rs.urllib.request, "urlopen", fake_urlopen)
    out, meta = rs._call_model(_items(25))
    assert meta["called"] is True and meta["error"] == ""
    assert len(out) == 25
    assert [n for n, _ in seen] == [12, 12, 1]
    assert all(t == rs.MODEL_MAX_TOKENS >= 2000 for _, t in seen)


def test_call_model_splits_batch_on_truncated_output(monkeypatch):
    _setup(monkeypatch)
    calls = {"n": 0}

    def fake_urlopen(req, timeout=0):
        calls["n"] += 1
        body = json.loads(req.data.decode("utf-8"))
        batch = json.loads(body["messages"][1]["content"])["items"]
        if len(batch) > 3:
            # 模拟被截断：finish_reason=length 且 JSON 不完整
            return _Resp({"choices": [{"message": {"content": '{"items":[{"concept":"概念00"'}, "finish_reason": "length"}]})
        return _ok_response(batch)

    monkeypatch.setattr(rs.urllib.request, "urlopen", fake_urlopen)
    out, meta = rs._call_model(_items(10))
    assert meta["called"] is True and meta["error"] == ""
    assert len(out) == 10
    assert calls["n"] > 1


def test_call_model_partial_failure_keeps_other_batches(monkeypatch):
    _setup(monkeypatch)

    def fake_urlopen(req, timeout=0):
        body = json.loads(req.data.decode("utf-8"))
        batch = json.loads(body["messages"][1]["content"])["items"]
        if any(it["concept"] == "概念15" for it in batch):
            raise urllib.error.URLError("timeout")
        return _ok_response(batch)

    monkeypatch.setattr(rs.urllib.request, "urlopen", fake_urlopen)
    out, meta = rs._call_model(_items(25))
    assert meta["called"] is True
    assert "timeout" in meta["error"]
    assert "概念15" not in out
    assert len(out) == 13
    assert "概念00" in out and "概念24" in out


def test_call_model_all_failed_marks_called_false(monkeypatch):
    _setup(monkeypatch)

    def fake_urlopen(req, timeout=0):
        raise urllib.error.URLError("network down")

    monkeypatch.setattr(rs.urllib.request, "urlopen", fake_urlopen)
    out, meta = rs._call_model(_items(5))
    assert out == {}
    assert meta["called"] is False
    assert "network down" in meta["error"]


def test_main_partial_verdict_only_marks_returned_rows_called(tmp_path, monkeypatch):
    zt = tmp_path / "data" / "zt_pool"
    zt.mkdir(parents=True)
    (zt / "2026-12-25.json").write_text(json.dumps({"rows": []}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(rs, "ROOT", tmp_path)
    monkeypatch.setattr(rs, "load_members", lambda: {"concepts": {"甲概念": {"members": []}, "乙概念": {"members": []}}})
    monkeypatch.setattr(rs, "limit_up_code_set", lambda rows: set())
    monkeypatch.setattr(
        rs,
        "concept_stats",
        lambda concept, members, codes: {"member_count": 100, "matched": 6, "in_concept_rate": 0.06, "market_total": 50},
    )
    monkeypatch.setattr(
        rs,
        "_call_model",
        lambda items: ({"甲概念": {"verdict": "升级", "reason": "强"}}, {"called": True, "error": "部分批次失败"}),
    )
    monkeypatch.setattr(sys, "argv", ["resonance_shadow.py", "--date", "2026-12-25"])
    assert rs.main() == 0
    doc = json.loads((tmp_path / "data" / "resonance_shadow" / "2026-12-25.json").read_text(encoding="utf-8"))
    rows = {r["concept"]: r for r in doc["items"]}
    assert doc["model_called"] is True and doc["model_error"] == "部分批次失败"
    assert rows["甲概念"]["model_called"] is True and rows["甲概念"]["model_verdict"] == "升级"
    assert rows["乙概念"]["model_called"] is False and rows["乙概念"]["model_verdict"] == "维持"
