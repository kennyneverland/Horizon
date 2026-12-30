# -*- coding: utf-8 -*-
"""record 接入点的最小用例：两个 item 的 members 带 code，看 jsonl 追加行数。

不读真实题材池（build 被替成最小数据），不碰网络，只验两件事：
从 metadata['ashare_themes'][*]['members'] 里取出六位代码并去重，
再交给 record() 按代码所属题材展开写行。

用未绑定方法调用，避免实例化 HorizonOrchestrator（它要完整 config）。
"""

import json

from src.ai import gate_shadow
from src.orchestrator import HorizonOrchestrator


class _Console:
    def print(self, *args, **kwargs):
        pass


class _Stub:
    console = _Console()


class _Item:
    def __init__(self, members):
        self.metadata = {"ashare_themes": [{"members": members}]}


def test_record_gate_shadow_writes_rows(tmp_path, monkeypatch):
    pool = {
        "题材甲": {"members": [{"code": "300324"}, {"code": "600519"}]},
        "题材乙": {"members": [{"code": "300324"}]},
    }
    monkeypatch.setattr(gate_shadow, "build", lambda: (pool, {}, {}, {}))
    out = tmp_path / "gate_shadow.jsonl"
    monkeypatch.setattr(gate_shadow, "OUT", out)

    items = [
        _Item(["旋极信息（300324）"]),
        _Item(["贵州茅台（600519）"]),
    ]
    HorizonOrchestrator._record_gate_shadow(_Stub(), items)

    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    # 300324 属两个题材、600519 属一个题材，共 3 行
    assert len(rows) == 3
    assert {row["code"] for row in rows} == {"300324", "600519"}
    assert {row["tier"] for row in rows} == {"unknown"}


class _NamedItem:
    def __init__(self, theme):
        self.metadata = {"ashare_themes": [theme]}


def test_record_gate_shadow_includes_rendered_pairs(tmp_path, monkeypatch):
    """2026-12-30：渲染成员不在该题材池成员表内时，只按代码反查会漏记，显式 pairs 必须入档。"""
    pool = {
        "题材甲": {"members": [{"code": "300324"}]},
        "题材丙": {"members": [{"code": "300324"}]},
    }
    ind = {"300324": "半导体", "600519": "半导体"}
    monkeypatch.setattr(gate_shadow, "build", lambda: (pool, {}, ind, {}))
    out = tmp_path / "gate_shadow.jsonl"
    monkeypatch.setattr(gate_shadow, "OUT", out)

    items = [_NamedItem({"name": "题材丙", "members": ["旋极信息（300324）", "贵州茅台（600519）"]})]
    HorizonOrchestrator._record_gate_shadow(_Stub(), items)

    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    by_pair = {(row["theme"], row["code"]): row["tier"] for row in rows}
    assert by_pair.get(("题材丙", "600519")) == "carrier"
    assert ("题材甲", "300324") in by_pair
