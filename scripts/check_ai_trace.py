"""核对某一期晚报「外部因子到底用没用」：把输入、正文命中与四段原文并排看。

用法：
    uv run python scripts/check_ai_trace.py 2026-12-11
    uv run python scripts/check_ai_trace.py            # 取 data/ai_trace 里最新一期

底稿由 `post_market._save_ai_trace()` 落盘（data/ai_trace/<date>.json），随
post-market.yml 的 history 步骤提交回仓库。没有底稿时直接说没有，不去猜。

三列的含义，读法要分清：

- 名称命中：正文提到「费城半导体」「美债」「离岸人民币」这类词。只证明它在讲
  这个对象，不证明用的是我们给的数——它也可能从别的知识里说。
- 数值命中：正文出现了输入里的那个数（如 4.873、-5.6 基点、8794.95）。模型编
  不出这种数，出现即等于它读到了输入那一项，这是最强的证据。
- 两列都空：不代表一定没用，也可能是它只写了方向没写数。这时候读下面的四段
  原文自己判断，别拿空白当结论。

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


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) > 1 and argv[1].strip():
        path = TRACE_DIR / f"{argv[1].strip()}.json"
        if not path.exists():
            print(f"没有这一期的底稿：{path.relative_to(ROOT)}")
            print("（12-11 之前的晚报没有留痕，只能从页面正文反推）")
            return 1
    else:
        found = _latest()
        if not found:
            print(f"{TRACE_DIR.relative_to(ROOT)} 下还没有任何底稿")
            return 1
        path = found

    doc = json.loads(path.read_text(encoding="utf-8"))
    macro = doc.get("external_macro") or {}
    hits = {h.get("name"): h for h in doc.get("macro_hits") or []}

    print(f"=== {doc.get('date')}  external_macro 核对底稿 ===")
    print(f"文件：{path.relative_to(ROOT)}")
    if not macro:
        print("这一期没有取到外部因子（external_macro 为空），prompt 要求正文一个字都不提。")
    else:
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
        named = sum(1 for h in hits.values() if h.get("named"))
        valued = sum(1 for h in hits.values() if h.get("value_hit"))
        print()
        print(f"汇总：{len(hits)} 项里，名称命中 {named} 项，数值命中 {valued} 项。")
        if valued == 0 and named == 0:
            print("两项都是 0：正文完全没提外部因子。要么模型判定它与今天无关（可以接受），")
            print("要么它没读到。看下面四段有没有交代理由——一个字都不提，就是没用。")
        elif valued == 0:
            print("只有名称、没有数值：可能只写了方向。要防的是把方向写成今天涨跌的原因，")
            print("prompt 明令禁止（那是 catalysts 与资金面的事），下面正文里逐句核。")

    print()
    print("=== 模型写的四段 ===")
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
