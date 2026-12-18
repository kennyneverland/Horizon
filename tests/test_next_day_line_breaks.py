"""早报主线概念解析：重点观察、早盘动向、另可关注各占一行。"""

from __future__ import annotations

import src.processing.next_day as next_day


def _row(theme, signal, early, names, roles, tags, early_names=()):
    return {
        "bucket": "主线",
        "theme": theme,
        "badge": "",
        "signal": signal,
        "early": early,
        "early_names": list(early_names),
        "stocks": names,
        "roles": roles,
        "tags": tags,
        "limit_up": [0] * len(names),
        "matched": [],
        "stories": 0,
    }


def test_watch_lines_get_markdown_hard_breaks():
    result = {
        "rows": [
            _row(
                "机器人概念",
                "若无法晋级5板，则需警惕板块退潮风险。",
                "",
                ["华翔股份", "艾芬达", "景业智能"],
                ["主攻", "主攻", "主攻"],
                ["未在涨停池·3D打印", "未在涨停池·智能家居", "未在涨停池·机器人"],
            ),
            _row(
                "智能电网",
                "望变电气若维持强势且板块内新增涨停超过2家，则确认为新支线。",
                "闽东电力 断板（昨首板·绿色电力）",
                ["闽东电力", "地铁设计", "福能股份"],
                ["主攻", "主攻", "补涨"],
                ["首板·绿色电力", "未在涨停池·新型城镇化", ""],
                early_names=["闽东电力"],
            ),
        ],
        "fresh": [],
        "source_date": "2026-12-14",
        "gap_days": 0,
    }
    out = next_day.render_matrix(result)
    assert (
        "- **机器人概念**  \n"
        "  重点观察：若无法晋级5板，则需警惕板块退潮风险。  \n"
        "  另可关注：华翔股份（未在涨停池·3D打印）、艾芬达（未在涨停池·智能家居）、景业智能（未在涨停池·机器人）\n"
    ) in out
    assert (
        "- **智能电网**  \n"
        "  重点观察：望变电气若维持强势且板块内新增涨停超过2家，则确认为新支线。  \n"
        "  早盘动向：闽东电力 断板（昨首板·绿色电力）  \n"
        "  另可关注：地铁设计（未在涨停池·新型城镇化）、福能股份（主线补涨）\n"
    ) in out
    assert "\n  重点观察：" in out
    assert "\n  早盘动向：" in out
    assert "\n  另可关注：" in out


def test_another_watch_excludes_signal_subject():
    """重点观察的 signal 主语不再重复进另可关注（2026-12-18 早报反馈）。"""
    result = {
        "rows": [
            _row(
                "AI应用",
                "诺禾致源（首板）若网络安全板块走强，则AI安全逻辑强化",
                "",
                ["诺禾致源"],
                [""],
                ["首板 · 基因测序"],
            ),
            _row(
                "减速器",
                "福达股份（未在涨停池）若放量站上前期平台，则启动加速",
                "",
                ["福达股份", "金道科技"],
                ["", ""],
                ["收敛最紧的一档", "机械设备细分龙头"],
            ),
        ],
        "fresh": [],
        "source_date": "2026-12-17",
        "gap_days": 0,
    }
    out = next_day.render_matrix(result)
    assert "  另可关注：诺禾致源" not in out
    assert out.count("诺禾致源") == 1
    assert out.count("福达股份") == 1
    assert "  另可关注：金道科技（机械设备细分龙头）" in out
