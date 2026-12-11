# -*- coding: utf-8 -*-
"""美股异动：自建池子的排序、门槛与映射。

2026-12-08 定：这块从连板网早盘页改成自己算。它挑哪六只、归到哪条线，原来是
黑盒；它改版丢了映射热度，我们只能干看着。现在池子、门槛、映射都在仓库里。

这里钉四件事：
- 不到门槛的不进榜；
- 按 |涨跌幅| 降序，不看正负（跌 10% 和涨 10% 一样重要）；
- 映射接得上，且不改变排序；
- 没有映射的票照常进榜，只是不带题材（渲染层会标「暂无对应题材」）。
"""

from __future__ import annotations

from src.processing import us_movers as um


def _rows(**kw):
    return {code: {"name": name, "pct": pct, "stamp": ""} for code, (name, pct) in kw.items()}


def test_below_threshold_is_dropped():
    rows = _rows(nvda=("英伟达", -2.0), mu=("美光", -6.7))
    out = um.rank_movers(rows, {})
    assert [r["us"] for r in out] == ["美光"]


def test_sorted_by_absolute_move():
    rows = _rows(
        a=("跌得少", -3.5),
        b=("跌得多", -12.0),
        c=("涨得多", +8.0),
    )
    out = um.rank_movers(rows, {})
    assert [r["us"] for r in out] == ["跌得多", "涨得多", "跌得少"]


def test_mapping_attached_without_changing_order():
    rows = _rows(mu=("美光", -6.7), tsla=("特斯拉", -10.4))
    mapping = {"mu": ["存储芯片"], "tsla": ["机器人", "汽车零部件"]}
    out = um.rank_movers(rows, mapping)
    assert [r["us"] for r in out] == ["特斯拉", "美光"]
    assert [t["name"] for t in out[0]["themes"]] == ["机器人", "汽车零部件"]
    # rank 留 0：渲染层会用题材池的热度补上
    assert all(t["rank"] == 0 for t in out[0]["themes"])


def test_unmapped_ticker_still_listed():
    rows = _rows(smr=("NuScale", -9.0))
    out = um.rank_movers(rows, {})
    assert len(out) == 1
    assert out[0]["themes"] == []


def test_top_n_cap():
    rows = {("c%d" % i): {"name": "x%d" % i, "pct": -10.0 - i, "stamp": ""} for i in range(20)}
    out = um.rank_movers(rows, {})
    assert len(out) == um.TOP_N


def test_map_themes_exist_in_theme_pool():
    """映射里写的题材名必须能在题材池查到，否则热度永远为空。"""
    import json
    from pathlib import Path

    root = Path(um.__file__).resolve().parents[2]
    pool = json.loads((root / "data" / "theme_pool" / "pool.json").read_text(encoding="utf-8"))
    names = set((pool.get("themes") or {}).keys())
    mapping = um._load_map()
    assert mapping, "映射表不该是空的"
    missing = sorted({t for themes in mapping.values() for t in themes if t not in names})
    assert not missing, "这些题材名在题材池里查不到: %s" % missing


def test_parse_real_sina_payload():
    """用 2026-12-08 实测的新浪响应片段验证解析。"""
    raw = (
        'var hq_str_gb_nvda="英伟达,130.8700,-5.72,2026-12-08 13:01:00,1";' + chr(10)
        + 'var hq_str_gb_tsla="特斯拉,368.1200,-10.36,2026-12-08 13:01:00,1";' + chr(10)
        + 'var hq_str_gb_pstg="";'
    )
    rows = um._parse(raw)
    assert set(rows) == {"nvda", "tsla"}
    assert rows["nvda"]["name"] == "英伟达"
    assert rows["nvda"]["pct"] == -5.72
    assert rows["tsla"]["pct"] == -10.36
    # 空报价直接丢掉，不能当成 0%
    assert "pstg" not in rows

def test_curated_list_survives_an_empty_auto_universe(monkeypatch, tmp_path):
    """自动池拿不到时，手工池必须还在——费半中小票、半导体 ETF、中概不能跟着一起消失。"""
    import asyncio

    monkeypatch.setattr(um, "UNIVERSE_PATH", tmp_path / "universe.json")

    async def _empty(client):
        return [], [], 0, {}

    monkeypatch.setattr(um, "_fetch_universe", _empty)
    codes = asyncio.run(um.load_universe(client=None))
    assert set(um.CURATED).issubset(set(codes))


def test_auto_universe_merges_with_curated_without_duplicates(monkeypatch, tmp_path):
    import asyncio

    monkeypatch.setattr(um, "UNIVERSE_PATH", tmp_path / "universe.json")

    async def _auto(client):
        return ["aapl", "nvda"], ["newco"], 3, {}

    monkeypatch.setattr(um, "_fetch_universe", _auto)
    codes = asyncio.run(um.load_universe(client=None))
    assert len(codes) == len(set(codes)), "合并后不该有重复代码"
    assert "newco" in codes
    assert "aapl" in codes and "nvda" in codes
    # 手工池里的票同时也在自动池时，只留一份
    assert codes.count("nvda") == 1


def test_stale_universe_is_rebuilt(monkeypatch, tmp_path):
    import asyncio, json

    path = tmp_path / "universe.json"
    path.write_text(
        json.dumps({"built_at": "2020-01-01", "nasdaq": ["old1"], "nyse": ["old2"]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(um, "UNIVERSE_PATH", path)

    async def _auto(client):
        return ["fresh1"], ["fresh2"], 2, {}

    monkeypatch.setattr(um, "_fetch_universe", _auto)
    codes = asyncio.run(um.load_universe(client=None))
    assert "fresh1" in codes and "fresh2" in codes
    assert "old1" not in codes
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["nasdaq"] == ["fresh1"] and doc["nyse"] == ["fresh2"]


def test_fresh_universe_is_reused_without_refetch(monkeypatch, tmp_path):
    import asyncio, json
    from datetime import datetime

    path = tmp_path / "universe.json"
    today = datetime.now(um.CST).strftime("%Y-%m-%d")
    # names 键是「新格式」的一部分：缺了它按旧格式处理会重建，
    # 这条测的是「新鲜就不重抓」，样本必须是完整的新格式。
    path.write_text(
        json.dumps(
            {
                "built_at": today,
                "nasdaq": ["cached1"],
                "nyse": ["cached2"],
                "names": {"cached1": "Cached Corp"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(um, "UNIVERSE_PATH", path)

    called = []

    async def _auto(client):
        called.append(1)
        return ["should_not_be_used"], [], 0, {}

    monkeypatch.setattr(um, "_fetch_universe", _auto)
    codes = asyncio.run(um.load_universe(client=None))
    assert "cached1" in codes and "cached2" in codes
    assert not called, "缓存还在有效期内不该重新翻页"


def test_legacy_universe_format_is_rebuilt(monkeypatch, tmp_path):
    """旧格式（只有 codes、不分交易所）当过期处理，按新口径重建。"""
    import asyncio, json
    from datetime import datetime

    path = tmp_path / "universe.json"
    today = datetime.now(um.CST).strftime("%Y-%m-%d")
    path.write_text(json.dumps({"built_at": today, "codes": ["legacy1"]}), encoding="utf-8")
    monkeypatch.setattr(um, "UNIVERSE_PATH", path)

    async def _auto(client):
        return ["nd1"], ["ny1"], 1, {}

    monkeypatch.setattr(um, "_fetch_universe", _auto)
    codes = asyncio.run(um.load_universe(client=None))
    assert "nd1" in codes and "ny1" in codes
    assert "legacy1" not in codes


def test_quotas_are_200_nasdaq_and_100_nyse():
    """配额是 2026-12-08 用户拍定的口径，改动必须显式。"""
    assert um.NASDAQ_SIZE == 200
    assert um.NYSE_SIZE == 100


def test_leveraged_etf_does_not_take_a_stock_slot():
    """杠杆 ETF 自带 3 倍放大，跌幅总是排最前；它不能占掉个股的 8 个位置。"""
    rows = _rows(soxl=("半导体ETF三倍做多", -12.67), soxs=("半导体ETF三倍做空", +12.99))
    for i in range(8):
        rows["s%d" % i] = {"name": "个股%d" % i, "pct": -4.0 - i * 0.1, "stamp": ""}
    out = um.rank_movers(rows, {})
    stocks = [r for r in out if r["kind"] == "stock"]
    etfs = [r for r in out if r["kind"] == "etf"]
    assert len(stocks) == um.TOP_N
    # 8 个名额全给个股，没有被 ETF 挤掉
    assert all(r["code"].startswith("s") for r in stocks)
    assert {r["code"] for r in etfs} == {"soxl", "soxs"}


def test_etf_listed_after_stocks():
    """ETF 排在个股之后；位置按声明顺序固定，不按当天涨跌重排。"""
    rows = _rows(
        soxs=("三倍做空", +12.99),
        soxl=("三倍做多", -12.67),
        nvda=("英伟达", -5.0),
    )
    out = um.rank_movers(rows, {})
    assert [r["kind"] for r in out] == ["stock", "etf", "etf"]
    # 做多在前、做空在后：即使做空那只涨得更多也不换位，读者不必每天重新认左右。
    assert [r["code"] for r in out[1:]] == ["soxl", "soxs"]


def test_etf_ignores_threshold_and_is_always_printed():
    """2026-12-11 用户拍定：外盘 ETF 不受涨跌幅限制，始终出现。

    12-08 那版是 ETF 与个股同一 3% 门槛，动 1.2% 就整行消失。固定参照不该
    因为当天没动就不印——「今天没怎么动」本身就是要看的事实。
    """
    rows = _rows(
        soxl=("三倍做多", -1.2),
        chau=("二倍做多沪深300", +0.4),
        nvda=("英伟达", -2.0),
    )
    out = um.rank_movers(rows, {})
    codes = [r["code"] for r in out]
    # 个股 nvda 只有 2%，仍被门槛挡掉；两只 ETF 照印
    assert "nvda" not in codes
    assert codes == ["soxl", "chau"]


def test_index_etf_is_recognised():
    """指数/债券 ETF 不能占真公司的名额。名称带 ETF 字样的新品也要拦住。"""
    assert um.is_index_etf("qqq", "Invesco QQQ Trust")
    assert um.is_index_etf("vtwo", "领航 罗素2000 ETF")
    assert um.is_index_etf("newthing", "Some New ETF")
    # 真公司不能被误伤
    assert not um.is_index_etf("nvda", "NVIDIA Corporation")
    assert not um.is_index_etf("ntrs", "Northern Trust Corporation")
    assert not um.is_index_etf("etn", "Eaton Corporation")


def test_leveraged_semis_etf_stays_curated_not_index():
    """SOXL/SOXS 不在指数 ETF 名单里，它们走单列渲染。"""
    assert not um.is_index_etf("soxl", "半导体ETF-Direxion Daily三倍做多")


def test_rebuild_universe_ignores_a_fresh_cache(monkeypatch, tmp_path):
    """定时任务调的是 rebuild，它不能像 load 那样看缓存。

    否则周一那跑一次什么都不会发生：缓存七天内都是新的，不去拉。
    """
    import asyncio, json
    from datetime import datetime

    path = tmp_path / "universe.json"
    today = datetime.now(um.CST).strftime("%Y-%m-%d")
    path.write_text(
        json.dumps({"built_at": today, "nasdaq": ["cached"], "nyse": ["cached2"]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(um, "UNIVERSE_PATH", path)

    called = []

    async def _auto(client):
        called.append(1)
        return ["nd1"], ["ny1"], 5, {}

    monkeypatch.setattr(um, "_fetch_universe", _auto)
    nasdaq, nyse, pages, names = asyncio.run(um.rebuild_universe(client=None))
    assert called, "rebuild 必须真去拉，不能读缓存"
    assert (nasdaq, nyse, pages) == (["nd1"], ["ny1"], 5)


def test_clean_company_name_strips_legal_suffix():
    """拿去 Google News 搜的名字要干净：法定后缀只添噪。"""
    assert um.clean_company_name("SanDisk Corp") == "SanDisk"
    assert um.clean_company_name("Tesla Inc") == "Tesla"
    assert um.clean_company_name("Apple Inc.") == "Apple"
    # 多个后缀叠在一起时，切到第一个就行
    assert um.clean_company_name("Credo Technology Group Holding Ltd") == "Credo Technology"
    # 空串原样返回，不能变成 None
    assert um.clean_company_name("") == ""
    # 不带后缀的名字不动
    assert um.clean_company_name("CrowdStrike") == "CrowdStrike"


# ---------------------------------------------------------------------------
# 异动新闻的时间窗与取舍
# ---------------------------------------------------------------------------


def _mover_item(query, hours_ago, now):
    """造一条异动 query 回来的条目，只带筛选用得到的字段。"""
    from types import SimpleNamespace
    from datetime import timedelta

    return SimpleNamespace(
        metadata={"gn_query": query},
        published_at=now - timedelta(hours=hours_ago),
    )


def test_filter_drops_items_outside_window():
    from datetime import datetime, timezone
    from src.processing.us_movers import filter_mover_items

    now = datetime(2026, 12, 8, 1, 40, tzinfo=timezone.utc)
    items = [
        _mover_item("SanDisk", 2, now),   # 窗口内
        _mover_item("SanDisk", 30, now),  # 超 24 小时
    ]
    kept, stats = filter_mover_items(items, {"SanDisk"}, now=now)
    assert len(kept) == 1
    assert stats["SanDisk"] == {"recalled": 2, "in_window": 1, "kept": 1}


def test_filter_keeps_two_earliest_per_query():
    """同一只票最多留 2 条，且是最早的两条——最早那条最接近驱动源头。"""
    from datetime import datetime, timezone
    from src.processing.us_movers import filter_mover_items

    now = datetime(2026, 12, 8, 1, 40, tzinfo=timezone.utc)
    items = [
        _mover_item("Tesla", 1, now),
        _mover_item("Tesla", 10, now),
        _mover_item("Tesla", 5, now),
    ]
    kept, stats = filter_mover_items(items, {"Tesla"}, now=now)
    assert len(kept) == 2
    hours = sorted((now - item.published_at).total_seconds() / 3600 for item in kept)
    assert hours == [5.0, 10.0]  # 不是最近的 1 小时那条
    assert stats["Tesla"]["kept"] == 2


def test_filter_leaves_other_sections_untouched():
    """不是异动 query 回来的条目原样放行，年龄再大也不动。"""
    from datetime import datetime, timezone
    from src.processing.us_movers import filter_mover_items

    now = datetime(2026, 12, 8, 1, 40, tzinfo=timezone.utc)
    other = _mover_item("AI hardware", 100, now)
    items = [other, _mover_item("SanDisk", 2, now)]
    kept, stats = filter_mover_items(items, {"SanDisk"}, now=now)
    assert other in kept
    assert "AI hardware" not in stats


def test_filter_noop_without_mover_queries():
    from datetime import datetime, timezone
    from src.processing.us_movers import filter_mover_items

    now = datetime(2026, 12, 8, 1, 40, tzinfo=timezone.utc)
    items = [_mover_item("SanDisk", 50, now)]
    kept, stats = filter_mover_items(items, set(), now=now)
    assert len(kept) == 1
    assert stats == {}


def test_filter_treats_naive_timestamp_as_utc():
    """Google News 偶尔给出不带时区的时间，不能因此被当成旧闻或未来新闻。"""
    from types import SimpleNamespace
    from datetime import datetime, timezone, timedelta
    from src.processing.us_movers import filter_mover_items

    now = datetime(2026, 12, 8, 1, 40, tzinfo=timezone.utc)
    naive = now.replace(tzinfo=None) - timedelta(hours=2)
    item = SimpleNamespace(metadata={"gn_query": "SanDisk"}, published_at=naive)
    kept, _stats = filter_mover_items([item], {"SanDisk"}, now=now)
    assert len(kept) == 1


def test_map_keys_are_lowercased(tmp_path, monkeypatch):
    """map 里写大写也要能用：2026-12-08 前三处恰好都是小写才没爆。"""
    p = tmp_path / "us_movers_map.json"
    p.write_text("{\"map\": {\"ANT\": [\"AI智能体\"]}}", encoding="utf-8")
    monkeypatch.setattr(um, "MAP_PATH", p)
    assert um._load_map() == {"ant": ["AI智能体"]}


def test_rank_movers_ignores_code_case():
    """池子返回大写代码时，仍要命中已小写化的 map。"""
    rows = _rows(ANT=("Anthropic", -8.19))
    out = um.rank_movers(rows, {"ant": ["AI智能体", "多模态AI"]})
    assert [x["name"] for x in out[0]["themes"]] == ["AI智能体", "多模态AI"]


def test_etf_codes_ignore_case():
    """杠杆 ETF 分流不能因为代码大写就当成个股。"""
    rows = _rows(SOXL=("三倍做多半导体", -7.0), nvda=("英伟达", -9.0))
    out = um.rank_movers(rows, {})
    kinds = {r["code"]: r["kind"] for r in out}
    assert kinds["SOXL"] == "etf"
    assert kinds["nvda"] == "stock"

def test_a_cache_without_names_is_rebuilt(monkeypatch, tmp_path):
    """有 codes 没 names 也算旧格式，否则注入的检索词全是股票代码。

    2026-12-08 那份缓存就是这样：``nasdaq``/``nyse`` 都在、日期也新，
    只有 ``names`` 键缺失，于是 ``load_names()`` 一直是空表，美光被拿
    ``MU`` 去英文源搜。
    """
    import asyncio, json
    from datetime import datetime

    path = tmp_path / "universe.json"
    today = datetime.now(um.CST).strftime("%Y-%m-%d")
    path.write_text(
        json.dumps({"built_at": today, "nasdaq": ["old1"], "nyse": ["old2"]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(um, "UNIVERSE_PATH", path)

    async def _auto(client):
        return ["nd1"], ["ny1"], 1, {"nd1": "Nova Corp"}

    monkeypatch.setattr(um, "_fetch_universe", _auto)
    codes = asyncio.run(um.load_universe(client=None))
    assert "nd1" in codes and "old1" not in codes
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["names"] == {"nd1": "Nova Corp"}


def test_an_empty_names_table_is_not_rebuilt_every_day():
    """判的是「键在不在」：源站真不给 name 时不该每天翻 46 页重建。"""
    from datetime import datetime

    today = datetime.now(um.CST).strftime("%Y-%m-%d")
    doc = {"built_at": today, "nasdaq": ["a"], "nyse": ["b"], "names": {}}
    assert um._universe_fresh(doc) is True


def test_china_leveraged_etfs_are_curated_not_dropped():
    """YINN/YANG 是富时中国50三倍，2026-12-11 进「外盘重要ETF」块。

    名字带 ETF 字样：必须先被 ETF_CODES 认下，否则会被指数 ETF 规则当一篮子踢掉；
    也得进 CURATED，否则根本不会出现在请求的代码表里。
    标的写清是富时中国50（在港上市的 50 只中资股），不简称成 A50。
    """
    for code, name in (
        ("yinn", "三倍做多富时中国ETF"),
        ("yang", "三倍做空富时中国ETF-Direxion"),
    ):
        assert code in um.ETF_CODES
        assert code in um.CURATED
        assert um.ETF_GROUP_OF[code] == "富时中国50三倍"
        assert not um.is_index_etf(code, name)


def test_china_leveraged_etfs_do_not_take_stock_slots():
    """与 SOXL/SOXS 同规矩：单列在个股之后，不占个股名额。"""
    rows = _rows(
        yinn=("三倍做多富时中国ETF", -3.76),
        yang=("三倍做空富时中国ETF-Direxion", +3.87),
        nvda=("英伟达", -5.0),
    )
    out = um.rank_movers(rows, {})
    kinds = {r["code"]: r["kind"] for r in out}
    assert kinds["yinn"] == "etf" and kinds["yang"] == "etf"
    assert kinds["nvda"] == "stock"
    # 位置按声明顺序：做多在前、做空在后
    assert [r["code"] for r in out[1:]] == ["yinn", "yang"]


def test_etf_groups_are_three_rows_with_names():
    """三组各一行：半导体三倍、富时中国50三倍、沪深300（2026-12-11 用户拍定）。"""
    titles = [title for title, _codes in um.ETF_GROUPS]
    assert titles == ["半导体三倍", "富时中国50三倍", "沪深300"]
    assert um.ETF_CODES == {"soxl", "soxs", "yinn", "yang", "chau", "chad"}
    for code, title in (
        ("soxl", "半导体三倍"),
        ("soxs", "半导体三倍"),
        ("yinn", "富时中国50三倍"),
        ("chau", "沪深300"),
        ("chad", "沪深300"),
    ):
        assert um.ETF_GROUP_OF[code] == title
        assert code in um.CURATED


def test_etf_rows_carry_group_and_keep_group_order():
    """输出的组名要能还原三行，跨组不混排，且小动也照印。"""
    rows = _rows(
        chau=("二倍做多沪深300(Direxion)", -0.4),
        soxl=("半导体ETF-Direxion Daily三倍做多", -1.2),
        yang=("三倍做空富时中国ETF-Direxion", +0.9),
    )
    out = um.rank_movers(rows, {})
    assert [(r["code"], r["group"]) for r in out] == [
        ("soxl", "半导体三倍"),
        ("yang", "富时中国50三倍"),
        ("chau", "沪深300"),
    ]
    assert all(r["kind"] == "etf" for r in out)
    # 三只都不到 3%，仍全部在列——免门槛生效
    assert all(abs(r["pct"]) < um.MIN_ABS_PCT for r in out)
