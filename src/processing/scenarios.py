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
- 降级：三星（005930.KS）与海力士（000660.KS）在新浪没有代码，2026-12-11 实测
  ``gb_005930`` / ``gb_000660`` 都返回空，所以只写指数，不写这两家公司。

S3 地缘与运价（SCFI/BDI）没有可用源，不在本模块——见 ``docs/TODO_2026-12-11.md``。
"""

from __future__ import annotations

import sys
from typing import Any, Dict, List

from .macro import _get, _sox

# key -> (显示名, 新浪代码)。顺序即叙事顺序：设计、代工、定制芯片。
AI_CHAIN = (
    ("nvda", "英伟达", "gb_nvda"),
    ("avgo", "博通", "gb_avgo"),
    ("tsm", "台积电", "gb_tsm"),
)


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
