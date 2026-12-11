"""早报的外部因子：只负责取数与单位，不做判断、不做映射。

为什么单独一个模块：B/C 期要的是「昨夜哪个外部因子动了 → 对应 A 股哪条题材 →
题材里谁在被做」。第一段是事实，必须由代码钉死来源与时间；第二段是判断，交给模型。
把两者混在一个函数里，改一次阈值就会动到取数。

取数口径（2026-12-11 实测，新浪 hq）：

- ``DINIW``       美元指数，现价 + 昨收
- ``fx_susdcnh``  离岸人民币，现价 + 涨跌额
- ``hf_GC``       纽约黄金，最新 + 昨结算
- ``hf_CAD``      伦铜，最新 + 昨结算
- ``hf_CL``       纽约原油，最新 + 昨结算
- ``gb_sox``      费城半导体指数，直接带涨跌幅

美债 10Y 目前没有可用通道（``gb_$tnx`` 与 ``gb_dxy`` 都返回空），所以这里不取；
调用方在缺项时写「未取到 10Y」，不推断、不拿 DXY 顶替。
"""

from __future__ import annotations

import re
import sys
import urllib.request
from typing import Any, Dict, List, Optional

UA = "Mozilla/5.0 (compatible; HorizonDigest/1.0; +https://github.com/kennyneverland/Horizon)"
_SINA_HQ = "https://hq.sinajs.cn/list="

# key -> (显示名, 新浪代码, 单位说明)
_FACTORS = (
    ("sox", "费城半导体", "gb_sox", "点"),
    ("gold", "纽约黄金", "hf_GC", "美元/盎司"),
    ("copper", "伦铜", "hf_CAD", "美元/吨"),
    ("oil", "纽约原油", "hf_CL", "美元/桶"),
    ("dxy", "美元指数", "DINIW", ""),
    ("usdcnh", "离岸人民币", "fx_susdcnh", ""),
)

# 早报读者要知道「缺了哪一项」，不是「这组有几条」。按叙事固定顺序写死。
ORDER = ("sox", "gold", "copper", "oil", "dxy", "usdcnh")


def _get(codes: List[str], timeout: float = 12.0) -> Dict[str, str]:
    req = urllib.request.Request(
        _SINA_HQ + ",".join(codes),
        headers={"Referer": "https://finance.sina.com.cn", "User-Agent": UA},
    )
    raw = urllib.request.urlopen(req, timeout=timeout).read().decode("gbk", "replace")
    return dict(re.findall(r'var hq_str_([\w$]+)="([^"]*)";', raw))


def _num(text: Any) -> Optional[float]:
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value


def _pct(last: Optional[float], prev: Optional[float]) -> Optional[float]:
    if last is None or prev is None or prev <= 0:
        return None
    return round((last / prev - 1) * 100, 2)


def _futures(fields: List[str]) -> Dict[str, Any]:
    """``hf_*`` 期货格式：0 最新、6 时间、7 昨结算、12 日期。"""
    last = _num(fields[0]) if len(fields) > 0 else None
    prev = _num(fields[7]) if len(fields) > 7 else None
    return {
        "value": last,
        "pct": _pct(last, prev),
        "time": (fields[6] if len(fields) > 6 else ""),
        "date": (fields[12] if len(fields) > 12 else ""),
    }


def _diniw(fields: List[str]) -> Dict[str, Any]:
    """``DINIW``：1 最新、3 昨收、10 日期，0 是报价时刻。"""
    last = _num(fields[1]) if len(fields) > 1 else None
    prev = _num(fields[3]) if len(fields) > 3 else None
    return {
        "value": last,
        "pct": _pct(last, prev),
        "time": (fields[0] if fields else ""),
        "date": (fields[10] if len(fields) > 10 else ""),
    }


def _cnh(fields: List[str]) -> Dict[str, Any]:
    """``fx_susdcnh``：1 现价、11 涨跌额（绝对值，不是百分比）、0 时刻、9 名称。"""
    last = _num(fields[1]) if len(fields) > 1 else None
    change = _num(fields[11]) if len(fields) > 11 else None
    pct = None
    if last is not None and change is not None and last - change > 0:
        pct = round(change / (last - change) * 100, 2)
    return {
        "value": last,
        "pct": pct,
        "time": (fields[0] if fields else ""),
        "date": (fields[12] if len(fields) > 12 and re.match(r"\d{4}-\d{2}-\d{2}", fields[12] or "") else ""),
    }


def _sox(fields: List[str]) -> Dict[str, Any]:
    """``gb_sox``：1 最新、2 涨跌幅（直接给，百分数）、3 完整时间戳。"""
    last = _num(fields[1]) if len(fields) > 1 else None
    pct = _num(fields[2]) if len(fields) > 2 else None
    stamp = (fields[3] if len(fields) > 3 else "").strip()
    return {
        "value": last,
        "pct": pct,
        "time": stamp[11:16] if len(stamp) >= 16 else "",
        "date": stamp[:10] if len(stamp) >= 10 else "",
    }


_PARSERS = {
    "sox": _sox,
    "gold": _futures,
    "copper": _futures,
    "oil": _futures,
    "dxy": _diniw,
    "usdcnh": _cnh,
}


def fetch_macro(timeout: float = 12.0) -> Dict[str, Any]:
    """取六个外部因子。

    返回 ``{"as_of", "items", "missing"}``：``items`` 按 ``ORDER`` 排列，只含取到
    涨跌幅的项；``missing`` 是没取到的 key，调用方据此写「未取到 X」，不许用别的
    因子顶替，也不许把缺失当成 0。
    """
    codes = [code for _key, _name, code, _unit in _FACTORS]
    try:
        rows = _get(codes, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 取不到就整组空，不挡早报
        print(f"macro: fetch failed ({exc})", file=sys.stderr)
        return {"as_of": "", "items": [], "missing": list(ORDER)}

    items: List[Dict[str, Any]] = []
    missing: List[str] = []
    by_key: Dict[str, Dict[str, Any]] = {}
    for key, name, code, unit in _FACTORS:
        raw = rows.get(code) or ""
        if not raw:
            missing.append(key)
            continue
        fields = raw.split(",")
        try:
            parsed = _PARSERS[key](fields)
        except Exception as exc:  # noqa: BLE001 - 单条坏不拖垮整组
            print(f"macro: {key} parse failed ({exc})", file=sys.stderr)
            missing.append(key)
            continue
        if parsed.get("pct") is None:
            missing.append(key)
            continue
        by_key[key] = {
            "key": key,
            "name": name,
            "value": parsed.get("value"),
            "pct": parsed["pct"],
            "unit": unit,
            "time": parsed.get("time") or "",
            "date": parsed.get("date") or "",
        }

    for key in ORDER:
        if key in by_key:
            items.append(by_key[key])

    stamps = [x["date"] for x in items if x.get("date")]
    as_of = max(stamps) if stamps else ""
    names = {key: name for key, name, _code, _unit in _FACTORS}
    if missing:
        print(f"macro: missing {', '.join(missing)}", file=sys.stderr)
    return {
        "as_of": as_of,
        "items": items,
        "missing": missing,
        # 渲染端要写「未取到 X」，X 得是中文名；缺失项不在 items 里，只能这里给。
        "missing_names": [names[k] for k in missing if k in names],
    }


if __name__ == "__main__":  # 手动核一次：python -m src.processing.macro
    import json

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(fetch_macro(), ensure_ascii=False, indent=1))
