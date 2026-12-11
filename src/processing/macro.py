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

美债 10Y 走独立通道（2026-12-11 实测）：

- 主源 CNBC 报价接口 ``US10Y``：一次给现值、前收、涨跌、报价时刻；
- 备源雅虎 ``^TNX`` 日线：取最后两根收盘价相减；
- 新浪 ``gb_$tnx`` 与 ``gb_dxy`` 都返回空，不再尝试。

收益率不按百分比讲：4.929% → 4.891% 写成 -3.8bp，写成「跌 0.77%」读者读不出量级。
所以 10Y 的 item 多带一个 ``bp`` 字段，渲染层优先用它；``pct`` 仍保留，供统一的
缺失判断使用。日期的两套体系（新浪给北京日期、CNBC 给美东日期）指向同一晚，
``as_of`` 只从非 10Y 项取，避免行尾日期与 10Y 的美东日期打架。
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from typing import Any, Dict, List, Optional

UA = "Mozilla/5.0 (compatible; HorizonDigest/1.0; +https://github.com/kennyneverland/Horizon)"
# CNBC 与雅虎都按浏览器特征拦请求，用通用 UA 拿不到 JSON。
UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_SINA_HQ = "https://hq.sinajs.cn/list="
_CNBC_US10Y = (
    "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
    "?symbols=US10Y&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1"
    "&output=json&events=1"
)
_YAHOO_TNX = "https://query1.finance.yahoo.com/v8/finance/chart/%5ETNX?range=5d&interval=1d"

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
# 美债排在费半之后：利率是估值锚，比大宗更靠前，但它走独立通道，不在 _FACTORS 里。
ORDER = ("sox", "us10y", "gold", "copper", "oil", "dxy", "usdcnh")

US10Y_NAME = "美债10年"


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


def _pct(text: Any) -> Optional[float]:
    """``"4.891%"`` → 4.891；``"-0.7709%"`` → -0.7709。"""
    if text is None:
        return None
    cleaned = str(text).strip().replace("%", "").replace(",", "")
    return _num(cleaned)


def _pct_change(last: Optional[float], prev: Optional[float]) -> Optional[float]:
    if last is None or prev is None or prev <= 0:
        return None
    return round((last / prev - 1) * 100, 2)


def _bp(last: Optional[float], prev: Optional[float]) -> Optional[float]:
    """收益率变动换算成基点：4.929% → 4.891% 是 -3.8bp。"""
    if last is None or prev is None:
        return None
    return round((last - prev) * 100, 1)


def _futures(fields: List[str]) -> Dict[str, Any]:
    """``hf_*`` 期货格式：0 最新、6 时间、7 昨结算、12 日期。"""
    last = _num(fields[0]) if len(fields) > 0 else None
    prev = _num(fields[7]) if len(fields) > 7 else None
    return {
        "value": last,
        "pct": _pct_change(last, prev),
        "time": (fields[6] if len(fields) > 6 else ""),
        "date": (fields[12] if len(fields) > 12 else ""),
    }


def _diniw(fields: List[str]) -> Dict[str, Any]:
    """``DINIW``：1 最新、3 昨收、10 日期，0 是报价时刻。"""
    last = _num(fields[1]) if len(fields) > 1 else None
    prev = _num(fields[3]) if len(fields) > 3 else None
    return {
        "value": last,
        "pct": _pct_change(last, prev),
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


def _us10y_cnbc(timeout: float = 10.0) -> Optional[Dict[str, Any]]:
    req = urllib.request.Request(_CNBC_US10Y, headers={"User-Agent": UA_BROWSER})
    raw = urllib.request.urlopen(req, timeout=timeout).read()
    payload = json.loads(raw.decode("utf-8", "replace"))
    row = payload["FormattedQuoteResult"]["FormattedQuote"][0]
    last = _pct(row.get("last"))
    prev = _pct(row.get("previous_day_closing"))
    stamp = str(row.get("last_time") or "")
    return {
        "value": last,
        "pct": _pct(row.get("change_pct")) if row.get("change_pct") else _pct_change(last, prev),
        "bp": _bp(last, prev),
        "time": stamp[11:16] if len(stamp) >= 16 else "",
        "date": stamp[:10] if len(stamp) >= 10 else "",
        "source": "cnbc",
    }


def _us10y_yahoo(timeout: float = 10.0) -> Optional[Dict[str, Any]]:
    req = urllib.request.Request(_YAHOO_TNX, headers={"User-Agent": UA_BROWSER})
    raw = urllib.request.urlopen(req, timeout=timeout).read()
    payload = json.loads(raw.decode("utf-8", "replace"))
    result = payload["chart"]["result"][0]
    closes = [c for c in (result["indicators"]["quote"][0].get("close") or []) if c is not None]
    stamps = result.get("timestamp") or []
    if len(closes) < 2:
        return None
    last, prev = float(closes[-1]), float(closes[-2])
    # 雅虎的 timestamp 是秒级 UTC，取最后两根的日期只为标「哪一天的收盘」。
    import datetime as _dt

    day = ""
    if len(stamps) >= 1:
        day = _dt.datetime.utcfromtimestamp(int(stamps[-1])).strftime("%Y-%m-%d")
    return {
        "value": round(last, 3),
        "pct": _pct_change(last, prev),
        "bp": _bp(last, prev),
        "time": "",
        "date": day,
        "source": "yahoo",
    }


def _fetch_us10y(timeout: float = 10.0) -> Optional[Dict[str, Any]]:
    """美债 10Y：CNBC 主源，雅虎备源。两个都拿不到就是 ``None``，不推断。

    主备并存不是冗余：CNBC 给的是含盘后的最新报价，早报 09:02 起跑时美债现货
    已收盘，读者要看的是「昨夜定在哪」；雅虎日线给的是明确的交易日收盘，主源
    抽风时用它兜底，口径写进 ``source``，回看时能分清是哪个源。
    """
    for name, fetch in (("cnbc", _us10y_cnbc), ("yahoo", _us10y_yahoo)):
        try:
            parsed = fetch(timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 换下一个源
            print(f"macro: us10y {name} failed ({exc})", file=sys.stderr)
            continue
        if parsed and parsed.get("bp") is not None and parsed.get("value") is not None:
            parsed["key"] = "us10y"
            parsed["name"] = US10Y_NAME
            parsed["unit"] = "%"
            return parsed
        print(f"macro: us10y {name} returned no usable row", file=sys.stderr)
    return None


def fetch_macro(timeout: float = 12.0) -> Dict[str, Any]:
    """取七个外部因子（六个新浪 + 一个美债 10Y）。

    返回 ``{"as_of", "items", "missing"}``：``items`` 按 ``ORDER`` 排列，只含取到
    涨跌幅的项；``missing`` 是没取到的 key，调用方据此写「未取到 X」，不许用别的
    因子顶替，也不许把缺失当成 0。
    """
    codes = [code for _key, _name, code, _unit in _FACTORS]
    items: List[Dict[str, Any]] = []
    missing: List[str] = []
    by_key: Dict[str, Dict[str, Any]] = {}

    try:
        rows = _get(codes, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 取不到就整组空，不挡早报
        print(f"macro: fetch failed ({exc})", file=sys.stderr)
        rows = {}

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

    # 10Y 走独立通道：新浪那条链路不通，但它的日期体系（美东）与上面六项（北京）
    # 不是一回事，所以它单独取、单独进 missing。
    ten_year = _fetch_us10y(timeout=min(timeout, 10.0))
    if ten_year:
        by_key["us10y"] = ten_year
    else:
        missing.append("us10y")

    for key in ORDER:
        if key in by_key:
            items.append(by_key[key])
    # missing 也按 ORDER 排：调用方直接拼「未取到 a、b、c」，顺序不能随
    # 取数路径（新浪整组失败 / 单条坏 / 10Y 独立通道）而变。
    missing = [key for key in ORDER if key in missing]

    # as_of 只从新浪那六项取：它们的日期是北京日期，与「今早」同一天；
    # 10Y 的美东日期早一天，混进来会让行尾日期与它的美东口径打架。
    stamps = [x["date"] for x in items if x.get("date") and x.get("key") != "us10y"]
    as_of = max(stamps) if stamps else ""
    names = {key: name for key, name, _code, _unit in _FACTORS}
    names["us10y"] = US10Y_NAME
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
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(fetch_macro(), ensure_ascii=False, indent=1))
