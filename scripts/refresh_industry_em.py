# -*- coding: utf-8 -*-
"""行业表自动维护（2026-12-30）：在册股票出现行业缺口才重抓东财行业分类，并重建行业↔题材共现表。

接入晚报「Record the market history」步骤，不再靠人工月度检查与手动重跑：
  1. 判据：data/stock_codes.json 在册代码中，log/industry_em.json 的 em 为空的数量 > 0；
  2. 无缺口：直接退出（不抓取、不写文件、不重跑下游）；
  3. 有缺口：调 scripts/fetch_industry_em.py 重抓（它失败时不覆盖旧文件），重算缺口：
     · 仍缺：打 ::warning:: 并列出缺失代码，沿用旧表、不重跑下游，次日晚报自动再试；
     · 清零：调 scripts/build_industry_theme_map.py 重建 data/industry_theme_map.json，
       重建失败只打 ::warning::。
  4. 落盘与提交交给同一步骤的提交清单（已含 log/industry_em.json 与 data/industry_theme_map.json）。

行业归属调整（重组、主业变更）没有外部判据，自动检查只看覆盖缺口；缺口出现就是重抓信号。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
CODES = ROOT / "data" / "stock_codes.json"
IND = ROOT / "log" / "industry_em.json"
FETCH = ROOT / "scripts" / "fetch_industry_em.py"
REBUILD = ROOT / "scripts" / "build_industry_theme_map.py"


def _load(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def current_codes(codes_doc: Any) -> List[str]:
    """在册股票代码（data/stock_codes.json 的 rows：名称 → {code, market}）。"""
    rows = codes_doc.get("rows") if isinstance(codes_doc, dict) else None
    out: List[str] = []
    if isinstance(rows, dict):
        values = [v.get("code") if isinstance(v, dict) else v for v in rows.values()]
    elif isinstance(rows, list):
        values = [v.get("code") if isinstance(v, dict) else v for v in rows]
    else:
        values = []
    for raw in values:
        code = str(raw or "").strip()
        if len(code) == 6 and code.isdigit() and code not in out:
            out.append(code)
    return out


def gap_codes(codes: List[str], ind: Any) -> List[str]:
    """在册代码中 em 为空的代码（industry_em.json 缺该代码或 em 为空串）。"""
    ind = ind if isinstance(ind, dict) else {}
    missing: List[str] = []
    for code in codes:
        v = ind.get(code)
        em = v.get("em") if isinstance(v, dict) else ""
        if not (isinstance(em, str) and em.strip()):
            missing.append(code)
    return missing


def _run(script: Path) -> int:
    res = subprocess.run([sys.executable, str(script)], cwd=str(ROOT), check=False)
    return int(res.returncode or 0)


def main() -> int:
    codes = current_codes(_load(CODES))
    if not codes:
        print("::warning::industry_em: data/stock_codes.json 读不到在册代码，跳过")
        return 0
    missing = gap_codes(codes, _load(IND))
    print(
        f"industry_em: 在册 {len(codes)} 只，em 覆盖 {len(codes) - len(missing)}，缺口 {len(missing)}"
    )
    if not missing:
        return 0
    print(
        f"industry_em: 缺口 {len(missing)} 只（{','.join(missing[:10])}"
        f"{'…' if len(missing) > 10 else ''}），重抓东财行业分类"
    )
    _run(FETCH)
    still = gap_codes(codes, _load(IND))
    if still:
        print(
            f"::warning::industry_em: 重抓后仍缺 {len(still)} 只（{','.join(still[:10])}），"
            "沿用旧表，不重跑行业↔题材共现"
        )
        return 0
    print("industry_em: 缺口清零，重建行业↔题材共现 data/industry_theme_map.json")
    rc = _run(REBUILD)
    if rc != 0:
        print(f"::warning::industry_em: 行业↔题材共现重建失败（rc={rc}），沿用旧表")
        return 0
    print("industry_em: 已重抓并重建共现表")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
