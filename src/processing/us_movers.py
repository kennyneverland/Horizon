"""美股异动：自建池子 + 新浪批量行情 + 一张能改的映射表。

这块原来完全由连板网早盘页决定：它挑哪六只、归到哪个题材，我们就印哪六只。
2026-12-08 它改版丢了映射里的热度，就是一个现成的教训——别人的黑盒，
它一改我们就只能干看着。

现在改成自己算：池子是本文件里的常量，行情走 overnight.py 已经在用的新浪通道，
“谁算异动”和“映射到哪条 A 股线”都写在 data/us_movers_map.json 里，
错了能改、能追溯。

口径：|涨跌幅| ≥ MIN_ABS_PCT 才算异动，按绝对值降序取前 TOP_N 只。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

SINA_URL = "https://hq.sinajs.cn/list="
TIMEOUT_SECONDS = 15.0
HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
}

MAP_PATH = Path(__file__).resolve().parents[2] / "data" / "us_movers_map.json"

# 异动门槛与条数：门槛低了整屏都是不动的票，高了又会漏掉真正带动 A 股的那几只。
MIN_ABS_PCT = 3.0
TOP_N = 8

# 池子：半导体链、算力硬件、大科技、中概、能源医药工业金融。
# 只要新浪有 gb_ 前缀的报价就能取，换代码只改这里。
POOL: Tuple[Tuple[str, str], ...] = (
    ("nvda", "英伟达"), ("amd", "超威半导体"), ("avgo", "博通"), ("intc", "英特尔"),
    ("mu", "美光"), ("sndk", "闪迪"), ("wdc", "西部数据"), ("stx", "希捷"),
    ("tsm", "台积电"), ("asml", "阿斯麦"), ("amat", "应用材料"), ("lrcx", "泛林集团"),
    ("klac", "科磊"), ("qcom", "高通"), ("txn", "德州仪器"), ("arm", "ARM"),
    ("mrvl", "迈威尔科技"), ("nxpi", "恩智浦"), ("adi", "亚德诺"), ("on", "安森美"),
    ("crdo", "Credo"), ("alab", "Astera"), ("anet", "Arista"), ("fn", "Fabrinet"),
    ("cohr", "相干"), ("vrt", "维谛"), ("smci", "超微电脑"), ("dell", "戴尔"),
    ("soxl", "半导体ETF三倍做多"), ("soxs", "半导体ETF三倍做空"),
    ("msft", "微软"), ("aapl", "苹果"), ("goog", "谷歌"), ("amzn", "亚马逊"),
    ("meta", "Meta"), ("tsla", "特斯拉"), ("nflx", "奈飞"), ("orcl", "甲骨文"),
    ("crm", "赛富时"), ("adbe", "Adobe"), ("now", "ServiceNow"), ("snow", "Snowflake"),
    ("crwd", "CrowdStrike"), ("pltr", "Palantir"), ("coin", "Coinbase"),
    ("mstr", "MicroStrategy"), ("hood", "罗宾汉"),
    ("baba", "阿里巴巴"), ("pdd", "拼多多"), ("jd", "京东"), ("ntes", "网易"),
    ("bidu", "百度"), ("tcom", "携程"), ("nio", "蔚来"), ("xpev", "小鹏汽车"),
    ("li", "理想汽车"),
    ("oklo", "Oklo"), ("smr", "NuScale"), ("lcid", "Lucid"), ("rivn", "Rivian"),
    ("lly", "礼来"), ("unh", "联合健康"), ("jnj", "强生"), ("mrk", "默沙东"),
    ("pfe", "辉瑞"), ("abbv", "艾伯维"),
    ("xom", "埃克森美孚"), ("cvx", "雪佛龙"), ("cat", "卡特彼勒"), ("ba", "波音"),
    ("ge", "GE航空航天"),
    ("jpm", "摩根大通"), ("gs", "高盛"), ("ms", "摩根士丹利"), ("bac", "美国银行"),
    ("wmt", "沃尔玛"), ("cost", "开市客"), ("ko", "可口可乐"), ("pep", "百事可乐"),
    ("mcd", "麦当劳"), ("uber", "优步"), ("abnb", "爱彼迎"),
)


def _parse(text: str) -> Dict[str, Dict[str, Any]]:
    """``var hq_str_gb_nvda="英伟达,130.87,-5.72,2026-12-08 13:01:00,..."``"""
    rows: Dict[str, Dict[str, Any]] = {}
    for line in text.split(";"):
        line = line.strip()
        if '="' not in line:
            continue
        code = line.split("=")[0].replace("var hq_str_gb_", "").strip()
        fields = line.split('="')[1].rstrip('"').split(",")
        if len(fields) < 4 or not fields[1].strip():
            continue
        try:
            pct = float(fields[2])
        except ValueError:
            continue
        rows[code] = {"name": fields[0].strip(), "pct": pct, "stamp": fields[3].strip()}
    return rows


def _load_map() -> Dict[str, List[str]]:
    """美股代码 → A 股题材名。读不到就返回空表，不编映射。"""
    try:
        doc = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        raw = doc.get("map") or {}
        return {str(k): [str(x) for x in (v or [])] for k, v in raw.items()}
    except FileNotFoundError:
        logger.warning("US movers map missing at %s; printing movers without themes", MAP_PATH)
        return {}
    except Exception as exc:  # noqa: BLE001 - 映射表坏了不能拖停出报
        logger.warning("US movers map unreadable (%s): %s", MAP_PATH, exc)
        return {}


def rank_movers(rows: Dict[str, Dict[str, Any]], mapping: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """按 |涨跌幅| 取前 TOP_N，接上映射。纯函数，方便单测。"""
    picked = [
        (code, row)
        for code, row in rows.items()
        if abs(float(row.get("pct") or 0.0)) >= MIN_ABS_PCT
    ]
    picked.sort(key=lambda item: abs(float(item[1]["pct"])), reverse=True)
    out: List[Dict[str, Any]] = []
    for code, row in picked[:TOP_N]:
        out.append(
            {
                "us": str(row.get("name") or code),
                "pct": float(row["pct"]),
                "themes": [{"name": name, "rank": 0} for name in mapping.get(code, [])],
            }
        )
    return out


async def fetch_us_movers() -> Optional[List[Dict[str, Any]]]:
    """一次 GET 拿全池子；失败返回 None，让调用方回退到旧来源。"""
    codes = ",".join("gb_" + code for code, _ in POOL)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
            response = await client.get(SINA_URL + codes, headers=HEADERS)
            response.raise_for_status()
            rows = _parse(response.content.decode("gbk", "replace"))
    except Exception as exc:  # noqa: BLE001 - 这块是背景，不能拖停出报
        logger.warning("US movers unavailable: %s", exc)
        return None
    if not rows:
        logger.warning("US movers parsed empty")
        return None

    movers = rank_movers(rows, _load_map())
    logger.warning(
        "US movers: %d quoted, %d past the %.1f%% gate",
        len(rows),
        len(movers),
        MIN_ABS_PCT,
    )
    return movers or None
