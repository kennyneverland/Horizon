# -*- coding: utf-8 -*-
"""推荐票市值分档自动闭环：手动/定时运行入口。

用法：python scripts/market_cap_loop.py [--date YYYY-MM-DD] [--no-llm]
- 统计 data/focus_ledger/*.jsonl 近 20 个回验交易日，写 data/gate_metrics/market_cap_bands.json
- 调模型输出小/中/大盘权重，写 data/strategy/market_cap_weights.json
"""
import argparse
import os
import sys
from datetime import date as _date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from src.processing import market_cap_loop  # noqa: E402


def _load_conf(path: str = "config.yaml"):
    try:
        import yaml
        doc = yaml.safe_load(open(path, encoding="utf-8")) or {}
        return doc.get("ai") or doc.get("llm") or {}
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=_date.today().isoformat())
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()
    conf = _load_conf()
    doc = market_cap_loop.run_day(args.date, conf=conf, use_model=not args.no_llm)
    print(doc.get("weights"), doc.get("reason"))


if __name__ == "__main__":
    main()
