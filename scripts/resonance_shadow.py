# -*- coding: utf-8 -*-
"""共振边缘带复核观察模式：落盘 data/resonance_shadow/<date>.json。

对象：C 落 0.05~0.10 观察档，或 C>=0.10 但 m 只有 6~7 家。不改阈值、不改档位，
只记录「阈值判否 vs 模型判升级/维持」分歧。落盘失败返回非 0，不静默。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing.ths_members import (  # noqa: E402
    C_RESONANCE, C_WATCH, M_FLOOR, concept_stats, limit_up_code_set, load_members,
)

PROMPT = """你是 A 股共振边缘带复核器。输入是若干未达共振线的概念盘面结构：
concept、C（概念内涨停率）、m（涨停家数）、N（成分股数）、market_total（当日涨停总数）、m_prev（前一日涨停家数）、m_delta、streak_days（连续有涨停天数）。
只根据盘面结构判断这条线明日更可能「升级」还是「维持」，不要引用新闻，不要改阈值。
只输出 JSON：{"items":[{"concept":"...","verdict":"升级|维持","reason":"30字内"}]}"""


# 2026-12-31：43 条一次请求时 max_tokens=1200 被截断（Unterminated string），整批判定作废。
# 改为分批（每批 12 条）+ 单批 max_tokens 2000；单批仍解析失败（截断/JSON 不完整）时
# 对半拆批重试，直到单条，保证截断只影响失败的那条、不拖垮整批。
MODEL_BATCH_SIZE = 12
MODEL_MAX_TOKENS = 2000
MODEL_TIMEOUT_SECONDS = 25.0


def _parse_model_text(text: str) -> Dict[str, Dict[str, str]]:
    parsed = json.loads(text)
    out: Dict[str, Dict[str, str]] = {}
    for it in parsed.get("items") or []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("concept") or "").strip()
        verdict = str(it.get("verdict") or "").strip()
        if name and verdict in ("升级", "维持"):
            out[name] = {"verdict": verdict, "reason": str(it.get("reason") or "").strip()[:80]}
    return out


def _call_batch(batch: List[Dict[str, Any]], key: str, url: str, model: str) -> Dict[str, Dict[str, str]]:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": json.dumps({"items": batch}, ensure_ascii=False)}],
        "temperature": 0.1, "max_tokens": MODEL_MAX_TOKENS, "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    doc = json.loads(urllib.request.urlopen(req, timeout=MODEL_TIMEOUT_SECONDS).read().decode("utf-8", "replace"))
    choice = (doc.get("choices") or [{}])[0]
    if choice.get("finish_reason") == "length":
        raise ValueError("模型输出被 max_tokens 截断（finish_reason=length）")
    text = (choice.get("message") or {}).get("content") or ""
    return _parse_model_text(text)


def _call_with_split(
    batch: List[Dict[str, Any]], key: str, url: str, model: str
) -> Tuple[Dict[str, Dict[str, str]], List[str], bool]:
    """单批调用；输出截断/JSON 解析失败时对半拆批重试。返回 (判定, 错误列表, 是否有成功调用)。"""
    try:
        return _call_batch(batch, key, url, model), [], True
    except ValueError as exc:
        # JSONDecodeError 也是 ValueError：截断/不完整都走拆批，不把整批判成失败。
        if len(batch) > 1:
            mid = len(batch) // 2
            v1, e1, ok1 = _call_with_split(batch[:mid], key, url, model)
            v2, e2, ok2 = _call_with_split(batch[mid:], key, url, model)
            merged = dict(v1)
            merged.update(v2)
            return merged, e1 + e2, ok1 or ok2
        return {}, [f"模型输出无法解析（{batch[0].get('concept')}）：{exc}"], False
    except Exception as exc:  # noqa: BLE001 - 网络/HTTP 失败不拆批，记录错误继续下一批
        return {}, [f"{type(exc).__name__}: {exc}"], False


def _call_model(items: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, str]], Dict[str, Any]]:
    """返回 (按概念归并的判定, 调用元信息)。

    缺 Key 或调用失败时不再静默返回空字典：打印 WARNING，并由落盘记录
    model_called=false，避免把「假维持」混进 10 日观察窗口。
    分批调用：单批失败只影响该批条目，其余批次照常落盘；部分失败记 model_error。
    """
    key = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
    if not key:
        print(
            "resonance_shadow: DASHSCOPE_API_KEY 未配置，模型未调用，按维持记录",
            file=sys.stderr,
        )
        return {}, {"called": False, "error": "DASHSCOPE_API_KEY 未配置"}
    if not items:
        return {}, {"called": False, "error": "无边缘带条目"}
    try:
        conf = json.loads((ROOT / "data" / "config.github.json").read_text(encoding="utf-8"))
        ai = conf.get("ai") or {}
        url = str(ai.get("base_url") or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/") + "/chat/completions"
        model = ai.get("model") or "qwen3.8-flash"
    except Exception as exc:  # noqa: BLE001
        print(f"resonance_shadow: 模型调用失败，按维持记录：{exc}", file=sys.stderr)
        return {}, {"called": False, "error": str(exc)[:200]}
    out: Dict[str, Dict[str, str]] = {}
    errors: List[str] = []
    ok_any = False
    for start in range(0, len(items), MODEL_BATCH_SIZE):
        batch = items[start:start + MODEL_BATCH_SIZE]
        try:
            got, errs, ok = _call_with_split(batch, key, url, model)
        except Exception as exc:  # noqa: BLE001
            got, errs, ok = {}, [f"{type(exc).__name__}: {exc}"], False
        out.update(got)
        errors.extend(errs)
        ok_any = ok_any or ok
    if not ok_any:
        err = "；".join(errors)[:200] if errors else "模型未返回有效判定"
        print(f"resonance_shadow: 模型调用失败，按维持记录：{err}", file=sys.stderr)
        return {}, {"called": False, "error": err}
    if errors:
        err = "；".join(errors)[:200]
        print(f"resonance_shadow: 模型部分批次失败，缺失条目按维持记录：{err}", file=sys.stderr)
        return out, {"called": True, "error": err}
    return out, {"called": True, "error": ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="", help="日期 YYYY-MM-DD，默认最新 zt_pool")
    args = ap.parse_args()
    zt_dir = ROOT / "data" / "zt_pool"
    dates = sorted(p.stem for p in zt_dir.glob("*.json"))
    if not dates:
        print("resonance_shadow: 无 zt_pool", file=sys.stderr)
        return 1
    day = args.date or dates[-1]
    doc = json.loads((zt_dir / f"{day}.json").read_text(encoding="utf-8"))
    codes = limit_up_code_set(doc.get("rows") or [])
    members = load_members()
    prev_day = dates[dates.index(day) - 1] if day in dates and dates.index(day) > 0 else ""
    prev_codes = set()
    if prev_day:
        try:
            pdoc = json.loads((zt_dir / f"{prev_day}.json").read_text(encoding="utf-8"))
            prev_codes = limit_up_code_set(pdoc.get("rows") or [])
        except Exception:
            prev_codes = set()
    items = []
    for concept in sorted((members.get("concepts") or {}).keys()):
        try:
            st = concept_stats(concept, members, codes)
        except Exception:
            continue
        n = int(st.get("member_count") or 0)
        m = int(st.get("matched") or 0)
        c = float(st.get("in_concept_rate") or 0.0)
        if n <= 0:
            continue
        edge = (C_WATCH <= c < C_RESONANCE) or (c >= C_RESONANCE and 6 <= m <= 7)
        if not edge:
            continue
        prev_m = len(prev_codes & {str(x.get("code") or "").strip() for x in ((members.get("concepts") or {}).get(concept) or {}).get("members") or []}) if prev_day else None
        items.append({
            "concept": concept, "C": round(c, 4), "m": m, "N": n,
            "market_total": int(st.get("market_total") or 0),
            "m_prev": prev_m, "m_delta": (m - prev_m) if isinstance(prev_m, int) else None,
        })
    verdicts, model_meta = _call_model(items)
    rows = []
    for it in items:
        hit = verdicts.get(it["concept"])
        if hit:
            v = hit
            row_called = True
        else:
            v = {"verdict": "维持", "reason": "模型未返回或不可用，按维持记录"}
            row_called = False
        rows.append({
            "date": day, "concept": it["concept"], "C": it["C"], "m": it["m"], "N": it["N"],
            "threshold_verdict": "否", "model_verdict": v["verdict"], "model_reason": v["reason"],
            "model_called": row_called,
        })
    out_dir = ROOT / "data" / "resonance_shadow"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{day}.json"
    payload = {
        "date": day,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "model_called": bool(model_meta.get("called")),
        "model_error": str(model_meta.get("error") or ""),
        "items": rows,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(
        f"resonance_shadow: {day} 边缘带 {len(rows)} 条，"
        f"模型调用={'是' if model_meta.get('called') else '否'} -> {out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
