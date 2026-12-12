"""CLI entry point for Horizon."""

import argparse
import asyncio
import json
import shlex
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv
from rich.console import Console

from ._cli import add_data_dir_arguments, add_log_level_argument
from .console_icons import get_icons
from .logging_config import configure_logging
from .storage.manager import ConfigError, StorageManager
from .orchestrator import BalancedDigestResult, HorizonOrchestrator
from .collection_window import collection_hours
from .models import AIProvider, GoogleNewsConfig
from .processing.us_movers import (
    MOVER_MAX_PER_QUERY,
    MOVER_WINDOW_HOURS,
    clean_company_name,
    fetch_us_movers,
    filter_mover_items,
    load_names,
)
from .processing import ashare_brief
from .processing.weekend import weekend_notice
from .processing.lianban_calendar import (
    archive_exists,
    calendar_note,
    fetch_calendar,
    load_events,
    parse,
    save_events,
    RESULTS_PER_QUERY,
    to_queries,
)
from .processing.premarket import fetch_premarket
from .processing.mainline import refresh as refresh_mainline
from .processing.source_cap import apply_balanced_digest_with_cap, load_per_source_limit
from .processing.theme_index_refresh import is_refresh_day, refresh_theme_index


console = Console(stderr=True)


class _SourceCappedOrchestrator(HorizonOrchestrator):
    """Orchestrator that also enforces an optional per-source digest cap.

    The cap is read from ``data/digest_limits.json`` and applied on top of the
    regular per-group quotas; when a source exceeds the cap, its lowest-scored
    extra items leave the candidate pool so other sources can fill those slots.
    """

    def __init__(self, *args, per_source_limit=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.per_source_limit = per_source_limit
        # 日历事件只在本次运行注入一次：重复注入会重复检索同一批 query。
        self._calendar_injected = False
        self._event_queries: set[str] = set()
        # 早盘快讯转出来的 query，命中条目打 brief_driven，同样提到组内最前。
        self._brief_queries: set[str] = set()
        # 美股异动转出来的 query，命中条目打 mover_driven。
        self._mover_queries: set[str] = set()
        self._mover_stats: dict = {}

    def apply_balanced_digest(self, items, *, log: bool = True):
        return apply_balanced_digest_with_cap(
            self,
            items,
            super().apply_balanced_digest,
            limit=self.per_source_limit,
            log=log,
        )

    async def fetch_all_sources(self, since):
        """抓取前先补两类 query，抓完再给命中条目打标。

        两类都不进正文：三星事件要的是「数据落地后市场怎么读」，早盘快讯要的是
        「这条快讯背后有没有一篇完整报道」。检索回来的报道才进板块。任何一个源
        取不到都跳过，抓取照常进行。
        """
        if not self._calendar_injected:
            self._calendar_injected = True
            await self._inject_calendar_queries()
            await self._inject_brief_queries()
            await self._inject_us_mover_queries()
        items = await super().fetch_all_sources(since)
        items = self._filter_mover_items(items)
        self._save_mover_stats()
        for item in items:
            query = (item.metadata or {}).get("gn_query")
            if not query:
                continue
            if query in self._event_queries:
                item.metadata["event_driven"] = True
            elif query in self._brief_queries:
                item.metadata["brief_driven"] = True
            elif query in self._mover_queries:
                item.metadata["mover_driven"] = True
        return items

    async def _inject_calendar_queries(self) -> None:
        """把前一日 09:00 之后的三星事件变成 Google News 检索 query。

        日历页只保留「今天及以后」——次日再抓，前一天那一整块已经不在了。所以
        当天跑的时候先把今天的三星落盘，次日读存档；存档没有（首次上线那天）
        才退回页面，页面里若还留着昨天也能用上。

        09:00 之前的事件，前一日早报已经覆盖过，再搜一次是重复；名称残缺的
        条目检索不出东西，由 lianban_calendar 一并跳过。
        """
        sources = self.config.sources.google_news
        if not sources or not sources.enabled:
            return
        # 北京时间的「今天」和「昨天」：早报 09:02 起跑，要的是前一日盘后到今早
        # 落地的事件，而落盘的是今天这一整天的三星。
        now = datetime.now(timezone(timedelta(hours=8)))
        today = now.strftime("%Y-%m-%d")
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        page = None
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                page = await fetch_calendar(client)
        except Exception as exc:  # noqa: BLE001 - 客户端都建不起来，同样只是「没取到」
            self.console.print(f"[yellow]日历客户端不可用：{exc}[/yellow]")
        page_ok = page is not None
        if page_ok:
            today_events = parse(page, today)
            # 空列表也落盘：那是「今天查过、确实没有三星」的证据，次日页面取不到时
            # 才分得清「确定没有」与「没取到」。取不到页面时绝不写空档。
            if save_events(today_events, today):
                self.console.print(
                    f"[dim]日历落盘：{today} {len(today_events)} 条[/dim]"
                )
        events = load_events(yesterday)
        if not events and page_ok:
            events = parse(page, yesterday)
        if not events:
            # 两种「没有」不能共用一句话：页面取到了、昨日确实没有三星，这是确定的
            # 结论；页面取不到、也没有存档，只是这次没取到——讲成「无事件」，下次读
            # 日志的人会以为那天真的没有数据落地。
            level, text = calendar_note(
                yesterday, page_ok, archive_exists(yesterday)
            )
            self.console.print(f"[{level}]{text}[/{level}]")
            return
        existing = {query.query for query in sources.queries}
        for query in to_queries(events):
            if query.query in existing:
                continue
            sources.queries.append(query)
            self._event_queries.add(query.query)
            self.console.print(f"[dim]日历事件进检索：{yesterday} {query.query}[/dim]")

    async def _inject_brief_queries(self) -> None:
        """早盘快讯 → 检索 query。

        09:25 定稿的那份快讯，绝大多数是单行、没有正文的短消息：信息是真的，但
        AI 评分上不去、也落不到题材词上，最后只能挤在「要闻补充」小字块里。拿
        标题去检索，把它补成一篇可评分的完整报道，才有资格进中国股市板块。

        这里读的是此刻页面上的快讯（不等 09:25 定稿）：早报 09:45 要出，等不起。
        定稿那份由 summarizer 自己再读一次，两处互不影响。
        """
        sources = self.config.sources.google_news
        if not sources or not sources.enabled:
            return
        try:
            brief = await fetch_premarket()
        except Exception as exc:  # noqa: BLE001 - 快讯拿不到不影响主流程
            self.console.print(f"[yellow]早盘快讯读取失败：{exc}[/yellow]")
            return
        news = (brief or {}).get("news") or []
        if not news:
            self.console.print("[dim]早盘快讯为空，跳过注入[/dim]")
            return
        existing = {query.query for query in sources.queries}
        for query in ashare_brief.to_queries(news):
            if query.query in existing:
                continue
            sources.queries.append(query)
            self._brief_queries.add(query.query)
            self.console.print(f"[dim]快讯进检索：{query.query}[/dim]")

    def _filter_mover_items(self, items):
        """异动条目过 24 小时窗口，同一查询最多留 2 条（最早优先）。

        筛选本身在 processing.us_movers.filter_mover_items，这里只负责调用和记账——
        同一份逻辑不允许两份实现，否则测试测的和跑的不是一个东西。
        """
        if not self._mover_queries:
            return items
        kept, stats = filter_mover_items(items, self._mover_queries)
        self._mover_stats = stats
        recalled = sum(row["recalled"] for row in stats.values())
        in_window = sum(row["in_window"] for row in stats.values())
        final = sum(row["kept"] for row in stats.values())
        if stats:
            # 这行连续三天都是「8 个检索词，召回 40 条，过窗口 40 条，最终 16 条」，
            # 2026-12-11 的评估报告据此怀疑它是常量而非实测。查下来不是：每个词
            # 召回上限 RESULTS_PER_QUERY=5、最多留 MOVER_MAX_PER_QUERY=2 条，
            # 8 个词的天花板就是 40 与 16，数字一样正说明每天都顶到了上限。
            # 把上限写进同一行，下次不必再从代码反推。
            self.console.print(
                f"[dim]美股异动筛选：{len(stats)} 个检索词，召回 {recalled} 条，"
                f"过窗口 {in_window} 条，最终 {final} 条，丢弃 {recalled - final} 条"
                f"（每词召回上限 {RESULTS_PER_QUERY} 条、最多留 {MOVER_MAX_PER_QUERY} 条，"
                f"故上限为召回 {len(stats) * RESULTS_PER_QUERY} 条 / 留 "
                f"{len(stats) * MOVER_MAX_PER_QUERY} 条）"
                f"{'，触顶：召回数等于上限，市场异动可能多于这个数' if recalled >= len(stats) * RESULTS_PER_QUERY else ''}"
                f"[/dim]"
            )
        return kept

    def _save_mover_stats(self) -> None:
        """命中率落盘：data/us_movers_hits/YYYY-MM-DD.json。

        没有这份数据，跑一周也只能说“感觉还行”。
        写不了不挡报告，但要报一声。
        """
        stats = getattr(self, "_mover_stats", None)
        if not stats:
            return
        try:
            day = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
            folder = Path("data") / "us_movers_hits"
            folder.mkdir(parents=True, exist_ok=True)
            doc = {
                "date": day,
                "window_hours": MOVER_WINDOW_HOURS,
                "max_per_query": MOVER_MAX_PER_QUERY,
                "queries": stats,
                "totals": {
                    key: sum(row[key] for row in stats.values())
                    for key in ("recalled", "in_window", "kept")
                },
            }
            (folder / f"{day}.json").write_text(
                json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.console.print(f"[dim]异动命中率已落盘：{folder / (day + '.json')}[/dim]")
        except Exception as exc:  # noqa: BLE001 - 统计写不了不挡出报
            self.console.print(f"[yellow]异动命中率落盘失败：{exc}[/yellow]")

    async def _inject_us_mover_queries(self) -> None:
        """美股异动 → Google News 检索 query（英文源）。

        与前两处的区别只有语言：日历事件是 PMI 这类宏观，中文媒体会报，
        所以用 zh-CN/CN；美股个股不行，“SanDisk” 拿去中文源几乎空手，
        必须 en-US/US。

        时间窗不在 query 里做：24 小时是过滤条件，不是检索条件。
        多召回几条再按 pubDate 筛，成本是解析而不是请求，
        所以省 query 和放宽时间窗不冲突。
        """
        sources = self.config.sources.google_news
        if not sources or not sources.enabled:
            return
        try:
            movers = await fetch_us_movers()
        except Exception as exc:  # noqa: BLE001 - 异动拿不到不该挡抓取
            self.console.print(f"[yellow]美股异动读取失败：{exc}[/yellow]")
            return
        if not movers:
            self.console.print("[dim]美股异动为空，跳过注入[/dim]")
            return
        names = load_names()
        existing = {query.query for query in sources.queries}
        added = 0
        for mover in movers:
            # 杠杆 ETF 不参与：它跌是板块放大，不是某家公司的驱动。
            if mover.get("kind") == "etf":
                continue
            code = str(mover.get("code") or "")
            # 没有英文名就用代码：宁可召回差一点，也不编一个名字。
            query_text = clean_company_name(names.get(code, "")) or code.upper()
            if not query_text or query_text in existing:
                continue
            sources.queries.append(
                GoogleNewsConfig(
                    enabled=True,
                    query=query_text,
                    language="en-US",
                    country="US",
                    ceid="US:en",
                    max_results=RESULTS_PER_QUERY,
                    category="finance",
                    profile="finance-news",
                )
            )
            existing.add(query_text)
            self._mover_queries.add(query_text)
            added += 1
            self.console.print(f"[dim]美股异动进检索：{query_text}[/dim]")
        if not added:
            self.console.print("[dim]美股异动无新增检索词[/dim]")

    def _apply_balanced_digest_base(self, items, *, log: bool = True):
        """配额分配后再做一次稳定重排：事件与快讯检索回来的条目提到同组最前。

        分数不动，页面上不会出现虚高的星级；``sorted`` 是稳定的，其余条目
        保持原来的评分顺序。
        """
        result = super()._apply_balanced_digest_base(items, log=log)
        picked = sorted(
            result.items,
            key=lambda item: not (
                (item.metadata or {}).get("event_driven")
                or (item.metadata or {}).get("brief_driven")
            ),
        )
        return replace(result, items=picked)


def print_banner():
    """Print the application banner."""
    banner = r"""
[bold blue]
  _    _            _
 | |  | |          (_)
 | |__| | ___  _ __ _ ___  ___  _ __
 |  __  |/ _ \| '__| |_  / / _ \| '_ \
 | |  | | (_) | |  | |/ / | (_) | | | |
 |_|  |_|\___/|_|  |_/___| \___/|_| |_|
[/bold blue]
[cyan]  AI-Driven Information Aggregation System[/cyan]
    """
    console.print(banner)


def _hours_argument(value: str) -> int:
    """Parse the CLI override. Positivity is checked later, once, with the config value."""
    try:
        return int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from exc


def _now_cst():
    """北京时间的「现在」。单列一个函数，测试可以换成固定日期。

    闸按当天日期判，测试若跟着跑就会在周六日红——那是把运行日历混进了用例。
    """
    return datetime.now(timezone(timedelta(hours=8)))


def _weekend_notice(now, *, allow_weekend: bool) -> str:
    """周末不出报时返回一句提示，否则返回空串。

    2026-12-12 加。此前只有 workflow 收尾的 stamp_build_marker 判周日，而文字版
    推送在 ``uv run horizon`` 里就发出去了，收尾闸根本管不到——12-12 周六 09:46
    的早报就是这样发出去的。闸挪到这里：生成与推送都还没开始。
    """
    return weekend_notice(now, allow_weekend=allow_weekend)


def main():
    """Main CLI entry point."""
    configure_logging(console)
    print_banner()
    icons = get_icons()

    parser = argparse.ArgumentParser(description="Horizon - AI-Driven Information Aggregation System")
    parser.add_argument("--hours", type=_hours_argument, help="Force fetch from last N hours")
    parser.add_argument(
        "--allow-weekend",
        action="store_true",
        help="周六、周日也出报：只给回补与重跑用，定时任务不要带",
    )
    add_data_dir_arguments(parser)
    add_log_level_argument(parser)
    args = parser.parse_args()

    configure_logging(console, level=args.log_level)

    # 周末不出报：周六、周日都不跑。回补与重跑带 --allow-weekend 放行，与「手动
    # dispatch 一律放行」的口径一致——一刀切挡掉会把回补和重跑也挡住。
    notice = _weekend_notice(_now_cst(), allow_weekend=args.allow_weekend)
    if notice:
        console.print(f"[yellow]{icons['warning']} {notice}：跳过抓取、生成与推送[/yellow]")
        return 0

    try:
        # Load environment variables from .env file
        load_dotenv()

        data_dir = Path(args.data_dir)

        # Initialize storage manager
        storage = StorageManager(data_dir=str(data_dir), config_path=args.config)

        # Load configuration
        try:
            config = storage.load_config()
        except FileNotFoundError:
            console.print(
                f"[bold red]{icons['error']} Configuration file not found![/bold red]\n"
            )
            console.print(f"Expected config: [cyan]{storage.config_path}[/cyan]\n")

            example_path = data_dir / "config.example.json"
            if not example_path.exists():
                example_path = Path("data/config.example.json")
            if example_path.exists():
                target_parent = storage.config_path.parent
                if target_parent != Path("."):
                    console.print(
                        f"Create the destination directory:\n"
                        f"  [cyan]mkdir -p {shlex.quote(str(target_parent))}[/cyan]\n"
                    )
                console.print(
                    f"Copy the example config and edit it:\n"
                    f"  [cyan]cp {shlex.quote(str(example_path))} "
                    f"{shlex.quote(str(storage.config_path))}[/cyan]\n"
                )
            if args.config is None and data_dir == Path("data"):
                console.print(
                    "Or run [bold cyan]uv run horizon-wizard[/bold cyan] to launch the interactive setup wizard.\n"
                )
            sys.exit(1)
        except ConfigError as e:
            console.print(
                f"[bold red]{icons['error']} Error loading configuration: {e}[/bold red]"
            )
            sys.exit(1)
        except Exception as e:
            console.print(
                f"[bold red]{icons['error']} Error loading configuration: {e}[/bold red]"
            )
            sys.exit(1)

        icons = get_icons(config.display.icon_style)

        # The mainline matrix is a fact about the previous close, read once per
        # run: the Sunday refresh records it and the digest annotates candidates
        # with it. Losing it costs the annotation, never the run.
        try:
            refresh_mainline(data_dir)
        except Exception as exc:  # noqa: BLE001 - annotation is optional
            console.print(f"[yellow]Mainline snapshot unavailable: {exc}[/yellow]")

        # Sunday publishes no digest: the only job is keeping the theme
        # catalogue level with the listing page, so the next week's picks can
        # reach themes the shipped snapshot does not carry yet.
        if is_refresh_day():
            console.print(
                "[cyan]Sunday run: refreshing the lianban theme index instead of publishing[/cyan]"
            )
            theme_count = asyncio.run(refresh_theme_index(data_dir))
            if theme_count > 0:
                console.print(f"[green]Theme index holds {theme_count} themes[/green]")
            else:
                console.print(
                    "[yellow]Theme index not updated; the warning above says why[/yellow]"
                )
            return

        if config.ai.provider == AIProvider.OPENAI_CHATGPT:
            from .ai.chatgpt_auth import MANAGE_USAGE_URL
            console.print(f"Using ChatGPT plan. Manage usage: {MANAGE_USAGE_URL}")

        # Config value and CLI override meet here. The orchestrator receives the int.
        try:
            window = collection_hours(config.collection.time_window_hours, args.hours)
        except ValueError as exc:
            console.print(f"[bold red]{icons['error']} {exc}[/bold red]")
            sys.exit(2)

        per_source_limit = load_per_source_limit(data_dir / "digest_limits.json")
        orchestrator = _SourceCappedOrchestrator(
            config, storage, console=console, per_source_limit=per_source_limit
        )
        asyncio.run(orchestrator.run(force_hours=window))

    except KeyboardInterrupt:
        console.print(f"\n[yellow]{icons['warning']} Interrupted by user[/yellow]")
        sys.exit(0)
    except Exception as e:
        console.print(f"\n[bold red]{icons['error']} Fatal error: {e}[/bold red]")
        console.print_exception()
        sys.exit(1)


if __name__ == "__main__":
    main()