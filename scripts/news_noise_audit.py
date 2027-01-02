# -*- coding: utf-8 -*-
"""早报入报新闻的噪声每日审计：只落盘 + 告警 + 归因草稿，不改筛选、不进版面。

为什么做：12-18 与 12-21～24 两次内容复核发现，早报入报条目里仍有约 12% 的「噪声」
（不该进早报的条目），集中在评论/观点、海外低传导、泛工具发布、海外招聘、香港本地
金融、券商评级复述、ST/保壳等类别。人工逐条抽检只能偶尔做，做成每天跑的脚本，
噪声率才有连续基线；但脚本只做「记录与告警」，不自动改 rubric、不自动改阈值、
不自动下线任何新闻——任何筛选改动都要经用户确认后在下一期验证。

口径（沿用 12-18 三档，与 data/news_audit/2026-12-31.json 一致）：
  保留 = 核心信息或有清晰 A 股/产业传导；
  可留 = 一般但可接受、传导偏弱；
  噪声 = 不应进早报。

每日流程（接在早报 workflow 落盘 data/morning_history 之后）：
  1. 读 data/morning_history/<date>.json 的入报清单（标题、板块、分数、题材），
     按 id 或标题从 data/news_pool/<date>.json 关联摘要（截断 180 字）；
  2. 分批（≤12 条/批）调用模型逐条判三档，输出 JSON；截断/解析失败对半拆批重试到
     单条，网络/HTTP 异常不拆批、记错误继续（LESSONS 第七十七条）；未判条目留空、
     单列「未判」，不补 0、不猜；
  3. 汇总 counts 与噪声率（分母＝已判条数），落盘 data/news_audit/<date>.json；
  4. 告警：单日噪声 ≥5 条，或最近 5 个交易日噪声率均值 >12.6%（12-21～24 基线）
     时标红（日志 [RED] + ::warning::，不阻断出报）；5 日窗口按交易日历过滤，休市日
     档案不进窗口（LESSONS 第八十条）；
  5. 归因草稿：把当日噪声条目交给模型归类并给 1–3 条「只改 rubric 措辞/示例」的
     最小改动建议，只落盘、不自动上线；
  6. 已有非模型底稿（judged_by 不以 model 开头，如 12-31 人工补算那份）默认不覆盖。

校准（人工底稿回放，待有 DASHSCOPE_API_KEY 的环境执行一次）：
  python scripts/news_noise_audit.py --calibrate
  底稿：docs/AUDIT_2026-12-18_news_filter_content.md 第三节 33 条（保留 21/可留 6/噪声 6）
  与 data/review/news_content_audit_1221_1224.json 95 条（保留 76/可留 7/噪声 12）。
  结果写 data/news_audit/calibration.json，一致率只作基线记录，不设硬门槛。
  每日跑时带 --auto-calibrate：calibration.json 不存在才先跑一次，存在则跳过。

用法：
  python scripts/news_noise_audit.py --date 2027-01-04
  python scripts/news_noise_audit.py --calibrate
  python scripts/news_noise_audit.py --date 2027-01-04 --auto-calibrate
  python scripts/news_noise_audit.py --date 2026-12-31 --force   # 覆盖已有底稿（慎用）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.processing import market_calendar  # noqa: E402

CST = timezone(timedelta(hours=8))

BATCH_SIZE = 12          # ≤12 条/批（LESSONS 第七十七条）
MAX_TOKENS = 4096        # 12 条 × 约 60 token，留足余量
TIMEOUT_SEC = 90.0
SINGLE_ALERT = 5         # 单日噪声 ≥5 条标红
ROLLING_DAYS = 5         # 最近 5 个交易日的噪声率均值
BASELINE_PCT = 12.6      # 12-21～24 基线（12/95）
EXCERPT_LIMIT = 180
VERDICTS = ("保留", "可留", "噪声")

RUBRIC = (
    "12-18 审计三档：保留=核心信息或有清晰 A 股/产业传导；"
    "可留=一般但可接受、传导偏弱；噪声=不应进早报"
)

SECTION_BY_PROFILE = {
    "finance-news": "财经要闻",
    "china-market": "中国股市",
    "tech-news": "其他科技",
    "tech-blog": "其他科技",
    "ai-hardware": "AI硬件",
    "ai-app": "AI应用",
}

JUDGE_PROMPT = """你是 A 股早报的入报内容质量复核员。给每条已经进入早报的新闻判一档，只判断「它值不值得进早报」，不评价它后来涨没涨，也不评价打分高低。

三档口径（2026-12-18 审计口径）：
- 保留：核心信息，或有清晰的 A 股/产业传导（政策、订单、中标、合同、财报、涨价、产能、监管、技术进展等可定价事实）。
- 可留：一般但可接受，传导偏弱（如海外宏观、弱相关公司动态、泛行业观察）。
- 噪声：不应进早报。常见负面清单五类：①组织调整/生活人物（含美国政治人物言论、生育/医美/诊所类消费医疗小公司）；②海外公司招聘/扩编；③泛工具发布/模型发布（无商业硬信息）；④香港本地金融（养老金、收费、零售等非 A 股题材）；⑤券商评级复述（无新基本面事实）。此外：预测民调与评论稿（无增量事实）、海外小公司事件（A 股无传导）、ST/保壳类低价值稿也判噪声。

判定只依据给出的标题与摘要（有则看、无则只看标题），不给未来行情。每条都要给结果：
- verdict：只能是 保留 / 可留 / 噪声 三选一；
- noise_category：verdict=噪声 时给一个不超过 8 字的类别名（如 评论/观点、海外低传导、泛工具发布、海外招聘、香港本地金融、券商评级复述、组织调整/生活人物、ST/保壳），非噪声留空串；
- reason：20 字以内，说明为什么。

只输出 JSON，不要解释、不要代码块，items 必须覆盖输入里的每一条且 i 与输入一致：
{"items":[{"i":1,"verdict":"保留","noise_category":"","reason":"..."}]}"""

ATTR_PROMPT = """你是 A 股早报新闻筛选专项的归因助手。输入是今天被判为「噪声」的入报条目（含 i、板块、标题、模型给的类别与理由）。
请做两件事，只输出 JSON：
1. categories：把噪声条目归入类别，每类给 name（不超过 8 字）和 items（属于该类的 i 列表，i 只能来自输入）；类别优先用这五类：组织调整/生活人物、海外招聘、泛工具发布、香港本地金融、券商评级复述；都不像时自拟短名（如 评论/观点、海外低传导、ST/保壳）。
2. suggestions：1–3 条最小改动建议，只能改 rubric 措辞或示例（说明改哪个板块的 analysis.md、补什么例子或收紧哪句话），不要建议关键词黑名单，不要建议改阈值，不要建议改代码；每条 40 字以内。

只输出 JSON，不要解释、不要代码块：
{"categories":[{"name":"...","items":[1,2]}],"suggestions":["..."]}"""


class ModelCallError(RuntimeError):
    """模型调用失败（无 key、网络/HTTP 异常、返回结构异常）。"""


# ── 基础读写 ────────────────────────────────────────────────────

def _now_cst() -> datetime:
    return datetime.now(CST)


def _today_cst() -> str:
    return _now_cst().strftime("%Y-%m-%d")


def _now_str() -> str:
    return _now_cst().strftime("%Y-%m-%d %H:%M:%S")


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _loads_json(text: str) -> Any:
    """容忍代码块包裹与前后杂字，只取第一个完整 JSON 对象；截断返回 {}。"""
    t = str(text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    start = t.find("{")
    if start < 0:
        return {}
    try:
        obj, _ = json.JSONDecoder().raw_decode(t[start:])
        return obj
    except ValueError:
        end = t.rfind("}")
        if end > start:
            try:
                return json.loads(t[start : end + 1])
            except ValueError:
                return {}
        return {}


def _ai_conf(root: Path) -> Dict[str, Any]:
    for name in ("config.github.json", "config.json"):
        doc = _read_json(Path(root) / "data" / name) or {}
        ai = doc.get("ai")
        if isinstance(ai, dict) and ai.get("base_url"):
            return ai
    return {}


def _chunks(seq: Sequence[Any], size: int) -> List[List[Any]]:
    size = max(1, int(size))
    return [list(seq[i : i + size]) for i in range(0, len(seq), size)]


# ── 样本 ────────────────────────────────────────────────────────

def _clean_excerpt(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:EXCERPT_LIMIT]


def load_pool_index(root: Path, date: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """data/news_pool/<date>.json -> (by_id, by_title) 摘要索引；没有就空表。"""
    doc = _read_json(Path(root) / "data" / "news_pool" / f"{date}.json") or {}
    by_id: Dict[str, str] = {}
    by_title: Dict[str, str] = {}
    for it in doc.get("items") or []:
        if not isinstance(it, dict):
            continue
        ex = _clean_excerpt(it.get("excerpt"))
        if not ex:
            continue
        if it.get("id"):
            by_id[str(it["id"])] = ex
        if it.get("title"):
            by_title[str(it["title"]).strip()] = ex
    return by_id, by_title


def collect_sample(
    history_doc: Dict[str, Any],
    pool_index: Optional[Tuple[Dict[str, str], Dict[str, str]]] = None,
) -> List[Dict[str, Any]]:
    """morning_history 入报清单 -> 审计样本（i 从 1 连续，板块给中文名）。"""
    by_id, by_title = pool_index or ({}, {})
    rows: List[Dict[str, Any]] = []
    for it in history_doc.get("items") or []:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        profile = str(it.get("profile") or "")
        excerpt = by_id.get(str(it.get("id") or "")) or by_title.get(title) or ""
        themes = [
            str(t.get("name"))
            for t in (it.get("themes") or [])
            if isinstance(t, dict) and t.get("name")
        ]
        rows.append(
            {
                "i": len(rows) + 1,
                "profile": profile,
                "section": SECTION_BY_PROFILE.get(profile, profile),
                "score": it.get("score"),
                "title": title,
                "themes": themes,
                "excerpt": excerpt,
            }
        )
    return rows


def build_judge_payload(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    rows = []
    for it in items:
        row: Dict[str, Any] = {
            "i": it["i"],
            "section": it.get("section") or "",
            "score": it.get("score"),
            "title": it["title"],
        }
        themes = it.get("themes")
        if themes:
            row["themes"] = themes if isinstance(themes, list) else [themes]
        if it.get("excerpt"):
            row["excerpt"] = it["excerpt"]
        rows.append(row)
    return {"items": rows}


def parse_batch_json(text: str) -> Optional[List[Dict[str, Any]]]:
    """模型输出 -> [{"i","verdict","noise_category","reason"}]；结构不对返回 None。"""
    doc = _loads_json(text)
    if not isinstance(doc, dict):
        return None
    rows = doc.get("items")
    if not isinstance(rows, list):
        return None
    out: List[Dict[str, Any]] = []
    seen = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        try:
            i = int(r.get("i"))
        except (TypeError, ValueError):
            continue
        if i in seen:
            continue
        verdict = str(r.get("verdict") or "").strip()
        if verdict not in VERDICTS:
            continue
        cat = str(r.get("noise_category") or "").strip()[:12]
        if verdict == "噪声":
            cat = cat or "未分类"
        else:
            cat = ""
        out.append(
            {
                "i": i,
                "verdict": verdict,
                "noise_category": cat,
                "reason": str(r.get("reason") or "").strip()[:60],
            }
        )
        seen.add(i)
    return out


# ── 模型调用与分批判定 ──────────────────────────────────────────

def call_chat(
    system: str,
    user: Dict[str, Any],
    conf: Dict[str, Any],
    *,
    timeout: float = TIMEOUT_SEC,
) -> Tuple[str, str]:
    """调 OpenAI 兼容接口，返回 (content, finish_reason)；失败抛 ModelCallError。"""
    key_env = str(conf.get("api_key_env") or "DASHSCOPE_API_KEY")
    api_key = (os.environ.get(key_env) or "").strip()
    if not api_key:
        raise ModelCallError("缺少环境变量 %s" % key_env)
    base = str(conf.get("base_url") or "").rstrip("/")
    if not base:
        raise ModelCallError("未配置 ai.base_url")
    url = base + "/chat/completions"
    body: Dict[str, Any] = {
        "model": conf.get("model") or "qwen3.8-flash",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        ],
        "temperature": 0.1,
        "max_tokens": MAX_TOKENS,
        "enable_thinking": False,
        "response_format": {"type": "json_object"},
    }

    def _post(b: Dict[str, Any]) -> Dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(b, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + api_key,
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
            # 端点拒收 response_format/enable_thinking 时去掉重试一次
            body.pop("response_format", None)
            body.pop("enable_thinking", None)
            doc = _post(body)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ModelCallError(str(exc)[:160])
    try:
        choice = doc["choices"][0]
        return str(choice["message"]["content"]), str(choice.get("finish_reason") or "")
    except (KeyError, IndexError, TypeError):
        raise ModelCallError("返回结构异常")


def _judge_batch(
    items: Sequence[Dict[str, Any]],
    call_fn: Callable[[str, Dict[str, Any]], Tuple[str, str]],
    errors: Dict[int, str],
) -> Dict[int, Dict[str, Any]]:
    """判定一批；截断/解析失败对半拆批到单条，网络异常不拆批只记错误。"""
    if not items:
        return {}
    ids = {it["i"] for it in items}
    try:
        text, finish = call_fn(JUDGE_PROMPT, build_judge_payload(items))
    except ModelCallError as exc:
        for it in items:
            errors[it["i"]] = "调用失败：%s" % exc
        return {}
    parsed = None if finish == "length" else parse_batch_json(text)
    got: Dict[int, Dict[str, Any]] = {}
    if parsed:
        for r in parsed:
            if r["i"] in ids and r["i"] not in got:
                got[r["i"]] = r
    missing = [it for it in items if it["i"] not in got]
    if not missing:
        return got
    if len(items) == 1:
        errors[items[0]["i"]] = (
            "输出截断或解析失败" if (finish == "length" or parsed is None) else "模型未返回该条"
        )
        return got
    # 整批没解出可用条目（截断/解析失败）→ 对半拆批；只是漏条 → 只对缺失条目拆批重试
    retry = list(items) if not got else missing
    mid = len(retry) // 2
    got.update(_judge_batch(retry[:mid], call_fn, errors))
    got.update(_judge_batch(retry[mid:], call_fn, errors))
    return got


def judge_sample(
    sample: Sequence[Dict[str, Any]],
    call_fn: Callable[[str, Dict[str, Any]], Tuple[str, str]],
    *,
    batch_size: int = BATCH_SIZE,
) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, str]]:
    results: Dict[int, Dict[str, Any]] = {}
    errors: Dict[int, str] = {}
    for chunk in _chunks(sample, batch_size):
        results.update(_judge_batch(chunk, call_fn, errors))
    return results, errors


# ── 汇总 / 告警 / 归因 ──────────────────────────────────────────

def build_items(
    sample: Sequence[Dict[str, Any]],
    results: Dict[int, Dict[str, Any]],
    errors: Dict[int, str],
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    counts = {"保留": 0, "可留": 0, "噪声": 0, "未判": 0}
    items: List[Dict[str, Any]] = []
    for it in sample:
        r = results.get(it["i"]) or {}
        verdict = r.get("verdict") or ""
        if verdict not in VERDICTS:
            verdict = ""
            counts["未判"] += 1
            reason = str(errors.get(it["i"]) or "模型未返回该条")[:60]
            cat = ""
        else:
            counts[verdict] += 1
            reason = str(r.get("reason") or "")[:60]
            cat = str(r.get("noise_category") or "") if verdict == "噪声" else ""
            if verdict == "噪声" and not cat:
                cat = "未分类"
        items.append(
            {
                "i": it["i"],
                "profile": it["profile"],
                "section": it["section"],
                "score": it["score"],
                "title": it["title"],
                "themes": it["themes"],
                "verdict": verdict,
                "noise_category": cat,
                "reason": reason,
            }
        )
    return items, counts


def _read_rate(path: Path) -> Optional[float]:
    doc = _read_json(path) or {}
    rate = doc.get("noise_rate_pct")
    if isinstance(rate, (int, float)):
        return float(rate)
    return None


def rolling_noise_rate(
    audit_dir: Path,
    date: str,
    today_rate: Optional[float],
    *,
    days: int = ROLLING_DAYS,
) -> Tuple[Optional[float], int, List[str]]:
    """最近 days 个交易日的噪声率均值（未舍入）。

    窗口按交易日历过滤（休市日档案不进窗口）；当日用 today_rate（未落盘也能算），
    其余日读 data/news_audit/<d>.json；noise_rate_pct 为空的日不参与均值、仍占窗口名额。
    返回 (均值或 None, 有效天数, 窗口日期列表)。
    """
    audit_dir = Path(audit_dir)
    cands = set()
    if audit_dir.is_dir():
        for p in audit_dir.glob("????-??-??.json"):
            d = p.stem
            if d <= date and market_calendar.is_session(d):
                cands.add(d)
    if market_calendar.is_session(date):
        cands.add(date)
    picked = sorted(cands, reverse=True)[: max(1, int(days))]
    picked = sorted(picked)
    rates: List[float] = []
    for d in picked:
        if d == date and today_rate is not None:
            rate = today_rate
        else:
            rate = _read_rate(audit_dir / f"{d}.json")
        if rate is not None:
            rates.append(rate)
    if not rates:
        return None, 0, picked
    return sum(rates) / len(rates), len(rates), picked


def build_alert(
    counts: Dict[str, int],
    judged: int,
    rolling_raw: Optional[float],
    window: List[str],
    valid_days: int,
) -> Dict[str, Any]:
    reasons: List[str] = []
    if counts["噪声"] >= SINGLE_ALERT:
        reasons.append("单日噪声 %d 条 ≥ %d" % (counts["噪声"], SINGLE_ALERT))
    if rolling_raw is not None and rolling_raw > BASELINE_PCT:
        reasons.append("5 日滚动均值 %.2f%% > %.1f%%" % (rolling_raw, BASELINE_PCT))
    if judged == 0:
        level = "unknown"
    elif reasons:
        level = "red"
    else:
        level = "normal"
    return {
        "level": level,
        "reasons": reasons,
        "single_noise": counts["噪声"],
        "single_threshold": SINGLE_ALERT,
        "rolling5_rate_pct": (round(rolling_raw, 2) if rolling_raw is not None else None),
        "rolling5_days": window,
        "rolling5_valid_days": valid_days,
        "rolling5_threshold_pct": BASELINE_PCT,
        "baseline_pct": BASELINE_PCT,
    }


def build_attribution(
    items: Sequence[Dict[str, Any]],
    call_fn: Callable[[str, Dict[str, Any]], Tuple[str, str]],
    model: str,
) -> Dict[str, Any]:
    """归因草稿：类别聚合（代码）+ 类别归属与最小改动建议（模型）；失败留空不补写。"""
    noise = [it for it in items if it.get("verdict") == "噪声"]
    by_cat: Dict[str, int] = {}
    for it in noise:
        cat = str(it.get("noise_category") or "未分类")
        by_cat[cat] = by_cat.get(cat, 0) + 1
    if not noise:
        return {
            "generated_by": "none",
            "model": model,
            "counts_by_category": {},
            "categories": [],
            "suggestions": [],
            "note": "当日无噪声条目，不生成归因草稿",
        }
    payload = {
        "items": [
            {
                "i": it["i"],
                "section": it["section"],
                "title": it["title"],
                "noise_category": it.get("noise_category") or "",
                "reason": it.get("reason") or "",
            }
            for it in noise
        ]
    }
    try:
        text, finish = call_fn(ATTR_PROMPT, payload)
        doc = _loads_json(text) if finish != "length" else {}
        if not isinstance(doc, dict):
            doc = {}
    except ModelCallError as exc:
        return {
            "generated_by": "unavailable",
            "model": model,
            "counts_by_category": by_cat,
            "categories": [],
            "suggestions": [],
            "error": str(exc)[:120],
            "note": "归因草稿未生成（模型不可用），不补写",
        }
    ids = {it["i"] for it in noise}
    cats: List[Dict[str, Any]] = []
    for c in doc.get("categories") or []:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip()[:12]
        if not name:
            continue
        its: List[int] = []
        for x in c.get("items") or []:
            try:
                xi = int(x)
            except (TypeError, ValueError):
                continue
            if xi in ids and xi not in its:
                its.append(xi)
        cats.append({"name": name, "items": its})
    sugg: List[str] = []
    for s in doc.get("suggestions") or []:
        s = str(s or "").strip()[:80]
        if s and s not in sugg:
            sugg.append(s)
        if len(sugg) >= 3:
            break
    return {
        "generated_by": "model",
        "model": model,
        "counts_by_category": by_cat,
        "categories": cats,
        "suggestions": sugg,
        "note": "归因草稿只落盘，不自动上线；任何 rubric/阈值改动需用户确认后在下一期验证",
    }


# ── 每日审计 ────────────────────────────────────────────────────

def run_day(
    date: str,
    *,
    root: Path = REPO_ROOT,
    audit_dir: Optional[Path] = None,
    conf: Optional[Dict[str, Any]] = None,
    call_fn: Optional[Callable[[str, Dict[str, Any]], Tuple[str, str]]] = None,
    force: bool = False,
    timeout: float = TIMEOUT_SEC,
    log: Callable[[str], None] = print,
) -> Optional[Dict[str, Any]]:
    root = Path(root)
    audit_dir = Path(audit_dir) if audit_dir is not None else root / "data" / "news_audit"
    hist_path = root / "data" / "morning_history" / f"{date}.json"
    if not hist_path.is_file():
        log(f"news audit: {date} 无早报入报清单（data/morning_history/{date}.json），跳过")
        return None
    history = _read_json(hist_path)
    if not history:
        log(f"news audit: {date} 早报入报清单无法解析，跳过")
        return None
    sample = collect_sample(history, load_pool_index(root, date))
    if not sample:
        log(f"news audit: {date} 早报入报 0 条，跳过")
        return None
    target = audit_dir / f"{date}.json"
    if target.is_file() and not force:
        old = _read_json(target) or {}
        jb = str(old.get("judged_by") or "")
        if not jb.startswith("model"):
            log(
                f"news audit: {date} 已有非模型底稿（judged_by={jb[:32]}），不覆盖；如需覆盖加 --force"
            )
            return old
    conf = conf if conf is not None else _ai_conf(root)
    model = str(conf.get("model") or "")
    call = call_fn or (lambda system, user: call_chat(system, user, conf, timeout=timeout))

    results, errors = judge_sample(sample, call)
    items, counts = build_items(sample, results, errors)
    judged = counts["保留"] + counts["可留"] + counts["噪声"]
    noise_rate = round(100.0 * counts["噪声"] / judged, 2) if judged else None
    keep_rate = round(100.0 * counts["保留"] / judged, 2) if judged else None
    maybe_rate = round(100.0 * counts["可留"] / judged, 2) if judged else None

    rolling_raw, valid_days, window = rolling_noise_rate(audit_dir, date, noise_rate)
    alert = build_alert(counts, judged, rolling_raw, window, valid_days)
    attribution = build_attribution(items, call, model)

    if judged == 0:
        judged_by = f"model_unavailable:{model or 'unknown'}（模型未返回任何判定）"
    elif judged < len(sample):
        judged_by = f"model:{model}（{len(sample) - judged} 条未判）"
    else:
        judged_by = f"model:{model}"

    doc: Dict[str, Any] = {
        "date": date,
        "source": f"data/morning_history/{date}.json",
        "sample": {"reported": len(sample), "judged": judged},
        "judged_by": judged_by,
        "rubric": RUBRIC,
        "counts": counts,
        "noise_rate_pct": noise_rate,
        "keep_rate_pct": keep_rate,
        "maybe_rate_pct": maybe_rate,
        "generated_at": _now_str(),
        "model": model,
        "alert": alert,
        "attribution": attribution,
        "items": items,
    }
    audit_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")

    rate_txt = ("%.2f%%" % noise_rate) if noise_rate is not None else "—"
    roll_txt = (
        ("%.2f%%" % alert["rolling5_rate_pct"])
        if alert["rolling5_rate_pct"] is not None
        else "—"
    )
    unjudged_txt = ("，未判 %d 条" % counts["未判"]) if counts["未判"] else ""
    if alert["level"] == "red":
        alert_txt = "标红：" + "；".join(alert["reasons"])
    elif alert["level"] == "unknown":
        alert_txt = "未知（无有效判定）"
    else:
        alert_txt = "正常"
    line = (
        f"news audit: {date} 入报 {len(sample)} 判 {judged}："
        f"保留 {counts['保留']} / 可留 {counts['可留']} / 噪声 {counts['噪声']}{unjudged_txt}，"
        f"噪声率 {rate_txt}（基线 {BASELINE_PCT}%）；"
        f"5 日滚动 {roll_txt}（N={valid_days}）；告警 {alert_txt}"
    )
    if alert["level"] == "red":
        log("[RED] " + line)
        log(f"::warning::news_noise_alert {date} 标红：{'；'.join(alert['reasons'])}")
    else:
        log(line)
    if attribution.get("generated_by") == "model":
        log(
            "news audit: 归因草稿 %d 类 / %d 条建议（只落盘，不自动上线）"
            % (len(attribution.get("categories") or []), len(attribution.get("suggestions") or []))
        )
    return doc


# ── 校准（人工底稿回放）──────────────────────────────────────────

def parse_audit_1218_md(text: str) -> List[Dict[str, Any]]:
    """docs/AUDIT_2026-12-18_news_filter_content.md 第三节表格 -> 33 条底稿。"""
    rows: List[Dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) != 7 or not cells[0].isdigit():
            continue
        verdict = cells[5].replace("*", "").strip()
        if verdict not in VERDICTS:
            continue
        try:
            score: Optional[float] = float(cells[2])
        except ValueError:
            score = None
        rows.append(
            {
                "i": int(cells[0]),
                "section": cells[1],
                "score": score,
                "title": cells[3],
                "themes_text": cells[4],
                "gold": verdict,
                "gold_reason": cells[6],
            }
        )
    return rows


def load_calibration_cases(root: Path) -> List[Dict[str, Any]]:
    """两份人工底稿 -> 统一 case 列表（source 区分）。"""
    root = Path(root)
    cases: List[Dict[str, Any]] = []

    p = root / "data" / "review" / "news_content_audit_1221_1224.json"
    doc = _read_json(p) or {}
    pool_cache: Dict[str, Tuple[Dict[str, str], Dict[str, str]]] = {}
    for it in doc.get("items") or []:
        if not isinstance(it, dict):
            continue
        verdict = str(it.get("verdict") or "").strip()
        if verdict not in VERDICTS:
            continue
        d = str(it.get("date") or "")
        if d not in pool_cache:
            pool_cache[d] = load_pool_index(root, d)
        by_id, by_title = pool_cache[d]
        title = str(it.get("title") or "").strip()
        profile = str(it.get("profile") or "")
        cases.append(
            {
                "source": "1221_1224",
                "date": d,
                "profile": profile,
                "section": SECTION_BY_PROFILE.get(profile, profile),
                "score": it.get("score"),
                "title": title,
                "themes": [
                    str(t.get("name"))
                    for t in (it.get("themes") or [])
                    if isinstance(t, dict) and t.get("name")
                ],
                "excerpt": by_id.get(str(it.get("id") or "")) or by_title.get(title) or "",
                "gold": verdict,
            }
        )

    md_path = root / "docs" / "AUDIT_2026-12-18_news_filter_content.md"
    if md_path.is_file():
        md_text = md_path.read_text(encoding="utf-8")
        by_id, by_title = load_pool_index(root, "2026-12-18")
        for r in parse_audit_1218_md(md_text):
            section = r["section"]
            profile = ""
            for k, v in SECTION_BY_PROFILE.items():
                if v == section:
                    profile = k
                    break
            cases.append(
                {
                    "source": "1218",
                    "date": "2026-12-18",
                    "profile": profile,
                    "section": section,
                    "score": r["score"],
                    "title": r["title"],
                    "themes": [r["themes_text"]] if r["themes_text"] and r["themes_text"] != "—" else [],
                    "excerpt": by_title.get(r["title"].strip(), ""),
                    "gold": r["gold"],
                }
            )
    return cases


def _compare_verdicts(gold: Dict[int, str], pred: Dict[int, str]) -> Dict[str, Any]:
    judged = [i for i in gold if pred.get(i) in VERDICTS]
    if not judged:
        return {
            "agreement3_pct": None,
            "agreement_noise_pct": None,
            "noise_recall_pct": None,
            "noise_precision_pct": None,
            "confusion": {},
        }
    agree3 = sum(1 for i in judged if pred[i] == gold[i])
    g_noise = {i for i in judged if gold[i] == "噪声"}
    p_noise = {i for i in judged if pred[i] == "噪声"}
    tp = len(g_noise & p_noise)
    tn = sum(1 for i in judged if i not in g_noise and i not in p_noise)
    confusion: Dict[str, Dict[str, int]] = {}
    for i in judged:
        confusion.setdefault(gold[i], {})
        confusion[gold[i]][pred[i]] = confusion[gold[i]].get(pred[i], 0) + 1
    return {
        "agreement3_pct": round(100.0 * agree3 / len(judged), 1),
        "agreement_noise_pct": round(100.0 * (tp + tn) / len(judged), 1),
        "noise_recall_pct": (round(100.0 * tp / len(g_noise), 1) if g_noise else None),
        "noise_precision_pct": (round(100.0 * tp / len(p_noise), 1) if p_noise else None),
        "confusion": confusion,
    }


def run_calibration(
    root: Path = REPO_ROOT,
    *,
    conf: Optional[Dict[str, Any]] = None,
    call_fn: Optional[Callable[[str, Dict[str, Any]], Tuple[str, str]]] = None,
    out_path: Optional[Path] = None,
    timeout: float = TIMEOUT_SEC,
    log: Callable[[str], None] = print,
) -> Optional[Dict[str, Any]]:
    root = Path(root)
    out_path = Path(out_path) if out_path is not None else root / "data" / "news_audit" / "calibration.json"
    conf = conf if conf is not None else _ai_conf(root)
    model = str(conf.get("model") or "")
    call = call_fn or (lambda system, user: call_chat(system, user, conf, timeout=timeout))
    cases = load_calibration_cases(root)
    if not cases:
        log("news audit calibration: 未找到人工底稿（12-18 文档表格 / 12-21～24 审计 JSON）")
        return None
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for c in cases:
        groups.setdefault(c["source"], []).append(c)
    sources: List[Dict[str, Any]] = []
    for name, rows in groups.items():
        sample = []
        for n, c in enumerate(rows, 1):
            sample.append(
                {
                    "i": n,
                    "profile": c.get("profile") or "",
                    "section": c.get("section") or "",
                    "score": c.get("score"),
                    "title": c["title"],
                    "themes": c.get("themes") or [],
                    "excerpt": c.get("excerpt") or "",
                }
            )
        results, errors = judge_sample(sample, call)
        gold = {n: rows[n - 1]["gold"] for n in range(1, len(rows) + 1)}
        pred = {i: (results.get(i) or {}).get("verdict") or "" for i in gold}
        stats = _compare_verdicts(gold, pred)
        stats.update(
            {
                "source": name,
                "n": len(gold),
                "judged": sum(1 for v in pred.values() if v in VERDICTS),
                "mismatches": [
                    {
                        "i": i,
                        "date": rows[i - 1].get("date") or "",
                        "title": rows[i - 1]["title"][:80],
                        "gold": gold[i],
                        "pred": pred[i] or "未判",
                        "model_reason": (results.get(i) or {}).get("reason") or errors.get(i, ""),
                    }
                    for i in sorted(gold)
                    if pred[i] != gold[i]
                ],
            }
        )
        sources.append(stats)
    doc = {
        "generated_at": _now_str(),
        "model": model,
        "rubric": RUBRIC,
        "sources": sources,
        "note": "人工底稿：12-18 审计文档第三节 33 条、12-21～24 审计 JSON 95 条；一致率只作基线记录，是否调整 rubric 由用户确认",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    for s in sources:
        log(
            "news audit calibration: %s n=%d 判=%d 三档一致=%s%% 噪声二分类一致=%s%% 噪声召回=%s%% 噪声精确=%s%%"
            % (
                s["source"],
                s["n"],
                s["judged"],
                s["agreement3_pct"],
                s["agreement_noise_pct"],
                s["noise_recall_pct"],
                s["noise_precision_pct"],
            )
        )
    return doc


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="", help="审计日期 YYYY-MM-DD；缺省取北京时间今天")
    ap.add_argument("--root", default="", help="仓库根（测试用）；缺省取脚本所在仓库")
    ap.add_argument("--force", action="store_true", help="覆盖已有非模型底稿（慎用）")
    ap.add_argument("--calibrate", action="store_true", help="只跑人工底稿回放校准")
    ap.add_argument("--auto-calibrate", action="store_true", help="calibration.json 不存在时先跑一次校准")
    ap.add_argument("--timeout", type=float, default=TIMEOUT_SEC)
    args = ap.parse_args(argv)
    root = Path(args.root).resolve() if args.root else REPO_ROOT
    conf = _ai_conf(root)
    if args.calibrate:
        doc = run_calibration(root, conf=conf, timeout=args.timeout)
        return 0 if doc is not None else 1
    if args.auto_calibrate:
        cal = root / "data" / "news_audit" / "calibration.json"
        if not cal.is_file():
            try:
                run_calibration(root, conf=conf, timeout=args.timeout)
            except Exception as exc:  # noqa: BLE001 - 校准失败不挡当日审计
                print(f"news audit: 校准失败 {exc}（不影响当日审计）")
    date = args.date or _today_cst()
    run_day(date, root=root, conf=conf, force=args.force, timeout=args.timeout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
