"""核对某一期晚报「喂进去的数据模型用没用」：输入、块级覆盖、四段原文并排看。

用法：
    uv run python scripts/check_ai_trace.py 2026-12-11
    uv run python scripts/check_ai_trace.py            # 取 data/ai_trace 里最新一期

底稿由 `post_market._save_ai_trace()` 落盘（data/ai_trace/<date>.json），随
post-market.yml 的 history 步骤提交回仓库。没有底稿时直接说没有，不去猜。

读法要分清两件事：

1. **块级覆盖**：每块输入里的数字，有多少出现在了正文。某块长期 0 命中，说明
   它要么没被读到、要么被判定无关——两种情况都该在优化时看一眼，而不是继续
   白喂。这是「模型对输入保持静默」最直接的证据。
2. **只写方向不算静默**：覆盖率低不等于没用，模型可能换了说法（「费城半导体
   昨夜大跌」而没有引用 4.69%）。所以覆盖率只用来排序找嫌疑，结论要看四段原文。

这个脚本只做核对，不改任何数据、不重跑模型。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACE_DIR = ROOT / "data" / "ai_trace"


def _latest() -> Path | None:
    files = sorted(TRACE_DIR.glob("*.json"))
    return files[-1] if files else None


def _load(argv: list[str]) -> dict | None:
    if len(argv) > 1 and argv[1].strip():
        path = TRACE_DIR / f"{argv[1].strip()}.json"
        if not path.exists():
            print(f"没有这一期的底稿：{path.relative_to(ROOT)}")
            print("（12-11 之前的晚报没有留痕，只能从页面正文反推）")
            return None
    else:
        found = _latest()
        if not found:
            print(f"{TRACE_DIR.relative_to(ROOT)} 下还没有任何底稿")
            return None
        path = found
    print(f"文件：{path.relative_to(ROOT)}")
    return json.loads(path.read_text(encoding="utf-8"))


def _coverage(doc: dict) -> None:
    rows = doc.get("input_coverage") or []
    print("\n=== 块级覆盖：这块输入被正文用到了多少 ===")
    if not rows:
        print("这一期没有块级覆盖记录（12-11 之前的底稿只有外部因子）。")
        return
    print(f"输入 {doc.get('input_bytes') or '?'} 字节，{len(rows)} 块。按命中率升序，最上面最被忽略。")
    print("命中率＝（名称命中＋数字命中）／（名称数＋数字数）；两列明细分开看——")
    print()
    print(f"{'块':<22}{'名称命中':>9}{'数字命中':>9}{'命中率':>8}")
    for r in rows:
        ratio = r.get("ratio")
        mark = "  ← 0 命中" if ratio == 0 else ""
        name_cell = f"{r.get('names_hit')}/{r.get('names')}"
        num_cell = f"{r.get('numbers_hit')}/{r.get('numbers')}"
        pct = f"{ratio * 100:.0f}%" if isinstance(ratio, (int, float)) else "—"
        print(f"{str(r.get('key')):<22}{name_cell:>9}{num_cell:>9}{pct:>8}{mark}")
    silent = [r.get("key") for r in rows if r.get("ratio") == 0]
    if silent:
        print()
        print(f"0 命中 {len(silent)} 块：{'、'.join(str(x) for x in silent)}")
        print("长期 0 命中要查两件事：prompt 有没有告诉模型这块是干什么用的；")
        print("以及这块数据是不是本来就与当日判断无关（无关的块该删，不要白占上下文）。")


def _macro(doc: dict) -> None:
    macro = doc.get("external_macro") or {}
    hits = {h.get("name"): h for h in doc.get("macro_hits") or []}
    print("\n=== 外部因子：名称与数值分两列 ===")
    if not macro:
        print("这一期没有取到外部因子（external_macro 为空），prompt 要求正文一个字都不提。")
        return
    print(f"as_of：{macro.get('as_of') or '—'}   缺失：{'、'.join(macro.get('missing') or []) or '无'}")
    print()
    print(f"{'因子':<12}{'数值':>12}{'涨跌%':>9}{'bp':>8}   名称  数值")
    for x in macro.get("items") or []:
        name = str(x.get("name") or "")
        hit = hits.get(name) or {}
        bp = x.get("bp")
        print(
            f"{name:<12}{str(x.get('value')):>12}{str(x.get('pct')):>9}"
            f"{(str(bp) if bp is not None else '—'):>8}   "
            f"{'是' if hit.get('named') else '否':<4}  "
            f"{('、'.join(hit.get('value_hit') or []) or '否')}"
        )
    valued = sum(1 for h in hits.values() if h.get("value_hit"))
    named = sum(1 for h in hits.values() if h.get("named"))
    print()
    print(f"汇总：{len(hits)} 项里，名称命中 {named} 项，数值命中 {valued} 项。")
    if valued == 0 and named == 0:
        print("两项都是 0：正文完全没提外部因子。要么模型判定它与今天无关（可以接受），")
        print("要么它没读到。看下面四段有没有交代理由——一个字都不提，就是没用。")
    elif valued == 0:
        print("只有名称、没有数值：可能只写了方向。要防的是把方向写成今天涨跌的原因，")
        print("prompt 明令禁止（那是 catalysts 与资金面的事），下面正文里逐句核。")


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    doc = _load(argv)
    if doc is None:
        return 1
    print(f"=== {doc.get('date')} 模型输入使用核对 ===")
    _coverage(doc)
    _macro(doc)

    print("\n=== 模型写的四段 ===")
    for sec in doc.get("sections") or []:
        print(f"\n【{sec.get('h')}】{sec.get('p')}")
    if doc.get("risk"):
        print(f"\n【明日风险】{doc.get('risk')}")
    for w in doc.get("watch") or []:
        if isinstance(w, dict):
            print(f"\n【观察点·{w.get('kind') or ''}】{w.get('if')} → {w.get('then')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
