# -*- coding: utf-8 -*-
"""2026-12-22 晚报：signal 缺「若」条件、活跃档为空要有校验与告警。"""
import scripts.post_market as pm


def test_signal_without_if_clause_is_blanked(capsys):
    read = {
        "focus": {
            "主线": [
                {"theme": "机器人概念", "signal": "则需警惕板块退潮风险；否则主线延续。"},
                {"theme": "数字经济", "signal": "海能达（3连板）若无法晋级四板，则需警惕退潮。"},
            ],
            "活跃": [{"theme": "减速器", "signal": "若板块放量，则关注。"}],
        }
    }
    pm._check_focus_contract(read)
    rows = read["focus"]["主线"]
    assert rows[0]["signal"] == ""
    assert rows[1]["signal"].startswith("海能达")
    err = capsys.readouterr().err
    assert "机器人概念" in err and "缺「若」" in err


def test_empty_active_bucket_warns(capsys):
    read = {"focus": {"主线": [{"theme": "机器人概念", "signal": "若模塑科技继续晋级，则延续。"}]}}
    pm._check_focus_contract(read)
    assert "活跃档为空" in capsys.readouterr().err
