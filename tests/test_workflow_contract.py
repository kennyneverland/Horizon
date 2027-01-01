"""workflow_contract 的守卫测试。

每一条都对应一次真实事故或一个真会被写出来的错误：11-28 删掉整个 guard
job、去掉 brief 的 needs、把 cron 改到和主路径撞车、删掉 signals 记账步骤。
这些在版本表里全都看不出来——字节变了版本表跟着变，闸就一起放过。
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import workflow_contract as wc  # noqa: E402


def _stage(tmp_path: Path, mutate=None) -> Path:
    """把契约涉及的 workflow 复制到临时根，按需改写，返回临时根。"""
    for rel in wc.CONTRACTS:
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        text = (ROOT / rel).read_text(encoding="utf-8")
        dst.write_text(mutate(rel, text) if mutate else text, encoding="utf-8")
    return tmp_path


def test_repo_satisfies_contract():
    assert wc.check(ROOT) == []


def test_scan_does_not_treat_on_block_as_jobs():
    """on: 下的 schedule:/workflow_dispatch: 同样缩进 2，不能算成 job。"""
    text = (
        "on:\n"
        "  schedule:\n"
        "    - cron: '0 12 * * 1-5'\n"
        "  workflow_dispatch:\n"
        "jobs:\n"
        "  guard:\n"
        "    runs-on: ubuntu-24.04\n"
        "  brief:\n"
        "    needs: guard\n"
        "    if: needs.guard.outputs.skip != 'true'\n"
    )
    cron, jobs = wc.scan(text)
    assert cron == ["0 12 * * 1-5"]
    assert set(jobs) == {"guard", "brief"}
    assert jobs["brief"]["needs"] == "guard"
    assert jobs["brief"]["if"].startswith("needs.guard.outputs.skip")


def test_scan_collects_step_names():
    text = (
        "jobs:\n"
        "  brief:\n"
        "    steps:\n"
        "      - uses: actions/checkout@v6\n"
        "      - name: Build the brief\n"
        "        run: echo hi\n"
    )
    _, jobs = wc.scan(text)
    assert jobs["brief"]["steps"] == ["Build the brief"]


def test_dropping_guard_job_is_caught(tmp_path):
    """11-28 a9dde740 的原样事故：整个 guard job 被删。"""
    def mutate(rel, text):
        if not rel.endswith("post-market.yml"):
            return text
        start = text.index("  guard:\n")
        end = text.index("  brief:\n")
        return text[:start] + text[end:]
    problems = wc.check(_stage(tmp_path, mutate))
    assert any("缺少 job: guard" in p for p in problems)


def test_dropping_needs_is_caught(tmp_path):
    def mutate(rel, text):
        if not rel.endswith("post-market.yml"):
            return text
        return text.replace("  brief:\n    needs: guard\n", "  brief:\n", 1)
    problems = wc.check(_stage(tmp_path, mutate))
    assert any("brief.needs 应为 guard" in p for p in problems)


def test_cron_colliding_with_worker_is_caught(tmp_path):
    """把兜底 cron 改到 18:30，会和 Cloudflare Worker 的主路径撞在同一分钟。"""
    def mutate(rel, text):
        if not rel.endswith("post-market.yml"):
            return text
        return text.replace("cron: '0 12 * * 1-5'", "cron: '30 10 * * 1-5'", 1)
    problems = wc.check(_stage(tmp_path, mutate))
    assert any("cron 不含 '0 12 * * 1-5'" in p for p in problems)


def test_dropping_signal_step_is_caught(tmp_path):
    """11-28 同一次提交还删了 Record the signal version。"""
    def mutate(rel, text):
        if not rel.endswith("post-market.yml"):
            return text
        return text.replace("      - name: Record the signal version\n", "", 1)
    problems = wc.check(_stage(tmp_path, mutate))
    assert any("缺少步骤: Record the signal version" in p for p in problems)


def test_dropping_daily_summary_gate_is_caught(tmp_path):
    def mutate(rel, text):
        if not rel.endswith("daily-summary.yml"):
            return text
        return text.replace("    needs: guard\n", "", 1)
    problems = wc.check(_stage(tmp_path, mutate))
    assert any("daily-summary.needs 应为 guard" in p for p in problems)


def test_ci_still_runs_the_contract_check():
    """闸本身不能被静默拆除。

    11-28 的事故是「加功能时顺手删了闸」。同一只手也能顺手删掉 ci.yml 里调用
    workflow_contract.py 的那一步——那时脚本再也不会跑，版本表看不出来，没有任何
    东西会红。所以这里反过来断言：调用必须还在，本测试也必须在 required 数组里。
    """
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "scripts/workflow_contract.py --check" in text, (
        "ci.yml 少了 Workflow contract 步骤：结构契约不再被调用"
    )
    assert "tests/test_workflow_contract.py" in text, (
        "ci.yml 的 required 数组少了本测试：删掉上面的断言就没人管"
    )

def test_post_market_commits_theme_next_day():
    """隔日回验产物要随 Record the market history 提交，否则只留在 runner 上。"""
    text = (ROOT / ".github/workflows/post-market.yml").read_text(encoding="utf-8")
    assert "data/theme_next_day" in text


def test_dispatch_keeps_a_push_off_switch():
    """重跑必须能关掉推送。

    2026-11-30 晚报为查双跑问题跑了三遍，每遍都推 4 条；第 2 个地址是免费版
    5 条/天，第 5 次起 40001 拒收，朋友那天后半程什么都没收到。验证渲染不需要
    推送，所以 dispatch 必须留一个「只出页面、不烧额度」的开关——而且它得同时
    接到两个脚本上，只关文字版、长图照样烧额度等于没关。
    """
    text = (ROOT / ".github/workflows/post-market.yml").read_text(encoding="utf-8")
    assert "      no_push:\n" in text, "dispatch 少了 no_push 输入"
    assert text.count("github.event.inputs.no_push") == 3, (
        "no_push 没有同时接到 Build the brief、Push long image 与推送校验三步"
    )
    assert text.count('EXTRA="--no-push"') == 2, (
        "两个脚本的 --no-push 没有都接上：文字版与长图必须一起关"
    )


def test_daily_summary_blocks_long_image_without_cjk_font():
    """12-16 长图乱码复发：字体安装不能再被第三方 apt 源短路，且无 CJK 字体必须硬停。

    12-03 的 f5aa974 补了 fonts-noto-cjk，5548cd5 又改成安装失败也继续发图；
    12-16 runner 上微软源 403，整条 apt-get update 失败把字体安装一起短路，
    长图再次变成空心方框。这里锁住三条：只更新 Ubuntu 官方源、apt 失败有直下
    Noto 字体兜底、fc-list 为空时 exit 1（不再发乱码长图）。
    """
    text = (ROOT / ".github/workflows/daily-summary.yml").read_text(encoding="utf-8")
    assert "ubuntu.sources" in text, "字体安装没有把 apt 更新限定到 Ubuntu 官方源"
    assert "NotoSansCJKsc-Regular.otf" in text, "apt 字体安装失败时没有备用字体下载"
    assert "未检测到中文字体" in text and "exit 1" in text, "缺中文字体时没有硬闸门"
    assert "apt-get update -qq && sudo apt-get install" not in text, (
        "字体安装又绑回整条 apt-get update：任何第三方源失败都会短路中文字体安装"
    )


def test_thsdk_install_pin_has_fallback():
    """2026-12-30：thsdk 钉死 2.0.4，上游从 PyPI 删掉该版本后两期安装失败，
    晚报 stock_flow 未落盘、主力净额与成交额主源整块退化（安装失败只 warning 不阻断）。
    契约：主钉 2.0.5 + 2.x 范围回退 + 最终失败提级 ::error::，两个 workflow 同步。
    """
    for rel in (".github/workflows/post-market.yml", ".github/workflows/daily-summary.yml"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "thsdk==2.0.4" not in text, f"{rel} 仍钉在 PyPI 已不存在的 thsdk==2.0.4"
        lines = [ln for ln in text.splitlines() if "thsdk==" in ln or "thsdk>=" in ln]
        assert len(lines) == 1, f"{rel} 应有且只有一行 thsdk 安装命令: {lines}"
        cmd = lines[0]
        assert "thsdk==2.0.5" in cmd, f"{rel} 未主钉 thsdk==2.0.5"
        assert "thsdk>=2.0.5,<3" in cmd, f"{rel} 缺少 2.x 范围回退（上游再删版本时会重演整块退化）"
        assert "::error::" in cmd, f"{rel} thsdk 安装失败仍只是 ::warning::，应提级 ::error::"


def test_holiday_no_evening_brief_and_no_morning_watch():
    """2027-01-01（元旦休市，周五）：用户决定休市日不出晚报、早报不印早盘观察段。

    晚报：fresh 闸的休市分支改 ok=false（此前 ok=true 出休市版），下游全部按
    ok=='true' 判断，整期跳过；早报：开盘块快照非空不等于开市，只有当日封板池
    (today) 有数才算开市，且「早盘观察（承接昨日晚报）」只在 trading is True 时渲染。
    """
    text = (ROOT / ".github/workflows/post-market.yml").read_text(encoding="utf-8")
    assert "休市：晚报不出" in text, "休市分支没有改成不出晚报"
    seg = text.split('if [ "$CLOSED" = "yes" ]; then', 1)[1].split("else", 1)[0]
    assert 'echo "ok=false"' in seg, "休市分支仍放行（ok 不是 false）"
    assert 'echo "ok=true"' not in seg, "休市分支仍写 ok=true"
    summ = (ROOT / "src/ai/summarizer.py").read_text(encoding="utf-8")
    assert '(opening_snapshot or {}).get("today")' in summ, (
        "开盘块快照非空仍被当成开市：休市日会跳过交易日历判定"
    )
    assert 'if language == "zh" and trading is True' in summ, (
        "早盘观察段没有按 trading is True 收口：休市日/判不出来仍会印"
    )
