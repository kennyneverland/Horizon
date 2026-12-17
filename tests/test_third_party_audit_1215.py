"""2026-12-15 第三方审计修订验收：晚报 7 项 + 早报 3 项。"""

from __future__ import annotations

import asyncio
import importlib.util
from datetime import datetime, timezone
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from scripts import catalysts  # noqa: E402
from scripts import post_market_page as page  # noqa: E402


@pytest.fixture(scope="module")
def pm():
    spec = importlib.util.spec_from_file_location(
        "_post_market_audit_1215", ROOT / "scripts" / "post_market.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- 晚报：外溢

def test_overflow_section_has_no_limit_chip_and_keeps_label():
    focus = {
        "主线": [
            {
                "theme": "电力",
                "badge": "未过共振线·盘面最强",
                "signal": "大连热电（2连板），观察明日能否继续晋级。",
                "stocks": [{"name": "大连热电", "role": "主攻", "tag": "2连板 · 热力"}],
            }
        ],
        "外溢": [
            {
                "theme": "智能电网",
                "signal": "",
                "stocks": [
                    {
                        "name": "地铁设计",
                        "role": "",
                        "tag": "首板",
                        "overflow_from": "智能电网",
                    }
                ],
            }
        ],
    }
    meta = {"电力": {"count": 10, "leader": "大连热电"}, "智能电网": {"count": 3}}
    html = page._focus_html(focus, meta, {}, {})
    assert "10 家涨停" in html
    assert "未过共振线·盘面最强" in html
    assert "概念外溢（不作推荐依据）" in html
    assert "外溢自智能电网（不作推荐理由）" in html
    assert "3 家涨停" not in html


def test_overflow_same_stock_in_two_themes_appears_once(pm):
    payload = {
        "concepts": {"301287": {"concepts": [{"name": "体育产业"}]}},
        "lhb": {"items": [{"name": "康力源", "code": "301287"}]},
    }
    read = {
        "focus": {
            "主线": [
                {"theme": "电力", "signal": "", "stocks": [{"name": "康力源", "role": "主攻", "tag": "首板", "sector": "体育"}]}
            ],
            "活跃": [
                {"theme": "冰雪经济", "signal": "", "stocks": [{"name": "康力源", "role": "", "tag": "首板", "sector": "体育"}]}
            ],
        }
    }
    pm._mark_theme_overflow(payload, read)
    rows = read["focus"]["外溢"]
    assert len(rows) == 1
    assert [s["name"] for s in rows[0]["stocks"]] == ["康力源"]


def test_focus_markdown_shows_badge_and_overflow_label(pm):
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "电力",
                    "badge": "未过共振线·盘面最强",
                    "signal": "大连热电（2连板），观察明日能否继续晋级。",
                    "stocks": [{"name": "大连热电", "role": "主攻", "tag": "2连板 · 热力"}],
                }
            ],
            "外溢": [
                {
                    "theme": "智能电网",
                    "signal": "",
                    "stocks": [
                        {"name": "地铁设计", "role": "", "tag": "首板", "overflow_from": "智能电网"}
                    ],
                }
            ],
        }
    }
    payload = {"matrix": {"day": {"lines": [{"name": "电力", "count": 9}]}}}
    lines = "\n".join(pm._focus_markdown(read, payload))
    assert "未过共振线·盘面最强" in lines
    assert "概念外溢（不作推荐依据）" in lines
    assert "外溢自智能电网（不作推荐理由）" in lines
    assert "9 家涨停" in lines


# ------------------------------------------------- 晚报：涨停（池未收录）口径

def _missing_payload(theme="电力", today="10.00%", code="001201", tag="未在涨停池 · 猪肉", sector="猪肉"):
    return {
        "kpi": {"date": "2026-12-14", "zt": 100},
        "matrix": {"day": {"lines": [{"name": theme, "count": 9}]}},
        "focus_pos": {"东瑞股份": {"today": today}},
        "read_placeholder": None,
        "stocks_code": code,
        "sector": sector,
        "tag": tag,
    }


def _missing_read(theme="电力", tag="未在涨停池 · 猪肉", sector="猪肉"):
    return {
        "focus": {
            "主线": [
                {
                    "theme": theme,
                    "signal": "",
                    "stocks": [
                        {
                            "name": "东瑞股份",
                            "role": "主攻",
                            "tag": tag,
                            "sector": sector,
                            "code": "001201",
                        }
                    ],
                }
            ]
        }
    }


@pytest.mark.parametrize(
    "code,today,hit",
    [
        ("001201", "9.69%", False),
        ("001201", "9.70%", True),   # 主板 10% 减 0.3
        ("301287", "19.70%", True),  # 创业板 20%
        ("301287", "19.69%", False),
        ("830799", "29.70%", True),  # 北交所 30%
        ("600001", "4.70%", True),   # ST 5%
        ("600001", "4.69%", False),
    ],
)
def test_mark_missing_limit_ups_by_board(pm, code, today, hit):
    payload = _missing_payload(theme="猪肉", today=today, code=code, tag="未在涨停池 · 猪肉")
    read = _missing_read(theme="猪肉", tag="未在涨停池 · 猪肉")
    read["focus"]["主线"][0]["stocks"][0]["code"] = code
    if code == "600001":
        read["focus"]["主线"][0]["stocks"][0]["name"] = "ST东瑞"
        payload["focus_pos"] = {"ST东瑞": {"today": today}}
    pm._mark_missing_limit_ups(payload, read)
    tag = read["focus"]["主线"][0]["stocks"][0]["tag"]
    if hit:
        assert tag == "涨停（池未收录） · 猪肉"
        assert payload["focus_limit_bonus"] == {"猪肉": 1}
    else:
        assert tag == "未在涨停池 · 猪肉"
        assert payload["focus_limit_bonus"] == {}


def test_missing_limit_bonus_not_added_to_theme_count_or_market_total(pm):
    """2026-12-15 审计 P1-4：池未收录的涨停只作附注，不再加到题材家数上。

    旧断言按「涨停（池未收录）也算进题材涨停家数」写成 10；同一题材在页面
    因此出现 13 与 14 两个数。现改为 bonus 单列，count 与主线追踪一致。
    """
    payload = _missing_payload(theme="猪肉", today="10.01%", tag="未在涨停池 · 猪肉")
    read = _missing_read(theme="猪肉", tag="未在涨停池 · 猪肉")
    pm._mark_missing_limit_ups(payload, read)
    meta = page._theme_meta(payload)
    assert meta["猪肉"]["count"] == 9
    assert meta["猪肉"]["bonus"] == 1
    assert payload["matrix"]["day"]["lines"][0]["count"] == 9
    assert payload["kpi"]["zt"] == 100


def test_overflow_stock_limit_up_not_counted_to_old_theme(pm):
    """外溢票先移出原题材，再计涨停家数：不能把它的涨停加到原题材上。"""
    payload = {
        "kpi": {"date": "2026-12-14"},
        "matrix": {"day": {"lines": [{"name": "电力", "count": 9}]}},
        "focus_pos": {"康力源": {"today": "20.00%"}},
        "concepts": {"301287": {"concepts": [{"name": "体育产业"}]}},
    }
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "电力",
                    "signal": "",
                    "stocks": [
                        {"name": "康力源", "role": "主攻", "tag": "未在涨停池 · 体育", "sector": "体育"}
                    ],
                }
            ]
        }
    }
    import scripts.post_market as real_pm

    monkey = lambda payload: {"康力源": "301287"}
    original = real_pm._name_code_map
    real_pm._name_code_map = monkey
    try:
        real_pm._mark_theme_overflow(payload, read)
        real_pm._mark_missing_limit_ups(payload, read)
    finally:
        real_pm._name_code_map = original
    assert read["focus"]["主线"] == []
    assert read["focus"]["外溢"][0]["stocks"][0]["name"] == "康力源"
    assert payload["focus_limit_bonus"] == {}
    assert page._theme_meta(payload)["电力"]["count"] == 9


# ------------------------------------------------------------ 晚报：盘面最强主线

def test_ensure_top_mainline_inserts_hard_slot(pm):
    payload = {
        "matrix": {
            "day": {
                "lines": [
                    {"name": "机器人概念", "count": 8, "leader": "华新精科"},
                    {"name": "电力", "count": 9, "leader": "大连热电"},
                    {"name": "人工智能", "count": 5, "leader": ""},
                ]
            }
        },
        "resonance": {"resonated": [{"name": "机器人概念"}]},
        "theme_watch": [
            {
                "theme": "电力",
                "members": [
                    {"name": "大连热电", "board": "2连板", "sub": "热力"},
                    {"name": "华电辽能", "board": "2连板", "sub": "储能"},
                    {"name": "杭州热电", "board": "2连板", "sub": "热力"},
                    {"name": "金开新能", "board": "首板", "sub": "火电"},
                ],
            }
        ],
    }
    read = {
        "focus": {
            "主线": [
                {"theme": "机器人概念", "signal": "", "stocks": [{"name": "华翔股份", "role": "主攻"}]},
                {"theme": "智能电网", "signal": "", "stocks": [{"name": "地铁设计", "role": "主攻"}]},
            ]
        }
    }
    pm._ensure_top_mainline(payload, read)
    main = read["focus"]["主线"]
    assert main[0]["theme"] == "电力"
    assert main[0]["badge"] == "未过共振线·盘面最强"
    assert [s["name"] for s in main[0]["stocks"]] == ["大连热电", "华电辽能", "杭州热电"]
    assert main[0]["stocks"][0]["role"] == "主攻"
    assert main[0]["signal"] == "大连热电（2连板），观察明日能否继续晋级。"
    assert main[1]["theme"] == "机器人概念"
    assert len(main) == 3


def test_ensure_top_mainline_marks_existing_without_duplicate(pm):
    payload = {
        "matrix": {"day": {"lines": [{"name": "电力", "count": 9}]}},
        "resonance": {"resonated": []},
    }
    read = {
        "focus": {
            "主线": [
                {"theme": "电力", "signal": "", "stocks": [{"name": "大连热电", "role": "主攻"}]}
            ]
        }
    }
    pm._ensure_top_mainline(payload, read)
    assert len(read["focus"]["主线"]) == 1
    assert read["focus"]["主线"][0]["badge"] == "未过共振线·盘面最强"


# ------------------------------------------------------- 晚报：观察点缺主语/板数

def test_signal_points_to_theme_member_adds_it_back_with_boards(pm, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    zt = tmp_path / "data" / "zt_pool"
    zt.mkdir(parents=True)
    (zt / "2026-12-14.json").write_text(
        json.dumps({"rows": [{"name": "华新精科", "boards": 4}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    payload = {
        "kpi": {"date": "2026-12-14"},
        "theme_watch": [
            {
                "theme": "机器人概念",
                "members": [{"name": "华新精科", "board": "4连板", "sub": "人形机器人"}],
            }
        ],
    }
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "华新精科若无法晋级5板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "华翔股份", "role": "主攻", "tag": "首板 · 机器人"}],
                }
            ]
        }
    }
    pm._prune_focus_signal_names(payload, read)
    item = read["focus"]["主线"][0]
    names = [s["name"] for s in item["stocks"]]
    assert "华新精科" in names
    added = next(s for s in item["stocks"] if s["name"] == "华新精科")
    assert added["role"] == "主攻"
    assert added["tag"] == "4连板 · 人形机器人"
    assert item["signal"] == "华新精科（4连板）若无法晋级5板，则需警惕板块退潮风险。"


def test_signal_points_to_outside_name_still_dropped(pm, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    payload = {
        "kpi": {"date": "2026-12-14"},
        "lhb": {"items": [{"name": "外地科技"}]},
        "theme_watch": [
            {"theme": "机器人概念", "members": [{"name": "华翔股份", "board": "首板", "sub": ""}]}
        ],
    }
    read = {
        "focus": {
            "主线": [
                {
                    "theme": "机器人概念",
                    "signal": "外地科技若无法晋级5板，则需警惕板块退潮风险。",
                    "stocks": [{"name": "华翔股份", "role": "主攻"}],
                }
            ]
        }
    }
    pm._prune_focus_signal_names(payload, read)
    sig = read["focus"]["主线"][0]["signal"]
    assert "外地科技" not in sig
    disk = json.loads((tmp_path / "data" / "focus_prune" / "2026-12-14.json").read_text(encoding="utf-8"))
    assert disk["dropped"][0]["names"] == ["外地科技"]


# ------------------------------------------------------------- 晚报：同股涨跌幅

def test_unify_close_pct_prefers_lhb_then_flows_without_daily(pm, monkeypatch):
    monkeypatch.setattr(pm.price_stage, "stage", lambda code: (None, "no_data"))
    payload = {
        "extra": {"flows": {"个股主力净额": [
            {"name": "华胜天成", "pct": "-7.66%"},
            {"name": "荣联科技", "pct": "-2.95%"},
        ]}},
        "lhb": {"items": [{"name": "荣联科技", "chg": "-2.81%", "code": "002642"}]},
        "renqi": {"rows": [{"name": "华胜天成", "pct": "-7.34%"}]},
        "focus_pos": {},
    }
    pm._unify_close_pct(payload)
    assert payload["extra"]["flows"]["个股主力净额"][0]["pct"] == "-7.66%"
    assert payload["renqi"]["rows"][0]["pct"] == "-7.66%"
    assert payload["lhb"]["items"][0]["chg"] == "-2.81%"
    assert payload["extra"]["flows"]["个股主力净额"][1]["pct"] == "-2.81%"


def test_unify_close_pct_uses_daily_closest(pm, monkeypatch):
    monkeypatch.setattr(pm.price_stage, "stage", lambda code: ({"today_num": -2.95}, "ok"))
    payload = {
        "extra": {"flows": {"个股主力净额": [{"name": "荣联科技", "pct": "-2.95%"}]}},
        "lhb": {"items": [{"name": "荣联科技", "chg": "-2.81%", "code": "002642"}]},
        "renqi": {"rows": [{"name": "荣联科技", "pct": "-2.81%"}]},
        "focus_pos": {},
    }
    pm._unify_close_pct(payload)
    assert payload["lhb"]["items"][0]["chg"] == "-2.95%"
    assert payload["renqi"]["rows"][0]["pct"] == "-2.95%"


# --------------------------------------------------------- 晚报：基准率与结论

def test_fix_base_rate_stance_rewrites_under_half(pm):
    payload = {
        "extra": {
            "forecast": {
                "common_next_phase": "修复期",
                "next_phase_distribution": "修复期 4/11（36.4%） · 待确认 4/11（36.4%）",
            }
        }
    }
    read = {
        "sections": [
            {
                "h": "趋势展望",
                "p": "降温期次日进入修复期的概率为36.4%，平均涨幅+0.20%。同意这一温和修复的判断，因为当前宽度指标并未极端恶化。看能否站上5日线。",
            }
        ]
    }
    pm._fix_base_rate_stance(payload, read)
    p = read["sections"][0]["p"]
    assert "同意这一" not in p
    assert "基准率显示修复期概率仅36.4%，不足半数，不能把修复期当基准情形" in p
    assert "当前宽度指标并未极端恶化" in p
    assert p.endswith("看能否站上5日线。")


def test_fix_base_rate_stance_keeps_half_or_more(pm):
    payload = {
        "extra": {
            "forecast": {
                "common_next_phase": "修复期",
                "next_phase_distribution": "修复期 6/11（54.5%） · 待确认 3/11（27.3%）",
            }
        }
    }
    original = "同意这一温和修复的判断，因为当前宽度指标并未极端恶化。"
    read = {"sections": [{"h": "趋势展望", "p": original}]}
    pm._fix_base_rate_stance(payload, read)
    assert read["sections"][0]["p"] == original


# ------------------------------------------------------------ 晚报：催化错配

def test_catalyst_boards_match_title_subject_only():
    strength = [{"name": "农业", "pct": "+0.5%"}, {"name": "软件产业", "pct": "+1.2%"}]
    text = "【山东发布软件产业高质量发展行动计划】提出做强软件产业，省农业农村厅配套支持。"
    hits = catalysts._boards(text, strength)
    assert [h["name"] for h in hits] == ["软件产业"]


def test_catalyst_boards_hit_when_agriculture_in_title():
    strength = [{"name": "农业", "pct": "+0.5%"}, {"name": "软件产业", "pct": "+1.2%"}]
    text = "【农业农村部发布批发价格监测】本周农产品价格平稳。"
    hits = catalysts._boards(text, strength)
    assert [h["name"] for h in hits] == ["农业"]


def test_catalyst_boards_ignore_body_after_first_sentence():
    strength = [{"name": "农业", "pct": "+0.5%"}, {"name": "软件产业", "pct": "+1.2%"}]
    text = "山东部署软件产业高质量发展。省农业农村厅配套支持。"
    hits = catalysts._boards(text, strength)
    assert [h["name"] for h in hits] == ["软件产业"]


# ------------------------------------------------------------ 早报：串稿清洗

def test_drop_cross_topic_blocks_removes_putailai_context():
    from src.ai.enricher import _drop_cross_topic_blocks
    from src.models import ArtifactSource, ContentBlock

    blocks = [
        ContentBlock(id="background", title="背景", content="璞泰来隔膜项目落地，公司产能扩张。", source_refs=["s1"]),
        ContentBlock(id="impact", title="影响", content="央行投放流动性，证监会部署稳市。", source_refs=["s1", "s2"]),
        ContentBlock(id="summary", title="摘要", content="央行开展MLF操作。", source_refs=["s2"]),
    ]
    sources = {
        "s1": ArtifactSource(id="s1", title="璞泰来隔膜项目", url="https://example.com/1"),
        "s2": ArtifactSource(id="s2", title="央行开展MLF", url="https://example.com/2"),
    }
    kept, kept_sources, dropped = _drop_cross_topic_blocks(
        "央行开展MLF操作 证监会部署稳市", blocks, sources, ["璞泰来", "华胜天成"]
    )
    assert [b.id for b in kept] == ["impact", "summary"]
    assert list(kept_sources) == ["s2"]
    assert ("background", "璞泰来") in dropped
    assert ("source:s1", "璞泰来") in dropped
    assert kept[0].source_refs == ["s2"]


def test_drop_cross_topic_blocks_keeps_when_title_is_the_stock():
    from src.ai.enricher import _drop_cross_topic_blocks
    from src.models import ArtifactSource, ContentBlock

    blocks = [ContentBlock(id="background", title="背景", content="璞泰来隔膜项目落地。", source_refs=["s1"])]
    sources = {"s1": ArtifactSource(id="s1", title="璞泰来隔膜项目", url="https://example.com/1")}
    kept, kept_sources, dropped = _drop_cross_topic_blocks(
        "璞泰来隔膜项目投产", blocks, sources, ["璞泰来"]
    )
    assert [b.id for b in kept] == ["background"]
    assert list(kept_sources) == ["s1"]
    assert dropped == []


def test_enrich_item_clears_themes_after_cross_drop(monkeypatch):
    from src.ai import enricher as en
    from src.models import (
        ArtifactSource,
        ClassificationResult,
        ContentAnalysis,
        ContentBlock,
        ContentItem,
        ProcessingResult,
        SourceType,
    )

    item = ContentItem(
        id="rss:audit:1",
        source_type=SourceType.RSS,
        title="央行开展MLF操作 证监会部署稳市",
        url="https://example.com/news",
        content="央行投放流动性。",
        published_at=datetime.now(timezone.utc),
        profile="tech-news",
        metadata={"ashare_themes": [{"theme": "锂电"}]},
        processing=ProcessingResult(
            classification=ClassificationResult(profile="tech-news", method="source_override"),
            analysis=ContentAnalysis(score=8.0, reason="x", summary="y", tags=[], tradability=1),
        ),
    )
    enricher = object.__new__(en.ContentEnricher)
    enricher.profiles = SimpleNamespace(get=lambda name: None)
    enricher.languages = ["zh"]
    enricher._stock_names = lambda: ["璞泰来", "华胜天成"]

    async def plan(it, profile):
        return []

    async def gen(it, profile, language, tool_results):
        return en.GeneratedArtifact(
            title="央行开展MLF操作",
            blocks=[
                ContentBlock(id="background", title="背景", content="璞泰来隔膜项目落地。", source_refs=["s1"]),
                ContentBlock(id="impact", title="影响", content="央行投放流动性。", source_refs=["s1", "s2"]),
            ],
        )

    async def refresh(it):
        return None

    enricher._plan_and_execute_tools = plan
    enricher._generate_artifact = gen
    enricher._expand_request_source_refs = lambda blocks, tr: None
    enricher._validate_blocks = lambda blocks, profile, tr: None
    enricher._sources_from_tool_results = lambda tr: {
        "s1": ArtifactSource(id="s1", title="璞泰来隔膜项目", url="https://example.com/1"),
        "s2": ArtifactSource(id="s2", title="央行开展MLF", url="https://example.com/2"),
    }
    enricher._refresh_themes = refresh

    asyncio.run(enricher._enrich_item(item))
    artifact = item.processing.artifacts["zh"]
    assert [b.id for b in artifact.blocks] == ["impact"]
    assert [s.id for s in artifact.sources] == ["s2"]
    assert item.metadata["ashare_themes"] == []


# ------------------------------------------------- 早报：小名单也过主营闸门

def test_rank_members_raw_applies_business_gate_for_small_lists():
    from src.ai.enricher import ContentEnricher

    enricher = object.__new__(ContentEnricher)
    enricher._used_tickers = {}
    profiles = {
        "齐心集团": "纺织服装 93%",
        "万通发展": "房地产 80%",
        "同星科技": "液冷服务器 90%",
        "英维克": "精密温控 85%",
    }

    async def annotate(members):
        return {m: profiles.get(m, "") for m in members}

    enricher._member_profiles = SimpleNamespace(annotate=annotate)
    members = ["齐心集团", "万通发展", "同星科技", "英维克"]
    out = asyncio.run(enricher._rank_members_raw(None, "液冷服务器", members))
    assert out == ["同星科技", "英维克"]


# --------------------------------------------------------- 早报：tradability 规则

def test_analysis_rules_move_strict_tradability_out_of_shared_prompt():
    """2026-12-17 用户确认：tradability 只保留在中国股市版块，不进入共享提示词。"""
    from src.ai.prompting import analysis

    rules = analysis.ANALYSIS_RULES
    assert "只有同行业、同主题、海外扩产或海外初创融资，却点不出具体 A 股承接的，一律判 0，不要判 1" not in rules
    assert "Faraday Future" not in rules
    assert "tradability" not in rules
    china = (ROOT / "profiles/china-market/analysis.md").read_text(encoding="utf-8")
    assert "# tradability 判定（中国股市）" in china
    assert '返回 JSON 时必须包含 `"tradability": 0、1 或 2`' in china
