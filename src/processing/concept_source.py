"""\u4e2a\u80a1 -> \u9898\u6750\u540d\uff0c\u4e3b\u6e90\u4e1c\u8d22 F10 \u6838\u5fc3\u9898\u6750\uff0c\u540c\u82b1\u987a\u4f5c\u8865\u6f0f\u3002

2026-12-06 \u5b9e\u6d4b\uff08\u540c\u4e00\u6279\u6da8\u505c\u7968\uff0c6 \u53ea\uff09\uff1a
  \u4e1c\u8d22 0.64s/\u53ea\uff0c\u540c\u82b1\u987a 2.31s/\u53ea\uff0c\u4e1c\u8d22\u5feb 3.6 \u500d\uff1b
  \u4e24\u8fb9\u9898\u6750\u6570\u76f8\u5f53\uff08\u5404 20-40 \u4e2a\uff09\uff0c\u4f46\u547d\u540d\u4f53\u7cfb\u5dee\u5f02\u5927\uff0c\u4ea4\u96c6\u4f4e\u81f3 2/9\uff0c
  \u6240\u4ee5\u4e0d\u80fd\u5355\u4e00\u6e90\uff1a\u4e1c\u8d22\u4e3b\u7528\uff08\u5feb\uff09\uff0c\u540c\u82b1\u987a\u8865\u4e1c\u8d22\u6ca1\u7ed9\u5230\u7684\u3002

\u4e1c\u8d22\u7684 ssbk \u91cc\u6df7\u4e86\u5927\u91cf\u975e\u9898\u6750\u6807\u7b7e\uff1a\u4f30\u503c\uff08\u9ad8\u5e02\u76c8\u7387\uff09\u3001\u8d44\u91d1\uff08\u79c1\u52df\u91cd\u4ed3\uff09\u3001
\u5f62\u6001\uff08\u767e\u65e5\u65b0\u9ad8\u3001\u6700\u8fd1\u591a\u677f\uff09\u3001\u4ea4\u6613\u72b6\u6001\uff08\u6628\u65e5\u6da8\u505c\u3001\u6caa\u80a1\u901a\uff09\u3001\u4e8b\u4ef6\uff08IPO\u53d7\u76ca\u3001\u56de\u8d2d\u8ba1\u5212\uff09\u3002
\u8fd9\u4e9b\u5fc5\u987b\u8fc7\u6ee4\uff1a\u300c\u6628\u65e5\u6da8\u505c\u300d\u8fd9\u7c7b\u662f\u6309\u5929\u6eda\u52a8\u7684\uff0c\u548c\u300c\u6da8\u505c\u5bb6\u6570\u300d\u5929\u7136\u76f8\u5173\uff0c
\u4e0d\u8fc7\u6ee4\u4f1a\u76f4\u63a5\u9020\u51fa\u5047\u4fe1\u53f7\u3002\u4f46\u884c\u4e1a\u5206\u7c7b\uff08\u8ba1\u7b97\u673a\u3001\u5316\u5b66\u5236\u54c1\uff09\u4fdd\u7559\uff1a
\u5b83\u4eec\u5c31\u662f L1 \u6cdb\u6982\u5ff5\uff0c\u6e10\u8fdb\u5b9a\u4f4d\u7684\u7b2c\u4e00\u5c42\u3002
"""

from __future__ import annotations

import gzip
import json
import urllib.request
from typing import List, Optional

EM_URL = (
    "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax?code={code}"
)
UA = "Mozilla/5.0"

# \u975e\u9898\u6750\u6807\u7b7e\uff1a\u4f30\u503c\u3001\u8d44\u91d1\u3001\u5f62\u6001\u3001\u4ea4\u6613\u72b6\u6001\u3001\u4e8b\u4ef6\u3001\u6cdb\u6807\u7b7e\u3002
NOISE_SUBSTR = (
    # 板块/地域
    "板块",
    # 估值与资金
    "市盈率", "市净率", "破净", "重仓", "沪股通", "深股通", "融资融券", "转融券",
    # 交易状态与形态（按天滚动，和涨停家数天然相关）
    "昨日", "今日", "首板", "连板", "多板", "涨停", "跌停", "振幅", "新高", "新低",
    "热股", "龙头", "妖股", "反转", "强势", "弱势",
    # 市值/盘子与业绩标签
    "小盘", "中盘", "大盘", "微盘", "超大盘", "连续亏损", "扭亏", "亏损股", "预亏",
    "次新", "新股", "摘帽", "ST股", "基金减仓", "基金增持", "预增", "预减", "业绩预",
    # 业绩披露类标签：2026-12-06 在 828 个题材名里发现，
    # 「2026中报预增」「2026一季报扭亏」这类不是题材，是业绩状态。
    "扭亏", "首亏", "一季报", "中报", "三季报", "年报", "业绩",
    # 事件与泛标签
    "回购", "增持", "解禁", "IPO", "美元", "汇率", "题材股",
    "预案", "增发", "定增", "配股",
    "专精特新", "MSCI", "标准普尔", "富时",
    # 行业二级/三级是分类编号，不是题材
    "Ⅰ", "Ⅱ", "Ⅲ",
)


def is_noise(name: str) -> bool:
    text = (name or "").strip()
    if not text:
        return True
    return any(s in text for s in NOISE_SUBSTR)


def _secid(code: str) -> str:
    return ("SH" if code[:1] == "6" else "SZ") + code


def fetch_eastmoney_raw(code: str, timeout: int = 15) -> List[str]:
    """\u4e1c\u8d22 F10 \u6838\u5fc3\u9898\u6750\u7684\u6240\u5c5e\u677f\u5757\uff0c\u5df2\u8fc7\u6ee4\u975e\u9898\u6750\u6807\u7b7e\u3002"""
    req = urllib.request.Request(
        EM_URL.format(code=_secid(code)),
        headers={"User-Agent": UA, "Accept-Encoding": "gzip"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        # 2026-12-06 \u5b9e\u6d4b\uff1a\u90e8\u5206\u54cd\u5e94\u5e26 gzip\uff0c\u4e0d\u89e3\u538b\u4f1a\u62a5
        # "'utf-8' codec can't decode byte 0x8b"\uff0c\u90a3\u662f gzip \u5934\u7684\u7b2c\u4e8c\u4e2a\u5b57\u8282\u3002
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
    doc = json.loads(raw.decode("utf-8"))
    out: List[str] = []
    for row in doc.get("ssbk") or []:
        name = str(row.get("BOARD_NAME") or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def filter_themes(names: List[str]) -> List[str]:
    """去掉非题材标签，保序去重。"""
    out: List[str] = []
    for n in names or []:
        if not is_noise(n) and n not in out:
            out.append(n)
    return out


def fetch_eastmoney(code: str, timeout: int = 15) -> List[str]:
    """已过滤的题材名，直接可用。"""
    return filter_themes(fetch_eastmoney_raw(code, timeout=timeout))


def fetch_with_fallback(code: str, ths_fetch=None) -> List[str]:
    """\u4e1c\u8d22\u4e3a\u4e3b\uff1b\u4e1c\u8d22\u62ff\u4e0d\u5230\u65f6\u624d\u7528\u540c\u82b1\u987a\u8865\u3002

    \u4e24\u8fb9\u547d\u540d\u4f53\u7cfb\u5dee\u5f02\u5927\uff08\u4ea4\u96c6\u4f4e\u81f3 2/9\uff09\uff0c\u540c\u65f6\u62d3\u4e24\u4e2a\u6e90\u6162\u4e14\u6ca1\u5fc5\u8981\uff1b\n    \u4e3b\u6e90\u6b63\u5e38\u65f6\u5c31\u4e0d\u518d\u6253\u540c\u82b1\u987a\u3002
    """
    try:
        names = fetch_eastmoney(code)
    except Exception:
        names = []
    if names:
        return names
    if ths_fetch is not None:
        try:
            _name, concepts = ths_fetch(code)
            return [str(c[0]).strip() for c in concepts if c and c[0]]
        except Exception:
            return []
    return []


_THS_AUTHED = False


def _ths_authed(thsdk) -> None:
    global _THS_AUTHED
    if not _THS_AUTHED:
        thsdk.auth()
        _THS_AUTHED = True


def fetch_ths_concepts(code: str) -> List[str]:
    """同花顺板块成分口径的概念名（kind=3 且带 URFI885/886 索引）。

    2026-12-12 影子对照（59 只涨停票）：同花顺 816 个标签命中成员块 57.0%，
    东财 777 个命中 39.5%。thsdk 未进生产依赖，import 失败即返回空，
    由 fetch_primary 回落东财，保证 CI 行为不变。
    """
    try:
        import thsdk  # noqa: PLC0415
    except Exception:
        return []
    head = "USHA" if code[:1] == "6" else ("USTM" if code[:2] in ("43", "83", "87", "88") else "USZA")
    try:
        _ths_authed(thsdk)
        rows = thsdk.block_memberships(head + code)
    except Exception:
        return []
    out: List[str] = []
    for m in rows or []:
        if getattr(m, "kind", "") != "3":
            continue
        idx = getattr(m, "index", None)
        ths_code = getattr(idx, "ths_code", "") if idx else ""
        if not ths_code.startswith(("URFI885", "URFI886")):
            continue
        name = str(getattr(getattr(m, "block", None), "name", "") or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def fetch_primary(code: str) -> List[str]:
    """同花顺为主、东财兜底。同花顺拿不到（无 thsdk／接口失败／空结果）时回落东财。"""
    names = fetch_ths_concepts(code)
    if names:
        return names
    return fetch_eastmoney_raw(code)
