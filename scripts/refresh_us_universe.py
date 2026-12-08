#!/usr/bin/env python3
"""重建美股异动的市值池，写入 data/us_movers_universe.json。

为什么要有这个脚本：早报里的懒性重建（缓存过期才重建）只在早报
跑的时候生效。早报那一步要翻 46 页，拖慢出报；而且一旦某天接口抖动，它会在
最不合适的时候（早报出报前几分钟）去重建。把它挑到每周的一个固定时间，
早报就只读缓存，稳定且快。

完整性要求：**没凑够配额就失败退出，不覆盖旧缓存**。
宁可用上周的名单，也不把一份只有 120 只的残缺表写进去——那样池子会静默变窄，而早报
上看不出任何异常。

用法：
  python scripts/refresh_us_universe.py
  python scripts/refresh_us_universe.py --allow-short   # 调试用：不满配额也写
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import httpx  # noqa: E402

from src.processing.us_movers import (  # noqa: E402
    HEADERS,
    NASDAQ_SIZE,
    NYSE_SIZE,
    TIMEOUT_SECONDS,
    _write_universe,
    rebuild_universe,
)

logger = logging.getLogger("refresh_us_universe")


async def run(allow_short: bool) -> int:
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
        nasdaq, nyse, pages, names = await rebuild_universe(client)

    print(f"pages scanned: {pages}")
    print(f"nasdaq: {len(nasdaq)}/{NASDAQ_SIZE}")
    print(f"nyse:   {len(nyse)}/{NYSE_SIZE}")

    short = len(nasdaq) < NASDAQ_SIZE or len(nyse) < NYSE_SIZE
    if short and not allow_short:
        # 不写残缺表：旧缓存留着，下周再试。
        print("::error::universe is short of quota; keeping the previous cache", file=sys.stderr)
        return 1

    _write_universe(nasdaq, nyse, pages, names)
    print(f"wrote {len(nasdaq) + len(nyse)} codes")
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-short",
        action="store_true",
        help="没凑够配额也写入（仅调试用）",
    )
    args = parser.parse_args()
    return asyncio.run(run(args.allow_short))


if __name__ == "__main__":
    raise SystemExit(main())
