# -*- coding: utf-8 -*-
"""同主体上限：一个主体最多 2 条，被挤出的位置用池子次选补上。"""

from types import SimpleNamespace

from src.processing.digest_rules import SUBJECT_CAP, _subject_of, cap_by_subject


class _Console:
    def __init__(self):
        self.lines = []

    def print(self, *args, **_kwargs):
        self.lines.append("".join(str(a) for a in args))


def _item(subject, score):
    analysis = SimpleNamespace(subject=subject, score=score)
    return SimpleNamespace(processing=SimpleNamespace(analysis=analysis))


def _orch():
    return SimpleNamespace(console=_Console(), icons={"balance": "*"})


def test_subject_of_rejects_placeholders():
    assert _subject_of(_item("字节跳动", 9)) == "字节跳动"
    for blank in (None, "", "  ", "未知", "无", "N/A"):
        assert _subject_of(_item(blank, 9)) == ""


def test_cap_keeps_two_per_subject_and_backfills():
    selected = [
        _item("字节跳动", 9.0),
        _item("英伟达", 8.8),
        _item("字节跳动", 8.5),
        _item("字节跳动", 8.2),
        _item("Anthropic", 8.0),
    ]
    pool = selected + [_item("宁德时代", 7.5), _item("苹果", 7.2)]

    kept, dropped = cap_by_subject(_orch(), selected, pool)
    names = [_subject_of(item) for item in kept]

    assert dropped == 1
    assert len(kept) == len(selected)  # 总数不变，靠池子补位
    assert names.count("字节跳动") == SUBJECT_CAP
    assert "宁德时代" in names


def test_cap_noop_when_all_distinct():
    selected = [_item("英伟达", 9.0), _item("台积电", 8.0)]
    kept, dropped = cap_by_subject(_orch(), selected, selected)
    assert dropped == 0
    assert kept is selected
