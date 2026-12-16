# -*- coding: utf-8 -*-
"""诗句兜底：30 天硬禁止、周五《无题》按正文去重、本地备选库。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def post_market():
    spec = importlib.util.spec_from_file_location(
        "_post_market_poem_fallback", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _library():
    return json.loads((ROOT / "data" / "poems_fallback.json").read_text(encoding="utf-8"))


def test_library_entries_match_poem_rules(post_market):
    data = _library()
    assert len(data["ancient"]) >= 31
    assert len(data["friday"]) >= 6
    titles = [x["poem_from"] for x in data["ancient"]]
    assert len(titles) == len(set(titles))
    for entry in data["ancient"]:
        chars = len(post_market._poem_key(entry["poem"]))
        assert chars in (14, 20), entry["poem_from"]
        assert entry["poem_from"] != "《无题》"
        assert entry["poem_by"]
    for entry in data["friday"]:
        assert len(post_market._poem_key(entry["poem"])) == 28
        assert entry["poem_from"] == "《无题》"
        assert entry["poem_by"] == "周鼎（今）"


def test_recent_poem_rule_is_hard_ban_and_handles_brackets(post_market):
    text = post_market._recent_poem_rule(
        "2026-12-15", "", used=["《登高》", "无题"]
    )
    assert "《登高》" in text
    assert "《《登高》》" not in text
    assert "无题" not in text
    assert "硬禁止" in text


def test_recent_poem_rule_lists_recent_friday_texts(post_market):
    text = post_market._recent_poem_rule(
        "2026-12-18",
        "",
        used=["《登高》"],
        used_texts=["绿盘压顶莫心惊，量缩犹存一线明。待到浮筹消尽处，新枝先向暖风生。"],
    )
    assert "周五已经用过这些原创诗" in text
    assert "绿盘压顶莫心惊" in text


def test_recent_poem_usage_excludes_wutl_from_titles(post_market, monkeypatch):
    page = (
        "<div class='read poem-block'><p class='poem'>「科创折翼落寒塘，钱移低位避锋芒。"
        "<br>莫道宽基皆绿尽，且看金融守一方」</p>"
        "<p class='poem-from'>——《无题》<br>周鼎（今）</p></div>"
    )

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return page.encode("utf-8")

    monkeypatch.setattr(
        post_market.urllib.request, "urlopen", lambda *args, **kwargs: _Resp()
    )
    usage = post_market._recent_poem_usage(
        "2026-12-15", "https://example.test/post-market", days=2
    )
    assert usage["titles"] == []
    assert usage["friday_texts"]
    assert usage["texts"]
    assert "科创折翼落寒塘" in usage["friday_texts"][0]


def test_fallback_skips_banned_and_matches_mood(post_market):
    data = _library()
    payload = {
        "kpi": {
            "date": "2026-12-15",
            "adv": 500,
            "dec": 4500,
            "limit_up": 20,
            "limit_down": 30,
        }
    }
    banned = {data["ancient"][0]["poem_from"]}
    pick = post_market._fallback_poem("2026-12-15", payload, banned, set())
    assert pick["poem_from"] not in banned
    assert pick["poem_from"] != "《无题》"
    entry = next(x for x in data["ancient"] if x["poem_from"] == pick["poem_from"])
    assert "cold" in entry["moods"]


def test_fallback_returns_none_when_library_exhausted(post_market):
    data = _library()
    used = {post_market._poem_key(x["poem"]) for x in data["ancient"]}
    assert post_market._fallback_poem("2026-12-15", {}, set(), used) is None


def test_friday_fallback_uses_original_pool_and_skips_used_text(post_market):
    data = _library()
    used = post_market._poem_key(data["friday"][0]["poem"])
    pick = post_market._fallback_poem(
        "2026-12-18", {"kpi": {"date": "2026-12-18"}}, set(), {used}
    )
    assert pick["poem_from"] == "《无题》"
    assert pick["poem_by"] == "周鼎（今）"
    assert post_market._poem_key(pick["poem"]) != used


def test_poem_verdict_flags_duplicate_text_and_banned_title(post_market):
    poem = "无边落木萧萧下，不尽长江滚滚来。"
    read = {"poem": poem, "poem_from": "《登高》"}
    assert post_market._poem_verdict(read, set(), {post_market._poem_key(poem)}) == "duplicate"
    assert post_market._poem_verdict(read, {"《登高》"}, set()) == "banned"
    assert post_market._poem_verdict({"poem": "", "poem_from": ""}, set(), set()) == "empty"


def test_poem_only_body_passes_bracketed_ban_without_double_brackets(post_market):
    req = post_market._poem_only_body(
        {"model": "qwen-test"},
        {"sections": [{"h": "盘面总结", "p": "缩量分化"}]},
        {"kpi": {"date": "2026-12-15"}},
        ["《登高》"],
        [],
        [],
    )
    content = req["messages"][0]["content"]
    assert "《登高》" in content
    assert "《《登高》》" not in content
    assert "硬禁止" in content


def test_library_has_no_death_poem():
    data = _library()
    for pool in ("ancient", "friday"):
        for entry in data[pool]:
            assert "\u6b7b" not in entry["poem"], entry["poem_from"]


def test_poem_with_death_is_rejected(post_market):
    read = {"poem": "\u4eba\u751f\u81ea\u53e4\u8c01\u65e0\u6b7b\uff1f\u7559\u53d6\u4e39\u5fc3\u7167\u6c57\u9752\u3002", "poem_from": "\u300a\u8fc7\u96f6\u4e01\u6d0b\u300b"}
    assert post_market._poem_verdict(read, set(), set()) == "banned"


def test_fallback_skips_death_poem(post_market, monkeypatch):
    lib = {
        "ancient": [
            {"poem": "\u4eba\u751f\u81ea\u53e4\u8c01\u65e0\u6b7b\uff1f\u7559\u53d6\u4e39\u5fc3\u7167\u6c57\u9752\u3002", "poem_from": "\u300a\u8fc7\u96f6\u4e01\u6d0b\u300b", "poem_by": "\u6587\u5929\u7965", "poem_year": "\u5b8b", "moods": ["x"]},
            {"poem": "\u5343\u78e8\u4e07\u51fb\u8fd8\u575a\u52b2\uff0c\u4efb\u5c14\u4e1c\u897f\u5357\u5317\u98ce\u3002", "poem_from": "\u300a\u7af9\u77f3\u300b", "poem_by": "\u90d1\u71ee", "poem_year": "\u6e05", "moods": ["x"]},
        ],
        "friday": [],
    }
    monkeypatch.setattr(post_market, "_load_poem_library", lambda: lib)
    monkeypatch.setattr(post_market, "_is_friday", lambda d: False)
    monkeypatch.setattr(post_market, "_market_mood", lambda payload: "x")
    got = post_market._fallback_poem("2026-12-17", {}, set(), set())
    assert got and "\u6b7b" not in got["poem"]
    assert got["poem_from"] == "\u300a\u7af9\u77f3\u300b"
