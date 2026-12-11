"""F5：联邦基金利率路径的市场定价。

为什么不用 CME FedWatch：2026-12-11 实测，CME 的五个接口端点与页面本身都返回
403，带完整浏览器头也一样；在用户本机复测同样 403，云端则是网络层直接超时。
那是 Akamai 拦非浏览器请求，不是网络问题，换 IP 也解决不了。

替代源用 investing 的 Fed Rate Monitor（``/central-banks/fed-rate-monitor``）。
2026-12-11 本机实测：urllib 直连 200，页面 325,409 字节；Playwright 渲染 200，
602,142 字节——多出来的是脚本注入的图表节点，概率表两种方式都在静态 HTML 里。

云端复测（同一时间）：urllib 403（3 字节空体），Playwright 直接 ``Page.goto``
超时，网络层不通。所以取数分两级：urllib 先试，失败再起一次无头浏览器。

**页面里有 8 张会议卡片**（Jan 27 2027、Mar 17 2027 …），每张卡自带一份
``fedRateTbl`` 与一行 ``Updated``。2026-12-11 的初版按整页正则扫，把 8 张卡的
区间行混在一起，``4.00 - 4.25`` 重复出现 8 次。必须**先按卡片切段，只取第一张**
（最近一次会议）再解析。

口径（写死，渲染层不得改写）：

- 这是**市场定价**，不是我们的预测。读者文案必须出现「市场定价」四个字。
- 区间概率以 investing 页面的表格为准，不自己用期货价格反推。
- ``—`` 表示该区间当日无定价，按缺失处理，不补 0、不进 ``items``。

取不到就返回 ``None``，调用方按设计文档降级：只写 10Y 与 DXY，不写利率路径。
"""

from __future__ import annotations

import re
import sys
import urllib.request
from typing import Any, Dict, List, Optional

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
URL = "https://www.investing.com/central-banks/fed-rate-monitor"

# 一张会议卡片的外层。卡片之间是平级的 ``div.cardWrapper``。
_CARD_RE = re.compile(r'class="[^"]*cardWrapper[^"]*"')
_MEETING_RE = re.compile(r"Meeting Time:</span>\s*<i>([^<]+)</i>")
_UPDATED_RE = re.compile(
    r"Updated:\s*([A-Z][a-z]{2} \d{1,2}, \d{4} \d{1,2}:\d{2}[AP]M [A-Z]{3})"
)
# 一行四个单元格：区间、当前、前一日、前一周。单元格里可能包 span，先取原文再洗。
_ROW_RE = re.compile(
    r'<td class="[^"]*\bleft\b[^"]*">(.*?)</td>\s*'
    r"<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>",
    re.S,
)
#: ``"4.00 - 4.25"``。单元格被 span 包住时仍能从文本里抽出来。
_RANGE_RE = re.compile(r"([\d.]+)\s*-\s*([\d.]+)")
_TAG_RE = re.compile(r"<[^>]+>")

#: 当日无定价的占位符。investing 输出的是 Unicode em dash。
_DASHES = {"", "-", "—", "–", "&mdash;", "n/a", "N/A"}


def _text(raw: str) -> str:
    return _TAG_RE.sub("", raw or "").strip()


def _pct(text: str) -> Optional[float]:
    """``"26.1%"`` → 26.1；``"—"`` → ``None``（缺失，不补 0）。"""
    cleaned = _text(text).replace("%", "").replace(",", "").strip()
    if cleaned in _DASHES:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _first_card(html: str) -> str:
    """截出最近一次会议那张卡片。认不出结构就返回空串，宁可留空也不错拼。"""
    marks = [m.start() for m in _CARD_RE.finditer(html)]
    if marks:
        end = marks[1] if len(marks) > 1 else len(html)
        return html[marks[0]:end]
    # 没有 cardWrapper（改版）时退回按会议标题切段，仍然只取第一段。
    marks = [m.start() for m in _MEETING_RE.finditer(html)]
    if marks:
        end = marks[1] if len(marks) > 1 else len(html)
        return html[marks[0]:end]
    return ""


def parse(html: str) -> Dict[str, Any]:
    """HTML → ``{meeting, updated, items}``。纯函数，便于离线测。"""
    card = _first_card(html)
    meeting = ""
    m = _MEETING_RE.search(card)
    if m:
        meeting = m.group(1).strip()
    updated = ""
    m = _UPDATED_RE.search(card)
    if m:
        updated = m.group(1).strip()

    items: List[Dict[str, Any]] = []
    for row in _ROW_RE.finditer(card):
        target, current, prev_day, prev_week = row.groups()
        m = _RANGE_RE.search(_text(target))
        if not m:
            continue
        pct = _pct(current)
        if pct is None:
            continue
        items.append(
            {
                "range": f"{m.group(1)} - {m.group(2)}",
                "pct": pct,
                "prev_day": _pct(prev_day),
                "prev_week": _pct(prev_week),
            }
        )
    return {"meeting": meeting, "updated": updated, "items": items}


def _floor(target: str) -> float:
    """``"4.00 - 4.25"`` → 4.00。区间排序按下限，不按字符串。"""
    try:
        return float(str(target).split("-")[0].strip())
    except (ValueError, IndexError):
        return 0.0


def _fetch_html_urllib(timeout: float) -> Optional[str]:
    req = urllib.request.Request(
        URL, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    )
    try:
        return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - 换下一级，不抛
        print(f"fedwatch: urllib failed ({exc})", file=sys.stderr)
        return None


def _fetch_html_playwright(timeout: float = 45.0) -> Optional[str]:
    """无头浏览器兜底。CI 里 chromium 是长图那步本来就装的，缓存命中即可用。"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001 - 没装 playwright 就走降级
        print(f"fedwatch: playwright unavailable ({exc})", file=sys.stderr)
        return None

    page_timeout = int(timeout * 1000)
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception:  # 本机没有 playwright 自带 chromium 时借系统 Chrome
                browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                ctx = browser.new_context(
                    user_agent=UA, locale="en-US", viewport={"width": 1440, "height": 900}
                )
                page = ctx.new_page()
                page.goto(URL, wait_until="domcontentloaded", timeout=page_timeout)
                page.wait_for_timeout(4000)
                return page.content()
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001 - 取不到就降级
        print(f"fedwatch: playwright failed ({exc})", file=sys.stderr)
        return None


def fetch_fedwatch(timeout: float = 20.0) -> Optional[Dict[str, Any]]:
    """取一次 Fed Rate Monitor。失败返回 ``None``，不抛、不补数。"""
    html = _fetch_html_urllib(timeout)
    if not html or "fedRateTbl" not in html:
        html = _fetch_html_playwright() or html
    if not html:
        return None
    data = parse(html)
    if not data["items"]:
        print("fedwatch: no probability rows parsed", file=sys.stderr)
        return None
    data["items"].sort(key=lambda x: _floor(x["range"]))
    data["source"] = "investing"
    return data


if __name__ == "__main__":  # 手动核一次：python -m src.processing.fedwatch
    import json

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(fetch_fedwatch(), ensure_ascii=False, indent=1))
