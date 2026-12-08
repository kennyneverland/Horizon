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
