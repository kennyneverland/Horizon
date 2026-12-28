# -*- coding: utf-8 -*-
"""昨日观点回验：代码给事实，模型只写“昨日条件—今日结论”的对照句。

为什么不让代码硬写：昨日 signal 是模型写的自然语言，常见“若无法晋级 3 板，
则需警惕板块退潮风险”这类否定/风险句；正则只能覆盖少数正向模板，容易把
“未晋级”误判成条件未成立。这里把昨日原句与今日已落盘事实交给模型，让它
逐条核对条件是否触发、结论是否出现；数字与股票名仍由代码校验，失败回退
页面原有确定性文案，不阻断出报。
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


REVIEW_PROMPT = """你是 A 股晚报的「昨日观点回验」助手。你只做一件事：拿今天的事实，逐条核对昨晚自己写下的条件和结论，指出差别，供后续校正观点。

输入 JSON：
- checked_on：今天日期；source_date：昨日日期。
- items：昨日推荐题材，每条含 theme、bucket、signal（昨日晚报原句）、stocks（推荐成员名）、stock_today（成员今日涨跌幅 pct、是否涨停 limit_up、当日连板数 boards、成交额 amount_wan 万元、量比 vol_ratio；limit_up 为 null 表示当日没取到涨停事实，pct 为空且带 pct_note 表示取数失败（已重试））、theme_today（题材今日涨停家数、板块涨幅、主力净额、是否进主线追踪、代码按推荐兑现口径记的依据）。
- signal 是自然语言，常见结构是「若 A，则 B」：A 是昨日条件，B 是昨日结论（可能是看多结论，也可能是风险提示，如「需警惕板块退潮风险」）。

逐条输出：
- theme：必须与输入完全一致。
- condition_status：triggered（条件 A 今日发生）／not_triggered（条件 A 今日未发生）／unknown（无法核对）。
- conclusion_status：occurred（结论 B 今日出现）／not_occurred（结论 B 今日未出现）／unknown（无法核对）。
- review：一句话，60 字以内，必须同时点明昨日条件今日是否触发、昨日结论今日是否出现，并带上关键事实（个股涨跌/是否涨停/连板、题材涨停家数/板块涨幅/主力净额，按需引用）。

规则：
1. 注意否定与风险句。例：「兆威机电若无法晋级3板，则需警惕板块退潮风险」中，条件 A 是「无法晋级3板」；今天未晋级3板＝条件已触发（triggered），不是条件未成立。结论 B 是「板块退潮风险」；今天板块未退潮＝结论未出现（not_occurred）。
2. 不要把「题材兑现/推荐成员涨停」直接当成昨日条件成立；也不要把风险条件触发说成看多条件落空。
3. 只能使用输入里的事实和数字，不得编造、四舍五入或新增股票名、百分比、家数、金额；输入没有的数据写 unknown，并在 review 写「今日数据暂无法核对」；个股行情带「取数失败（已重试）」或 limit_up 为 null 时，写「个股行情取数失败（已重试）」，不许拿涨幅或题材涨停家数反推它涨停没涨停。
4. 若 signal 不是「若…则…」结构，condition_status 填 unknown，按 signal 表达的核心预期判断 conclusion_status；无法判断就填 unknown。
5. review 不要用「条件未成立」来指代风险条件已触发；不要写交易指令。
6. 每条输入对应一条输出，不要漏、不要多、不要改题材名。
7. review 必须写明昨日结论的方向词：「偏多」「偏空」或「中性」（风险提示类结论写「偏空」）。方向词与 conclusion_status 必须一致：判 occurred 就写该方向今日兑现，判 not_occurred 就写该方向今日未兑现；conclusion_status 为 unknown 时可写「中性」。不许写「不完全同意」「部分认可」这类没有方向词的结论句。
8. theme_today.net_yi 为 null 表示当日主力净额未取到：review 提及主力净额时写「主力净额 —」，不得留空、不得编造，也不因此把整条判 unknown。

只输出 JSON，不要解释、不要代码块：
{"reviews":[{"theme":"...","condition_status":"triggered","conclusion_status":"not_occurred","review":"..."}]}"""


DIRECTION_WORDS = ("偏多", "偏空", "中性")
_DONE_WORDS = ("已兑现", "兑现了", "兑现", "已出现", "出现", "已落地", "落地")
_UNDONE_WORDS = ("未兑现", "未出现", "未落地", "落空")


def _direction_conflict(text: str, conclusion: str) -> str:
    """回检结论句必须带方向词，且方向词与结论判定一致（12-18 审计第 1 条）。"""
    if conclusion == "unknown":
        return ""
    hits = [w for w in DIRECTION_WORDS if w in text]
    if not hits:
        return "review 缺方向词（偏多／偏空／中性）"
    word = hits[0]
    if word == "中性":
        return ""
    if conclusion == "occurred" and any(w in text for w in _UNDONE_WORDS):
        return f"结论判 occurred，方向词「{word}」却写成未兑现"
    stripped = text
    for w in _UNDONE_WORDS:
        stripped = stripped.replace(w, "")
    if conclusion == "not_occurred" and any(w in stripped for w in _DONE_WORDS):
        return f"结论判 not_occurred，方向词「{word}」却写成已兑现"
    return ""


CONDITION_STATES = {"triggered", "not_triggered", "unknown"}
CONCLUSION_STATES = {"occurred", "not_occurred", "unknown"}
MAX_REVIEW_CHARS = 160
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _num_norm(raw: Any) -> str:
    s = str(raw).strip()
    try:
        f = float(s)
        if f.is_integer():
            return str(int(f))
        return format(f, ".10g")
    except (TypeError, ValueError):
        return s


def _numbers_in(value: Any) -> set:
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float)):
        return {_num_norm(value)}
    if isinstance(value, str):
        return {_num_norm(x) for x in _NUM_RE.findall(value)}
    if isinstance(value, dict):
        out: set = set()
        for k, v in value.items():
            out |= _numbers_in(k)
            out |= _numbers_in(v)
        return out
    if isinstance(value, (list, tuple)):
        out = set()
        for v in value:
            out |= _numbers_in(v)
        return out
    return set()


def _number_set(value: Any) -> set:
    out = set()
    for tok in _numbers_in(value):
        out.add(tok)
        try:
            out.add(_num_norm(abs(float(tok))))
        except (TypeError, ValueError):
            pass
    return out


def build_input(payload: Dict[str, Any], prior_result: Dict[str, Any]) -> Dict[str, Any]:
    """只送昨日原句与今日已落盘事实，不送旧的条件判定，避免锚定错误。"""
    checked_on = _text(prior_result.get("checked_on") or payload.get("date"))
    source_date = _text(prior_result.get("source_date"))
    items: List[Dict[str, Any]] = []
    for v in prior_result.get("items") or []:
        if not isinstance(v, dict):
            continue
        if v.get("status") not in ("hit", "miss"):
            continue
        signal = _text(v.get("signal"))
        theme = _text(v.get("theme"))
        if not signal or not theme:
            continue
        stock_today = v.get("stock_today")
        if not isinstance(stock_today, list):
            # 2026-12-18 审计 P1-3/P1-19：老台账没有行情字段时一律留 null，
            # 不再拿 member_ups 推断涨停——没取到就是没取到，交给模型写无法核对。
            stock_today = [
                {
                    "name": _text(s.get("name")),
                    "pct": s.get("pct"),
                    "boards": None,
                    "limit_up": None,
                    "amount_wan": None,
                    "vol_ratio": None,
                }
                for s in (v.get("stock_pct") or [])
                if isinstance(s, dict) and _text(s.get("name"))
            ]
        theme_today = v.get("theme_today")
        if not isinstance(theme_today, dict):
            theme_today = {
                "zt_count": v.get("theme_zt_count"),
                "zt_names": list(v.get("theme_zt_names") or [])[:5],
                "sector_pct": v.get("sector_pct"),
                "net_yi": v.get("theme_net"),
                "in_mainline": bool(v.get("in_mainline")),
                "code_why": _text(v.get("why")),
            }
        items.append(
            {
                "theme": theme,
                "bucket": _text(v.get("bucket")),
                "signal": signal,
                "stocks": [
                    _text(s.get("name"))
                    for s in (v.get("stocks") or [])
                    if isinstance(s, dict) and _text(s.get("name"))
                ],
                "stock_today": stock_today,
                "theme_today": theme_today,
            }
        )
    return {"checked_on": checked_on, "source_date": source_date, "items": items}


def _call_model(
    input_doc: Dict[str, Any], conf: Dict[str, Any], timeout: float
) -> Tuple[Optional[str], str]:
    key_env = conf.get("api_key_env") or "DASHSCOPE_API_KEY"
    api_key = os.environ.get(key_env, "").strip()
    if not api_key:
        return None, f"没有 {key_env}"
    url = str(conf.get("base_url") or "").rstrip("/") + "/chat/completions"
    body = {
        "model": conf.get("model") or "qwen3.8-flash",
        "messages": [
            {"role": "system", "content": REVIEW_PROMPT},
            {"role": "user", "content": json.dumps(input_doc, ensure_ascii=False)},
        ],
        "temperature": 0.1,
        "max_tokens": 2000,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }

    def _post(b: Dict[str, Any]) -> Dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(b, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))

    try:
        try:
            doc = _post(body)
        except urllib.error.HTTPError as exc:
            if exc.code != 400:
                raise
            print("prior review: 端点拒收 response_format，去掉重试", file=sys.stderr)
            body.pop("response_format", None)
            body.pop("enable_thinking", None)
            doc = _post(body)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, str(exc)
    try:
        return str(doc["choices"][0]["message"]["content"]), ""
    except (KeyError, IndexError, TypeError):
        return None, "返回结构异常"


def _parse_json(text: str) -> Optional[Dict[str, Any]]:
    raw = _text(text)
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        doc = json.loads(raw[start : end + 1])
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def _clean_review(text: Any) -> str:
    return _text(text).rstrip("。；;，,").strip()


def _validate(
    item: Dict[str, Any], review: Dict[str, Any], allowed_nums: set
) -> Tuple[Optional[Dict[str, Any]], str]:
    theme = _text(review.get("theme"))
    if theme != _text(item.get("theme")):
        return None, "题材名与输入不一致"
    condition = _text(review.get("condition_status"))
    conclusion = _text(review.get("conclusion_status"))
    if condition not in CONDITION_STATES:
        return None, f"condition_status 非法：{condition or '空'}"
    if conclusion not in CONCLUSION_STATES:
        return None, f"conclusion_status 非法：{conclusion or '空'}"
    text = _clean_review(review.get("review"))
    if not text:
        return None, "review 为空"
    if len(text) > MAX_REVIEW_CHARS:
        return None, f"review 过长（{len(text)} 字）"
    unknown = [tok for tok in _numbers_in(text) if _num_norm(tok) not in allowed_nums]
    if unknown:
        return None, "数字不在输入中：" + "、".join(sorted(unknown))
    if condition == "triggered" and any(
        phrase in text for phrase in ("条件未成立", "条件不成立", "未触发条件", "未触发晋级条件", "未达晋级条件")
    ):
        return None, "条件已触发却写成条件未成立"
    bad_dir = _direction_conflict(text, conclusion)
    if bad_dir:
        return None, bad_dir
    return {
        "theme": theme,
        "condition_status": condition,
        "conclusion_status": conclusion,
        "review": text,
        "source": "model",
    }, ""


def _save(out_dir: Any, checked_on: str, result: Dict[str, Any]) -> None:
    if not out_dir or not checked_on:
        return
    try:
        folder = Path(out_dir)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{checked_on}.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"prior review: 落盘失败 {exc}", file=sys.stderr)


def review_prior_result(
    payload: Dict[str, Any],
    prior_result: Dict[str, Any],
    *,
    conf: Optional[Dict[str, Any]] = None,
    out_dir: Any = None,
    timeout: float = 90.0,
) -> Dict[str, Any]:
    """逐条生成昨日条件—结论回验；模型失败或校验不过时不挂 ai_review，页面走旧文案。"""
    input_doc = build_input(payload, prior_result)
    checked_on = _text(input_doc.get("checked_on"))
    result: Dict[str, Any] = {
        "checked_on": checked_on,
        "source_date": _text(input_doc.get("source_date")),
        "model": (conf or {}).get("model") or "qwen3.8-flash",
        "status": "skipped",
        "reviews": [],
        "rejected": [],
        "errors": [],
        # 当天送给模型的原句与事实快照：两周后复盘可直接逐条复核，不必只靠联表。
        "input": input_doc,
    }
    items = input_doc.get("items") or []
    if not items:
        result["status"] = "no_items"
        prior_result["ai_review"] = result
        _save(out_dir, checked_on, result)
        return result
    raw, err = _call_model(input_doc, conf or {}, timeout)
    if not raw:
        result["status"] = "failed"
        result["errors"].append(err or "模型未返回")
        print(f"prior review: {err or '模型未返回'}，回退旧文案", file=sys.stderr)
        prior_result["ai_review"] = result
        _save(out_dir, checked_on, result)
        return result
    parsed = _parse_json(raw)
    rows = parsed.get("reviews") if isinstance(parsed, dict) else None
    if not isinstance(rows, list):
        result["status"] = "invalid"
        result["errors"].append("模型输出不是 reviews 数组")
        print("prior review: 模型输出结构异常，回退旧文案", file=sys.stderr)
        prior_result["ai_review"] = result
        _save(out_dir, checked_on, result)
        return result

    by_theme: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        theme = _text(row.get("theme"))
        if theme and theme not in by_theme:
            by_theme[theme] = row
    global_nums = _number_set(
        [input_doc.get("checked_on"), input_doc.get("source_date")]
    )
    valid_themes = set()
    for item in items:
        theme = _text(item.get("theme"))
        valid_themes.add(theme)
        review = by_theme.get(theme)
        if not review:
            result["rejected"].append({"theme": theme, "reason": "模型未返回该题材"})
            continue
        allowed = global_nums | _number_set(item)
        clean, reason = _validate(item, review, allowed)
        if not clean:
            result["rejected"].append({"theme": theme, "reason": reason})
            continue
        result["reviews"].append(clean)
        # 写回原条目；items 与 miss/hit 指向同一批 verdict 对象。
        for v in prior_result.get("items") or []:
            if isinstance(v, dict) and _text(v.get("theme")) == theme:
                v["ai_review"] = clean
    for theme in by_theme:
        if theme not in valid_themes:
            result["rejected"].append({"theme": theme, "reason": "不在本期输入题材中"})
    result["status"] = "ok" if result["reviews"] else "rejected"
    if result["rejected"]:
        print(
            f"prior review: 采用 {len(result['reviews'])} 条，拒绝 {len(result['rejected'])} 条",
            file=sys.stderr,
        )
    prior_result["ai_review"] = result
    _save(out_dir, checked_on, result)
    return result
