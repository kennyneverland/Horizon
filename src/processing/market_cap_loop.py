# -*- coding: utf-8 -*-
"""推荐票市值分档自动闭环（12-20 用户拍板）。

口径：
- 小盘 <50 亿、中盘 50–200 亿、大盘 >=200 亿（流通市值，亿元）。
- 统计近 20 个有回验的交易日，每只推荐票取次日涨跌幅、是否涨停、所属题材是否兑现。
- 模型读分档统计，输出小/中/大盘权重（0.5–1.5，默认 1.0），写 data/strategy/market_cap_weights.json；
  次日 focus_ledger.record 排序实际读取，记录版本、理由、生效日，可回滚（改回 1.0）。
- 无回验样本或模型失败时保持现有权重，不阻断出报。
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import statistics
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent.parent
LEDGER_GLOB = str(ROOT / "data" / "focus_ledger" / "*.jsonl")
WEIGHTS_PATH = ROOT / "data" / "strategy" / "market_cap_weights.json"
BANDS_PATH = ROOT / "data" / "gate_metrics" / "market_cap_bands.json"
BANDS = ("small", "mid", "large")
BAND_LABELS = {"small": "小盘(<50亿)", "mid": "中盘(50-200亿)", "large": "大盘(>=200亿)"}
DEFAULT_WEIGHTS = {b: 1.0 for b in BANDS}

PROMPT = (
    "你是A股短线推荐票的市值分档调权助手。输入是近20个交易日按流通市值分档的推荐票回验统计："
    "样本数 n、命中率 hit_rate（所属题材次日兑现占比）、平均次日涨跌幅 avg_pct、涨停率 limit_up_rate。"
    "请判断下一交易日小/中/大盘推荐票的排序权重，输出 JSON："
    '{"weights":{"small":1.0,"mid":1.0,"large":1.0},"reason":"一句话理由"}。' 
    "权重范围 0.5–1.5，1.0 表示不调；样本不足（n<10）的档位保持 1.0；没有明确优势就不调。只输出 JSON。"
)


def band_of(mv: Any) -> Optional[str]:
    try:
        v = float(mv)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    if v < 50:
        return "small"
    if v < 200:
        return "mid"
    return "large"


def _read_ledger() -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for fn in sorted(glob.glob(LEDGER_GLOB)):
        try:
            for line in io.open(fn, encoding="utf-8"):
                if line.strip():
                    docs.append(json.loads(line))
        except Exception:  # noqa: BLE001
            continue
    return docs


def compute_bands(days: int = 20) -> Dict[str, Any]:
    docs = _read_ledger()
    verified = [d for d in docs if isinstance(d.get("verify"), dict) and d["verify"].get("verdicts")]
    verified.sort(key=lambda d: str(d.get("date") or ""))
    verified = verified[-days:]
    agg = {b: {"n": 0, "hit": 0, "pct_sum": 0.0, "pct_n": 0, "zt": 0} for b in BANDS}
    day_rows = []
    for doc in verified:
        mv_by_key: Dict[str, float] = {}
        for rows in (doc.get("model") or {}).values():
            for r in rows or []:
                for s in r.get("stocks") or []:
                    mv = s.get("float_mv")
                    if isinstance(mv, (int, float)):
                        mv_by_key[str(s.get("code") or s.get("name") or "")] = float(mv)
        day_n = 0
        for v in doc["verify"].get("verdicts") or []:
            theme_hit = bool(v.get("hit"))
            for s in v.get("stocks") or []:
                key = str(s.get("code") or s.get("name") or "")
                b = band_of(mv_by_key.get(key))
                if not b:
                    continue
                pct = s.get("pct")
                day_n += 1
                a = agg[b]
                a["n"] += 1
                if theme_hit:
                    a["hit"] += 1
                if isinstance(pct, (int, float)):
                    a["pct_sum"] += float(pct)
                    a["pct_n"] += 1
                if s.get("limit_up"):
                    a["zt"] += 1
        if day_n:
            day_rows.append({"date": doc.get("date"), "n": day_n})
    bands: Dict[str, Any] = {}
    for b in BANDS:
        a = agg[b]
        n = a["n"]
        bands[b] = {
            "label": BAND_LABELS[b],
            "n": n,
            "hit_rate": round(100.0 * a["hit"] / n, 1) if n else None,
            "avg_pct": round(a["pct_sum"] / a["pct_n"], 2) if a["pct_n"] else None,
            "limit_up_rate": round(100.0 * a["zt"] / n, 1) if n else None,
        }
    total_n = sum(bands[b]["n"] for b in BANDS)
    out = {
        "computed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "window_days": days,
        "verified_days": len(verified),
        "days_with_samples": day_rows,
        "total_n": total_n,
        "bands": bands,
        "note": "命中率=推荐票所属题材次日兑现占比；涨停率=推荐票自身次日涨停占比；缺涨跌幅不计入均值",
    }
    BANDS_PATH.parent.mkdir(parents=True, exist_ok=True)
    BANDS_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def load_weights() -> Dict[str, float]:
    try:
        doc = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
        w = doc.get("weights") or {}
        out = {}
        for b in BANDS:
            v = float(w.get(b, 1.0))
            out[b] = min(1.5, max(0.5, v))
        return out
    except Exception:  # noqa: BLE001
        return dict(DEFAULT_WEIGHTS)


def _call_model(stats: Dict[str, Any], conf: Dict[str, Any], timeout: float = 120.0) -> Optional[Dict[str, Any]]:
    key_env = conf.get("api_key_env") or "DASHSCOPE_API_KEY"
    api_key = os.environ.get(key_env, "").strip()
    if not api_key:
        print("market_cap_loop: no api key, keep weights", flush=True)
        return None
    url = str(conf.get("base_url") or "").rstrip("/") + "/chat/completions"
    body = {
        "model": conf.get("model") or "qwen3.8-flash",
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps(stats.get("bands") or {}, ensure_ascii=False)},
        ],
        "temperature": 0.1,
        "max_tokens": 600,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", "replace"))
        text = str(doc["choices"][0]["message"]["content"])
    except Exception as exc:  # noqa: BLE001
        print(f"market_cap_loop: model failed {exc}", flush=True)
        return None
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except Exception:  # noqa: BLE001
            return None


def run_day(day: str, conf: Optional[Dict[str, Any]] = None, use_model: bool = True) -> Dict[str, Any]:
    stats = compute_bands(20)
    prev = load_weights()
    weights = dict(prev)
    reason = "样本不足或未启用模型，保持现有权重"
    model_used = False
    if use_model and stats.get("total_n", 0) >= 10 and conf is not None:
        parsed = _call_model(stats, conf)
        if isinstance(parsed, dict) and isinstance(parsed.get("weights"), dict):
            raw = parsed["weights"]
            for b in BANDS:
                try:
                    weights[b] = min(1.5, max(0.5, float(raw.get(b, weights[b]))))
                except (TypeError, ValueError):
                    pass
            reason = str(parsed.get("reason") or "").strip()[:300] or "模型未给理由"
            model_used = True
    old = None
    try:
        old = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    version = int((old or {}).get("version") or 0) + 1
    doc = {
        "version": version,
        "effective_from": day,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "weights": weights,
        "previous_weights": prev,
        "reason": reason,
        "model_used": model_used,
        "sample_n": stats.get("total_n", 0),
        "history": ((old or {}).get("history") or []) + [{
            "version": version, "effective_from": day, "weights": weights,
            "previous_weights": prev, "reason": reason, "model_used": model_used,
            "sample_n": stats.get("total_n", 0),
        }],
    }
    doc["history"] = doc["history"][-30:]
    WEIGHTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    WEIGHTS_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"market_cap_loop: n={stats.get('total_n', 0)} weights={weights} model={model_used}", flush=True)
    return doc


def sort_stocks(rows: List[Dict[str, Any]], weights: Optional[Dict[str, float]] = None) -> None:
    """按市值档权重稳定排序每行 stocks，并写入 band / band_weight。"""
    w = weights or load_weights()
    for r in rows or []:
        stocks = r.get("stocks") or []
        for s in stocks:
            b = band_of(s.get("float_mv"))
            s["band"] = b
            s["band_weight"] = w.get(b, 1.0) if b else 1.0
        stocks.sort(key=lambda s: s.get("band_weight") or 1.0, reverse=True)
