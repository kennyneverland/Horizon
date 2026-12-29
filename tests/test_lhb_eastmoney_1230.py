# -*- coding: utf-8 -*-
"""2026-12-30：龙虎榜主源切东财当日榜。

口径：只取当日榜（东财 EXPLANATION 不含「连续／期间／内」）；同一只票多条
当日榜原因按代码去重；席位取当日榜同一 TRADE_ID 的买卖前五明细，买一 =
买入额最大者，seat_buy_pct = 买一买入额 ÷ 当日总成交额（TOTAL_BUYRIO），
seat_org_ratio = 机构专用席位数 ÷ 买卖席位总数。东财不足 10 只才用同花顺兜底。
"""
from __future__ import annotations

import scripts.post_market as pm
from src.processing import eastmoney


def _detail(code, name, net, reason, trade_id, chg=9.99):
    return {
        "SECURITY_CODE": code,
        "SECURITY_NAME_ABBR": name,
        "CHANGE_RATE": chg,
        "BILLBOARD_NET_AMT": net,
        "EXPLANATION": reason,
        "TRADE_ID": trade_id,
    }


def _seat(code, dept, buy, buyrio, trade_id, reason, sell=0.0):
    return {
        "SECURITY_CODE": code,
        "OPERATEDEPT_NAME": dept,
        "BUY": buy,
        "SELL": sell,
        "TOTAL_BUYRIO": buyrio,
        "TRADE_ID": trade_id,
        "EXPLANATION": reason,
    }


def test_lhb_takes_single_day_board_only_and_dedupes(monkeypatch):
    rows = [
        # 3 日榜净额再大也不能进排名
        _detail("002212", "天融信", 3.03e8, "连续三个交易日内，涨幅偏离值累计达到20%的证券", 2),
        _detail("002491", "通鼎互联", 3.49e8, "连续三个交易日内，涨幅偏离值累计达到20%的证券", 3),
        _detail("002212", "天融信", 1.50e8, "日涨幅偏离值达到7%的前5只证券", 1),
        # 同一只票两条当日榜原因、净额相同 → 只留一条
        _detail("002086", "东方海洋", 1.40e8, "日换手率达到20%的前5只证券", 4),
        _detail("002086", "东方海洋", 1.40e8, "日振幅值达到15%的前5只证券", 5),
        _detail("000066", "中国长城", 3.90e8, "日涨幅偏离值达到7%的前5只证券", 6),
    ]

    def fake_report(name, params, timeout=eastmoney.TIMEOUT, page=1):
        if name == "RPT_DAILYBILLBOARD_DETAILSNEW":
            # 东财报表按净额降序返回，假数据照同一顺序给
            return sorted(rows, key=lambda r: -r["BILLBOARD_NET_AMT"])
        return []

    monkeypatch.setattr(eastmoney, "_report", fake_report)
    out = eastmoney.lhb("2026-12-29")
    items = out["items"]
    assert out["source"] == "eastmoney"
    assert [x["code"] for x in items] == ["000066", "002212", "002086"]
    assert items[1]["net"] == "+1.50 亿"
    assert items[1]["reason"] == "日涨幅偏离值达到7%的前5只证券"
    assert "002491" not in [x["code"] for x in items]


def test_lhb_seats_use_same_trade_id_and_count_org_positions(monkeypatch):
    day = "日涨幅偏离值达到7%的前5只证券"
    other = "日振幅值达到15%的前5只证券"
    multi = "连续三个交易日内，涨幅偏离值累计达到20%的证券"
    detail = [_detail("000066", "中国长城", 3.90e8, day, 100)]
    buy = [
        # 同一票另一条当日榜原因（不同 TRADE_ID）不混入
        _seat("000066", "某异原因营业部", 9.9e8, 0.5, 101, other),
        _seat("000066", "深股通专用", 1.34e8, 0.0506, 100, day),
        _seat("000066", "机构专用", 5.6e7, 0.0214, 100, day),
        _seat("000066", "开源证券西安西大街", 7.2e7, 0.0273, 100, day),
        # 3 日榜的席位，买入额最大也不能取
        _seat("000066", "三日榜大席位", 8.8e8, 0.6, 999, multi),
    ]
    sell = [
        _seat("000066", "机构专用", 0.0, 0.0, 100, day, sell=5.0e7),
        _seat("000066", "深股通专用", 1.34e8, 0.0506, 100, day, sell=6.7e7),
        _seat("000066", "国信证券浙江互联网", 1.1e7, 0.004, 100, day, sell=1.8e7),
    ]

    def fake_report(name, params, timeout=eastmoney.TIMEOUT, page=1):
        if name == "RPT_DAILYBILLBOARD_DETAILSNEW":
            return list(detail)
        if name == "RPT_BILLBOARD_DAILYDETAILSBUY":
            return list(buy)
        if name == "RPT_BILLBOARD_DAILYDETAILSSELL":
            return list(sell)
        return []

    monkeypatch.setattr(eastmoney, "_report", fake_report)
    item = eastmoney.lhb("2026-12-29")["items"][0]
    assert item["seat"] == "深股通专用"
    assert abs(item["seat_buy_pct"] - 0.0506) < 1e-9
    # 买入 3 席 + 卖出 3 席，机构专用占 2 席 → 33.3%
    assert item["seat_total"] == 6 and item["seat_org_count"] == 2
    assert item["seat_org_ratio"] == "33.3%"


def test_lhb_without_sell_detail_leaves_org_ratio_blank(monkeypatch):
    day = "日涨幅偏离值达到7%的前5只证券"
    detail = [_detail("000066", "中国长城", 3.90e8, day, 100)]
    buy = [_seat("000066", "机构专用", 5.6e7, 0.0214, 100, day)]

    def fake_report(name, params, timeout=eastmoney.TIMEOUT, page=1):
        if name == "RPT_DAILYBILLBOARD_DETAILSNEW":
            return list(detail)
        if name == "RPT_BILLBOARD_DAILYDETAILSBUY":
            return list(buy)
        if name == "RPT_BILLBOARD_DAILYDETAILSSELL":
            raise RuntimeError("sell down")
        return []

    monkeypatch.setattr(eastmoney, "_report", fake_report)
    item = eastmoney.lhb("2026-12-29")["items"][0]
    assert item["seat"] == "机构专用"
    assert abs(item["seat_buy_pct"] - 0.0214) < 1e-9
    # 卖出明细缺，分母不完整：不写 seat_total / seat_org_ratio，不补 0
    assert "seat_total" not in item and "seat_org_ratio" not in item


def test_resolve_lhb_prefers_eastmoney_then_ths_then_site(monkeypatch):
    em_ok = {"items": [{"name": f"东财{i}"} for i in range(10)], "source": "eastmoney"}
    monkeypatch.setattr(pm.eastmoney, "lhb", lambda date: em_ok)
    monkeypatch.setattr(
        pm, "_ths_lhb", lambda date, errors: (_ for _ in ()).throw(AssertionError("不该调同花顺"))
    )
    doc, src = pm._resolve_lhb("2026-12-29", [], {"items": [{"name": "站点"}]})
    assert src == "eastmoney" and doc is em_ok

    errors: list = []
    monkeypatch.setattr(pm.eastmoney, "lhb", lambda date: {"items": [{"name": "少"}]})
    ths_ok = {"items": [{"name": f"同花顺{i}"} for i in range(10)], "source": "ths_finance"}
    monkeypatch.setattr(pm, "_ths_lhb", lambda date, errors: ths_ok)
    doc2, src2 = pm._resolve_lhb("2026-12-29", errors, {"items": [{"name": "站点"}]})
    assert src2 == "ths_finance" and doc2 is ths_ok
    assert any("转同花顺兜底" in e for e in errors)

    errors2: list = []
    monkeypatch.setattr(
        pm.eastmoney, "lhb", lambda date: (_ for _ in ()).throw(RuntimeError("down"))
    )
    monkeypatch.setattr(pm, "_ths_lhb", lambda date, errors: {"items": []})
    site = {"items": [{"name": "站点"}]}
    doc3, src3 = pm._resolve_lhb("2026-12-29", errors2, site)
    assert src3 == "" and doc3 is site
    assert any("eastmoney lhb: down" in e for e in errors2)
