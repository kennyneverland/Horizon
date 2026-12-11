"""外围情景 S1 / S2：只取数、只给对照，不做当天判断。

为什么与 ``macro.py`` 分开：macro 是「因子 → 涨跌」的通用取数，进的是外部因子
那一行；这里是设计文档里的两条情景链，各自固定几只票、固定一条映射，进的是
单独一句。混在一起会让因子行变成一条读不完的长句。

S1 美股 AI 资本开支链 → 算力 / 光模块 / 服务器

- 因子：英伟达、博通、台积电。三只都是权重，任何一只大跌都够解释隔夜情绪，
  但它们不在 ``us_movers.CURATED`` 的题材映射池里（那 50 只是中小票），所以
  单独取一次。
- 降级：财报季的 capex 指引要读财报原文，早报不抓财报，所以非财报季只写股价，
  不写「资本开支超预期」这类没有证据的话。

S2 日韩台半导体链 → 存储 / 面板 / 材料

- 因子：复用早报已有的亚太开盘（``asia_open`` 的韩国KOSPI、台湾加权），不另取。
- 因子：韩国KOSPI 与台湾加权复用 ``asia_open``；三星与海力士走雅虎日线
  （``005930.KS`` / ``000660.KS``，2026-12-11 本机实测可用）。新浪没有韩股代码
  （``gb_005930`` / ``gb_000660`` 返回空），不要在那里找。
- 口径：两只取日线最后两根收盘价算涨跌，与 10Y 的算法一致。早报 09:02 起跑时
  首尔是 10:02，最后一根还是进行中的日线，所以文案标「首尔盘中」，不与亚太那一行的
  开盘价混为一谈。

S3 地缘与运价：SCFI 2026-12-11 弃用（周频、当期 12-04，对日内盘面没有解释力，
用户裁定不接晚报），BDI 仍无结构化源。S3 实际只剩油价（``hf_CL``，在 macro 的
外部因子里），地缘事件 12-11 起由 ``event_flash`` 出提示（只报事实、不带映射），
也都不在本模块。
"""

from __future__ import annotations

import json
import sys
import urllib.request
from typing import Any, Dict, List

from .macro import UA_BROWSER, _get, _sox

# key -> (显示名, 新浪代码)。顺序即叙事顺序：设计、代工、定制芯片。
AI_CHAIN = (
    ("nvda", "英伟达", "gb_nvda"),
    ("avgo", "博通", "gb_avgo"),
    ("tsm", "台积电", "gb_tsm"),
)


KR_SEMIS = (
    ("samsung", "三星电子", "005930.KS"),
    ("hynix", "SK海力士", "000660.KS"),
)


def _yahoo_last_two(symbol: str, timeout: float = 10.0):
    """日线最后两根 → (涨跌%, 最新价)。取不到返回 ``None``。

    不用 ``meta.chartPreviousClose``：那个是 range 起点之前的前收（5d 就是五天前），
    拿它算出来的是周涨跌，不是日涨跌。
    """
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{symbol}?range=5d&interval=1d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": UA_BROWSER})
    payload = json.loads(
        urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
    )
    result = payload["chart"]["result"][0]
    closes = [c for c in (result["indicators"]["quote"][0].get("close") or []) if c is not None]
    if len(closes) < 2:
        return None
    last, prev = float(closes[-1]), float(closes[-2])
    if prev <= 0:
        return None
    return round((last / prev - 1) * 100, 2), last


def fetch_kr_semis(timeout: float = 10.0) -> Dict[str, Any]:
    """S2 的三星与海力士。取不到的进 ``missing_names``，调用方写「未取到 X」。"""
    items: List[Dict[str, Any]] = []
    missing_names: List[str] = []
    for key, name, symbol in KR_SEMIS:
        try:
            got = _yahoo_last_two(symbol, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 单只坏不拖垮整句
            print(f"scenarios: {key} fetch failed ({exc})", file=sys.stderr)
            missing_names.append(name)
            continue
        if not got:
            missing_names.append(name)
            continue
        items.append({"key": key, "name": name, "pct": got[0], "value": got[1]})
    return {"items": items, "missing_names": missing_names}


def fetch_ai_chain(timeout: float = 12.0) -> Dict[str, Any]:
    """S1 的三只票。取不到的进 ``missing_names``，调用方写「未取到 X」。"""
    codes = [code for _key, _name, code in AI_CHAIN]
    try:
        rows = _get(codes, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 取不到就不印这一句，不挡早报
        print(f"scenarios: ai chain fetch failed ({exc})", file=sys.stderr)
        return {
            "as_of": "",
            "items": [],
            "missing": [key for key, _name, _code in AI_CHAIN],
            "missing_names": [name for _key, name, _code in AI_CHAIN],
        }

    items: List[Dict[str, Any]] = []
    missing_names: List[str] = []
    for key, name, code in AI_CHAIN:
        raw = rows.get(code) or ""
        if not raw:
            missing_names.append(name)
            continue
        try:
            parsed = _sox(raw.split(","))
        except Exception as exc:  # noqa: BLE001 - 单只坏不拖垮整句
            print(f"scenarios: {key} parse failed ({exc})", file=sys.stderr)
            missing_names.append(name)
            continue
        if parsed.get("pct") is None:
            missing_names.append(name)
            continue
        items.append(
            {
                "key": key,
                "name": name,
                "value": parsed.get("value"),
                "pct": parsed["pct"],
                "date": parsed.get("date") or "",
            }
        )

    stamps = [x["date"] for x in items if x.get("date")]
    return {
        "as_of": max(stamps) if stamps else "",
        "items": items,
        "missing_names": missing_names,
    }


if __name__ == "__main__":  # 手动核一次：python -m src.processing.scenarios
    import json

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(fetch_ai_chain(), ensure_ascii=False, indent=1))
    print(json.dumps(fetch_kr_semis(), ensure_ascii=False, indent=1))
