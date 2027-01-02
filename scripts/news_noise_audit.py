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
  6. 已有非模型底稿（judged_by 不以 model 开头，如 12-31 人工补算那份）默认不覆盖；
  7. 日指标（day_metrics）：同一份档案里自动落盘周复核要用的当日指标——板块填充
     （morning_history 入报按 profile 计数）、G/H/T 与两端退化提示、rumor 过线占比、
     tradability 缺失率（应判 china-market）、同题去重（dedup_trace 同/跨板块剔除、
     事件折叠、第二角度触发数）、score 旧规则对照（score >= threshold 对比现过线）；
     只读已落盘文件，不调模型、不改筛选；
  8. 周汇总（--week）：读截至给定日期的最近 5 个交易日档案（无 day_metrics 的旧档案/
     人工底稿从原始落盘文件现算，只读不写回），并读 data/theme_next_day/<date>.json
     的隔日回验分布，写 data/news_audit/weekly_<最后交易日>.json，供每周日 20:00
     复核直接引用，不必手工回填或取数。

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
PROFILE_QUOTAS = {
    "finance-news": 8,
    "china-market": 10,
    "tech-news": 5,
    "ai-hardware": 5,
    "ai-app": 5,
}
FINANCE_MIN = 5           # 财经要闻填充判据 ≥5/8
TRADABILITY_PROFILE = "china-market"   # tradability 应判板块（仅中国股市）
RUMOR_PCT_LIMIT = 5.0     # rumor 过线占比判据 <5%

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
    analysis_index: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """morning_history 入报清单 -> 审计样本（i 从 1 连续，板块给中文名）。

    2027-01-02 审计修复：样本带 ``hot_theme_match``/``hot_boost``（历史档案没有时
    按 id/标题从 ``data/analysis`` 行补齐），供周复核 ⑩-4 与分板块热点统计使用。
    """
    by_id, by_title = pool_index or ({}, {})
    hot_index = analysis_index or {}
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
        hot_match = str(it.get("hot_theme_match") or "").strip()
        hot_boost = _num(it.get("hot_boost")) or 0.0
        hit = hot_index.get(str(it.get("id") or "")) or hot_index.get(title) or {}
        if not hot_match:
            hot_match = str(hit.get("hot_theme_match") or "").strip()
            if not hot_boost:
                hot_boost = _num(hit.get("hot_boost")) or 0.0
        hot_applied = _num(it.get("hot_boost_applied"))
        if hot_applied is None:
            hot_applied = _num(hit.get("hot_boost_applied"))
        recap = it.get("market_recap")
        if recap is None:
            recap = hit.get("market_recap")
        rows.append(
            {
                "i": len(rows) + 1,
                "profile": profile,
                "section": SECTION_BY_PROFILE.get(profile, profile),
                "score": it.get("score"),
                "title": title,
                "themes": themes,
                "excerpt": excerpt,
                "hot_theme_match": hot_match,
                "hot_boost": hot_boost,
                "hot_boost_applied": hot_applied,
                "market_recap": recap if isinstance(recap, bool) else None,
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
                "hot_theme_match": str(it.get("hot_theme_match") or ""),
                "hot_boost": it.get("hot_boost") or 0.0,
                "hot_boost_applied": it.get("hot_boost_applied"),
                "market_recap": it.get("market_recap"),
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


# ── 日指标（周复核输入，只读已落盘文件，不调模型、不改筛选）──────────


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_analysis_rows(root: Path, date: str) -> Optional[List[Dict[str, Any]]]:
    p = Path(root) / "data" / "analysis" / ("%s.jsonl" % date.replace("-", ""))
    if not p.is_file():
        return None
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return None
    rows: List[Dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def collect_day_metrics(
    root: Path,
    date: str,
    history: Optional[Dict[str, Any]] = None,
    audit_items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """当日周复核输入指标：只读已落盘文件（morning_history / analysis / dedup_trace），
    不调模型、不改筛选；文件缺失的项留 None，不补 0。"""
    root = Path(root)
    dm: Dict[str, Any] = {
        "date": date,
        "sources": {},
        "fill": None,
        "gate": None,
        "rumor": None,
        "tradability_missing": None,
        "dedup": None,
        "score_compare": None,
        "by_profile": None,
        "hot": None,
    }
    hist = history
    if hist is None:
        hist = _read_json(root / "data" / "morning_history" / ("%s.json" % date))
    hist_by: Optional[Dict[str, int]] = None
    hist_items: List[Dict[str, Any]] = []
    if isinstance(hist, dict) and isinstance(hist.get("items"), list):
        items = [x for x in hist["items"] if isinstance(x, dict)]
        hist_items = items
        by: Dict[str, int] = {k: 0 for k in PROFILE_QUOTAS}
        for it in items:
            prof = str(it.get("profile") or "unknown")
            by[prof] = by.get(prof, 0) + 1
        hist_by = by
        dm["fill"] = {
            "reported": len(items),
            "by_profile": by,
            "quota": dict(PROFILE_QUOTAS),
            "finance_meet_5_of_8": by.get("finance-news", 0) >= FINANCE_MIN,
        }
        dm["sources"]["morning_history"] = "data/morning_history/%s.json" % date

    rows = _load_analysis_rows(root, date)
    if rows is not None:
        dm["sources"]["analysis"] = "data/analysis/%s.jsonl" % date.replace("-", "")
        gated = [r for r in rows if r.get("gated") is True]
        g = len(gated)
        h_items: List[Dict[str, Any]] = []
        t = 0
        for r in gated:
            sc = _num(r.get("score"))
            if sc is not None and sc >= 8.0:
                h_items.append(
                    {
                        "id": r.get("id"),
                        "title": str(r.get("title") or "")[:80],
                        "profile": r.get("profile"),
                        "score": sc,
                    }
                )
            if r.get("themes"):
                t += 1
        deg = None
        if g >= 3:
            if t == g:
                deg = "T=G"
            elif t == 0:
                deg = "T=0"
        dm["gate"] = {
            "rows": len(rows),
            "G": g,
            "H": len(h_items),
            "T": t,
            "degenerate": deg,
            "h_items": h_items,
        }
        passed = [r for r in rows if r.get("passed") is True]
        rumor = [r for r in passed if str(r.get("evidence") or "").strip().lower() == "rumor"]
        pct = round(100.0 * len(rumor) / len(passed), 2) if passed else None
        dm["rumor"] = {
            "passed": len(passed),
            "rumor": len(rumor),
            "pct": pct,
            "over_5pct": (pct > RUMOR_PCT_LIMIT) if pct is not None else None,
        }
        cm = [r for r in rows if r.get("profile") == TRADABILITY_PROFILE]
        miss = sum(1 for r in cm if r.get("tradability") is None)
        dm["tradability_missing"] = {
            "profile": TRADABILITY_PROFILE,
            "rows": len(cm),
            "missing": miss,
            "pct": round(100.0 * miss / len(cm), 2) if cm else None,
        }
        old: List[Dict[str, Any]] = []
        for r in rows:
            sc = _num(r.get("score"))
            th = _num(r.get("threshold"))
            if sc is not None and th is not None and sc >= th:
                old.append(r)
        old_gated = [r for r in old if r.get("gated") is True]
        old_by: Dict[str, int] = {}
        now_by: Dict[str, int] = {}
        for r in old:
            k = str(r.get("profile") or "unknown")
            old_by[k] = old_by.get(k, 0) + 1
        for r in passed:
            k = str(r.get("profile") or "unknown")
            now_by[k] = now_by.get(k, 0) + 1
        dm["score_compare"] = {
            "old_pass": len(old),
            "now_pass": len(passed),
            "old_pass_but_gated": len(old_gated),
            "old_pass_by_profile": old_by,
            "now_pass_by_profile": now_by,
        }
        # 2027-01-02 建议三/四：分板块漏斗（分析 → 过线 → 去重后 → 入报；附被闸门拦 / 挂题材 / ≥8）
        # 2027-01-02 审计修复：补「去重后」「入报」两环节与分板块噪声率（审计档案 items 现算）。
        id_prof = {str(r.get("id") or ""): str(r.get("profile") or "unknown") for r in rows}
        dropped_by_prof: Dict[str, int] = {}
        dt_early = _read_json(root / "data" / "dedup_trace" / ("%s.json" % date.replace("-", "")))
        if isinstance(dt_early, dict) and isinstance(dt_early.get("passes"), list):
            seen_drop = set()
            for ps in dt_early["passes"]:
                if not isinstance(ps, dict):
                    continue
                if str(ps.get("stage") or "") not in ("topic_dedup", "event_collapse"):
                    continue
                for did in ps.get("dropped_ids") or []:
                    did = str(did)
                    if did in seen_drop:
                        continue
                    seen_drop.add(did)
                    pk = id_prof.get(did)
                    if pk:
                        dropped_by_prof[pk] = dropped_by_prof.get(pk, 0) + 1
        noise_by_prof: Dict[str, Dict[str, int]] = {}
        if isinstance(audit_items, list):
            for it in audit_items:
                if not isinstance(it, dict):
                    continue
                verdict = str(it.get("verdict") or "")
                if verdict not in VERDICTS:
                    continue
                pk = str(it.get("profile") or "unknown")
                nb = noise_by_prof.setdefault(pk, {"judged": 0, "noise": 0})
                nb["judged"] += 1
                if verdict == "噪声":
                    nb["noise"] += 1
        by_prof: Dict[str, Any] = {}
        for r in rows:
            k = str(r.get("profile") or "unknown")
            b = by_prof.setdefault(k, {
                "analyzed": 0, "passed": 0, "gated": 0, "themed": 0, "high": 0,
                "deduped": 0, "reported": 0,
            })
            b["analyzed"] += 1
            if r.get("passed") is True:
                b["passed"] += 1
            if r.get("gated") is True:
                b["gated"] += 1
            if r.get("themes"):
                b["themed"] += 1
            sc0 = _num(r.get("score"))
            if sc0 is not None and sc0 >= 8.0:
                b["high"] += 1
        for k in list(noise_by_prof) + list(hist_by or {}):
            if k not in by_prof:
                by_prof[k] = {
                    "analyzed": 0, "passed": 0, "gated": 0, "themed": 0, "high": 0,
                    "deduped": 0, "reported": 0,
                }
        for k, b in by_prof.items():
            b["deduped"] = max(0, int(b["passed"]) - int(dropped_by_prof.get(k, 0)))
            b["reported"] = int(hist_by.get(k, 0)) if hist_by is not None else None
            b["themed_pct"] = round(100.0 * b["themed"] / b["analyzed"], 2) if b["analyzed"] else None
            nb = noise_by_prof.get(k)
            if nb is not None:
                b["noise_judged"] = nb["judged"]
                b["noise"] = nb["noise"]
                b["noise_rate_pct"] = (
                    round(100.0 * nb["noise"] / nb["judged"], 2) if nb["judged"] else None
                )
            else:
                b["noise_judged"] = None
                b["noise"] = None
                b["noise_rate_pct"] = None
        dm["by_profile"] = by_prof
        # 建议四：热点覆盖（hot_* 字段来自模型输出，morning_context 给确认热点数）
        hot_rows = [r for r in rows if str(r.get("hot_theme_match") or "").strip()]
        boosted = [r for r in rows if (_num(r.get("hot_boost")) or 0) > 0]
        gated_high = [
            {
                "id": r.get("id"),
                "title": str(r.get("title") or "")[:80],
                "profile": r.get("profile"),
                "score": _num(r.get("score")),
                "hot_theme_match": str(r.get("hot_theme_match") or ""),
            }
            for r in rows
            if r.get("gated") is True
            and (_num(r.get("score")) or 0) >= 8.0
            and str(r.get("hot_theme_match") or "").strip()
        ]
        # 入报条目里的热点命中 / 代理指标 / 纯盘面复述单列字段
        # hot_reported_noboost 只是代理（命中热点但 hot_boost<=0），不等于纯盘面复述；
        # 纯盘面复述改用模型单列字段 market_recap（2027-01-02 复核），旧档案缺该字段时 recap_judged=0。
        row_by_id = {str(r.get("id") or ""): r for r in rows}
        row_by_title = {str(r.get("title") or ""): r for r in rows}
        hot_reported = 0
        hot_reported_noboost = 0
        recap_reported = 0
        recap_judged = 0
        for it in hist_items:
            hm = str(it.get("hot_theme_match") or "").strip()
            hb = _num(it.get("hot_boost")) or 0.0
            src = row_by_id.get(str(it.get("id") or "")) or row_by_title.get(str(it.get("title") or ""))
            if not hm:
                if src:
                    hm = str(src.get("hot_theme_match") or "").strip()
                    if not hb:
                        hb = _num(src.get("hot_boost")) or 0.0
            if hm:
                hot_reported += 1
                if hb <= 0:
                    hot_reported_noboost += 1
            mr = it.get("market_recap")
            if not isinstance(mr, bool):
                mr = (src or {}).get("market_recap")
            if isinstance(mr, bool):
                recap_judged += 1
                if mr:
                    recap_reported += 1
        dm["hot"] = {
            "rows": len(rows),
            "hot_match": len(hot_rows),
            "hot_boosted": len(boosted),
            "hot_boosted_applied": sum(
                1 for r in rows if (_num(r.get("hot_boost_applied")) or 0) > 0
            ),
            "hot_passed": sum(1 for r in hot_rows if r.get("passed") is True),
            "hot_reported": hot_reported,
            "hot_reported_noboost": hot_reported_noboost,
            "recap_reported": recap_reported,
            "recap_judged": recap_judged,
            "gated_high": len(gated_high),
            "gated_high_items": gated_high,
        }

    mc_doc = _read_json(root / "data" / "morning_context" / ("%s.json" % date))
    if isinstance(mc_doc, dict):
        dm["sources"]["morning_context"] = "data/morning_context/%s.json" % date
        hot = dict(dm.get("hot") or {})
        hot["confirmed_themes"] = len(mc_doc.get("confirmed") or [])
        dm["hot"] = hot

    dt = _read_json(root / "data" / "dedup_trace" / ("%s.json" % date.replace("-", "")))
    if isinstance(dt, dict) and isinstance(dt.get("passes"), list):
        dm["sources"]["dedup_trace"] = "data/dedup_trace/%s.json" % date.replace("-", "")
        same = cross = collapse = keep_extra = 0
        for ps in dt["passes"]:
            if not isinstance(ps, dict):
                continue
            stage = str(ps.get("stage") or "")
            dropped = ps.get("dropped_ids") or []
            if not isinstance(dropped, list):
                dropped = []
            if stage == "topic_dedup":
                if ps.get("cross_profile"):
                    cross += len(dropped)
                else:
                    same += len(dropped)
                parsed = ps.get("parsed")
                if isinstance(parsed, dict) and parsed.get("keep_extra"):
                    keep_extra += 1
            elif stage == "event_collapse":
                collapse += len(dropped)
        dm["dedup"] = {
            "passes": len(dt["passes"]),
            "topic_dedup_same": same,
            "topic_dedup_cross": cross,
            "event_collapse_dropped": collapse,
            "keep_extra_hits": keep_extra,
        }
    return dm


def format_day_metrics(dm: Optional[Dict[str, Any]]) -> str:
    dm = dm or {}
    fill = dm.get("fill") or {}
    gate = dm.get("gate") or {}
    rumor = dm.get("rumor") or {}
    tm = dm.get("tradability_missing") or {}
    dd = dm.get("dedup") or {}
    sc = dm.get("score_compare") or {}
    parts: List[str] = []
    if fill:
        by = fill.get("by_profile") or {}
        parts.append("填充 财经 %d/8" % int(by.get("finance-news", 0) or 0))
    if gate:
        deg = ("（退化 %s）" % gate.get("degenerate")) if gate.get("degenerate") else ""
        parts.append("G=%s/H=%s/T=%s%s" % (gate.get("G"), gate.get("H"), gate.get("T"), deg))
    if rumor:
        parts.append("rumor %s/%s" % (rumor.get("rumor"), rumor.get("passed")))
    if tm:
        parts.append("tradability 缺失 %s/%s" % (tm.get("missing"), tm.get("rows")))
    if dd:
        parts.append(
            "去重同/跨 %s/%s、事件折叠 %s、第二角度 %s"
            % (
                dd.get("topic_dedup_same"),
                dd.get("topic_dedup_cross"),
                dd.get("event_collapse_dropped"),
                dd.get("keep_extra_hits"),
            )
        )
    if sc:
        parts.append("旧规则过线 %s / 现 %s" % (sc.get("old_pass"), sc.get("now_pass")))
    return "；".join(parts)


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
    a_rows = _load_analysis_rows(root, date) or []
    analysis_index: Dict[str, Dict[str, Any]] = {}
    for r in a_rows:
        if not isinstance(r, dict):
            continue
        info = {
            "hot_theme_match": str(r.get("hot_theme_match") or ""),
            "hot_boost": r.get("hot_boost") or 0.0,
            "hot_boost_applied": r.get("hot_boost_applied"),
            "market_recap": r.get("market_recap"),
        }
        if r.get("id"):
            analysis_index[str(r.get("id"))] = info
        if r.get("title"):
            analysis_index[str(r.get("title"))] = info
    sample = collect_sample(history, load_pool_index(root, date), analysis_index)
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
    day_metrics = collect_day_metrics(root, date, history=history, audit_items=items)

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
        "day_metrics": day_metrics,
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
    dm_line = format_day_metrics(day_metrics)
    if dm_line:
        log(f"news audit: {date} 日指标 {dm_line}")
    return doc


# ── 周汇总（周日复核输入，只读落盘，不调模型、不改筛选）────────────


def last_sessions(end_date: str, n: int = ROLLING_DAYS) -> List[str]:
    """截至 end_date（含）的最近 n 个交易日（market_calendar.is_session 过滤，休市日不占名额）。"""
    d = datetime.strptime(end_date, "%Y-%m-%d").date()
    out: List[str] = []
    for _ in range(40):
        if len(out) >= n:
            break
        ds = d.isoformat()
        if market_calendar.is_session(ds):
            out.append(ds)
        d -= timedelta(days=1)
    return sorted(out)


def run_week(
    end_date: str,
    *,
    root: Path = REPO_ROOT,
    audit_dir: Optional[Path] = None,
    dates: Optional[Sequence[str]] = None,
    log: Callable[[str], None] = print,
) -> Optional[Dict[str, Any]]:
    """读截至 end_date 的最近 5 个交易日档案，汇总成 data/news_audit/weekly_<最后交易日>.json。
    档案无 day_metrics 的旧档案/人工底稿从原始落盘文件现算（只读不写回）；缺项列 missing，不补 0。"""
    root = Path(root)
    audit_dir = Path(audit_dir) if audit_dir is not None else root / "data" / "news_audit"
    days_list = list(dates) if dates else last_sessions(end_date)
    if not days_list:
        log(f"news audit: 周汇总 {end_date} 找不到交易日")
        return None
    per_day: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    for d in days_list:
        doc = _read_json(audit_dir / ("%s.json" % d)) or {}
        dm = doc.get("day_metrics") if isinstance(doc.get("day_metrics"), dict) else None
        src = "audit_file"
        if not dm or dm.get("date") != d:
            dm = collect_day_metrics(root, d, audit_items=doc.get("items"))
            src = "recomputed"
        tnd = _read_json(root / "data" / "theme_next_day" / ("%s.json" % d))
        tnd_s = None
        if isinstance(tnd, dict):
            tnd_s = {
                "themes": tnd.get("themes"),
                "distribution": tnd.get("distribution") or {},
            }
        alert = doc.get("alert") if isinstance(doc.get("alert"), dict) else {}
        attr = doc.get("attribution") if isinstance(doc.get("attribution"), dict) else {}
        row = {
            "date": d,
            "noise_rate_pct": doc.get("noise_rate_pct") if isinstance(doc.get("noise_rate_pct"), (int, float)) else None,
            "noise_counts": doc.get("counts") if isinstance(doc.get("counts"), dict) else None,
            "alert_level": alert.get("level"),
            "noise_counts_by_category": attr.get("counts_by_category") if isinstance(attr.get("counts_by_category"), dict) else None,
            "day_metrics_source": src,
            "fill": dm.get("fill"),
            "gate": dm.get("gate"),
            "rumor": dm.get("rumor"),
            "tradability_missing": dm.get("tradability_missing"),
            "dedup": dm.get("dedup"),
            "score_compare": dm.get("score_compare"),
            "by_profile": dm.get("by_profile"),
            "hot": dm.get("hot"),
            "theme_next_day": tnd_s,
        }
        per_day.append(row)
        miss: List[str] = []
        if not doc:
            miss.append("audit_file")
        for key in ("fill", "gate", "rumor", "tradability_missing", "dedup", "score_compare", "by_profile", "hot"):
            if not dm.get(key):
                miss.append(key)
        if tnd_s is None:
            miss.append("theme_next_day")
        if miss:
            missing.append({"date": d, "missing": miss})

    rates = [r["noise_rate_pct"] for r in per_day if isinstance(r["noise_rate_pct"], (int, float))]
    judged_total = 0
    noise_total = 0
    have_counts = False
    cat_total: Dict[str, int] = {}
    for r in per_day:
        c = r.get("noise_counts")
        if c:
            have_counts = True
            judged_total += sum(int(c.get(k, 0) or 0) for k in VERDICTS)
            noise_total += int(c.get("噪声", 0) or 0)
        cc = r.get("noise_counts_by_category")
        if cc:
            for k, v in cc.items():
                try:
                    cat_total[str(k)] = cat_total.get(str(k), 0) + int(v)
                except (TypeError, ValueError):
                    continue
    summary: Dict[str, Any] = {
        "noise": {
            "days_with_rate": len(rates),
            "day_rate_avg_pct": round(sum(rates) / len(rates), 2) if rates else None,
            "judged_total": judged_total if have_counts else None,
            "noise_total": noise_total if have_counts else None,
            "rate_pct": round(100.0 * noise_total / judged_total, 2) if have_counts and judged_total else None,
            "red_days": [r["date"] for r in per_day if r.get("alert_level") == "red"],
            "counts_by_category": cat_total or None,
        },
    }

    fill_days = [r for r in per_day if r.get("fill")]
    fin_by_day = {
        r["date"]: int((r["fill"].get("by_profile") or {}).get("finance-news", 0) or 0)
        for r in fill_days
    }
    summary["fill"] = {
        "days_with_fill": len(fill_days),
        "finance_meet_5_of_8_days": sum(1 for v in fin_by_day.values() if v >= FINANCE_MIN),
        "finance_by_day": fin_by_day,
        "by_day": {r["date"]: r["fill"].get("by_profile") for r in fill_days},
    }

    gate_days = [r for r in per_day if r.get("gate")]
    summary["gate"] = {
        "days": len(gate_days),
        "G_total": sum(int(r["gate"].get("G") or 0) for r in gate_days),
        "H_total": sum(int(r["gate"].get("H") or 0) for r in gate_days),
        "T_total": sum(int(r["gate"].get("T") or 0) for r in gate_days),
        "degenerate_days": [
            {"date": r["date"], "kind": r["gate"].get("degenerate")}
            for r in gate_days
            if r["gate"].get("degenerate")
        ],
        "by_day": {
            r["date"]: {
                "G": r["gate"].get("G"),
                "H": r["gate"].get("H"),
                "T": r["gate"].get("T"),
                "degenerate": r["gate"].get("degenerate"),
            }
            for r in gate_days
        },
    }

    rumor_days = [r for r in per_day if r.get("rumor")]
    passed_total = sum(int(r["rumor"].get("passed") or 0) for r in rumor_days)
    rumor_total = sum(int(r["rumor"].get("rumor") or 0) for r in rumor_days)
    summary["rumor"] = {
        "days": len(rumor_days),
        "passed_total": passed_total,
        "rumor_total": rumor_total,
        "pct": round(100.0 * rumor_total / passed_total, 2) if passed_total else None,
    }

    tm_days = [r["tradability_missing"] for r in per_day if r.get("tradability_missing")]
    tm_rows = sum(int(x.get("rows") or 0) for x in tm_days)
    tm_miss = sum(int(x.get("missing") or 0) for x in tm_days)
    summary["tradability_missing"] = {
        "days": len(tm_days),
        "rows_total": tm_rows,
        "missing_total": tm_miss,
        "pct": round(100.0 * tm_miss / tm_rows, 2) if tm_rows else None,
    }

    dd_days = [r["dedup"] for r in per_day if r.get("dedup")]
    summary["dedup"] = {
        "days": len(dd_days),
        "topic_dedup_same_total": sum(int(x.get("topic_dedup_same") or 0) for x in dd_days),
        "topic_dedup_cross_total": sum(int(x.get("topic_dedup_cross") or 0) for x in dd_days),
        "event_collapse_dropped_total": sum(int(x.get("event_collapse_dropped") or 0) for x in dd_days),
        "keep_extra_hits_total": sum(int(x.get("keep_extra_hits") or 0) for x in dd_days),
    }

    sc_days = [r["score_compare"] for r in per_day if r.get("score_compare")]
    summary["score_compare"] = {
        "days": len(sc_days),
        "old_pass_total": sum(int(x.get("old_pass") or 0) for x in sc_days),
        "now_pass_total": sum(int(x.get("now_pass") or 0) for x in sc_days),
        "old_pass_but_gated_total": sum(int(x.get("old_pass_but_gated") or 0) for x in sc_days),
    }

    bp_total: Dict[str, Dict[str, Any]] = {}
    bp_fields = (
        "analyzed", "passed", "gated", "themed", "high", "deduped",
        "reported", "noise_judged", "noise",
    )
    for r in per_day:
        for k, b in (r.get("by_profile") or {}).items():
            t = bp_total.setdefault(k, {f: 0 for f in bp_fields})
            for f in bp_fields:
                try:
                    t[f] += int(b.get(f) or 0)
                except (TypeError, ValueError):
                    continue
    for t in bp_total.values():
        t["noise_rate_pct"] = (
            round(100.0 * t["noise"] / t["noise_judged"], 2) if t["noise_judged"] else None
        )
        t["themed_pct"] = (
            round(100.0 * t["themed"] / t["analyzed"], 2) if t["analyzed"] else None
        )
    summary["by_profile"] = bp_total

    hot_days = [r["hot"] for r in per_day if r.get("hot")]
    summary["hot"] = {
        "days": len(hot_days),
        "confirmed_themes_total": sum(int(x.get("confirmed_themes") or 0) for x in hot_days),
        "hot_match_total": sum(int(x.get("hot_match") or 0) for x in hot_days),
        "hot_boosted_total": sum(int(x.get("hot_boosted") or 0) for x in hot_days),
        "hot_boosted_applied_total": sum(int(x.get("hot_boosted_applied") or 0) for x in hot_days),
        "hot_passed_total": sum(int(x.get("hot_passed") or 0) for x in hot_days),
        "hot_reported_total": sum(int(x.get("hot_reported") or 0) for x in hot_days),
        "hot_reported_noboost_total": sum(int(x.get("hot_reported_noboost") or 0) for x in hot_days),
        "recap_reported_total": sum(int(x.get("recap_reported") or 0) for x in hot_days),
        "recap_judged_total": sum(int(x.get("recap_judged") or 0) for x in hot_days),
        "gated_high_total": sum(int(x.get("gated_high") or 0) for x in hot_days),
    }

    tnd_days = [r for r in per_day if r.get("theme_next_day")]
    dist_total = {"amplified": 0, "flat": 0, "absent": 0}
    for r in tnd_days:
        dist = r["theme_next_day"].get("distribution") or {}
        for k in dist_total:
            try:
                dist_total[k] += int(dist.get(k, 0) or 0)
            except (TypeError, ValueError):
                continue
    summary["theme_next_day"] = {
        "days_with_file": len(tnd_days),
        "distribution_total": dist_total if tnd_days else None,
    }

    out_doc = {
        "week_end": end_date,
        "dates": days_list,
        "generated_at": _now_str(),
        "source": "data/news_audit/<date>.json 的 day_metrics（缺则从 data/morning_history、data/analysis、data/dedup_trace 现算，只读不写回）+ data/theme_next_day/<date>.json；不调模型、不改筛选",
        "days": per_day,
        "summary": summary,
        "missing": missing,
    }
    audit_dir.mkdir(parents=True, exist_ok=True)
    out_path = audit_dir / ("weekly_%s.json" % days_list[-1])
    out_path.write_text(json.dumps(out_doc, ensure_ascii=False, indent=1), encoding="utf-8")

    nz = summary["noise"]
    fl = summary["fill"]
    gt = summary["gate"]
    rm = summary["rumor"]
    tm = summary["tradability_missing"]
    sc = summary["score_compare"]
    log(
        "news audit: 周汇总 %s（%s～%s，%d 个交易日）：噪声 %s（%s/%s）；告警红 %d 天；"
        "财经填充达标 %d/%d 天；G/H/T %d/%d/%d；rumor %s/%s；tradability 缺失 %d/%d；"
        "旧规则过线 %d / 现 %d；缺项 %d 日"
        % (
            out_path.name,
            days_list[0],
            days_list[-1],
            len(days_list),
            ("%.2f%%" % nz["rate_pct"]) if nz["rate_pct"] is not None else "—",
            nz["noise_total"] if nz["noise_total"] is not None else "—",
            nz["judged_total"] if nz["judged_total"] is not None else "—",
            len(nz["red_days"]),
            fl["finance_meet_5_of_8_days"],
            fl["days_with_fill"],
            gt["G_total"],
            gt["H_total"],
            gt["T_total"],
            rm["rumor_total"],
            rm["passed_total"],
            tm["missing_total"],
            tm["rows_total"],
            sc["old_pass_total"],
            sc["now_pass_total"],
            len(missing),
        )
    )
    return out_doc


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
    ap.add_argument("--week", default="", help="周汇总：传复核日期（周日），取截至该日的最近 5 个交易日写 weekly_<最后交易日>.json")
    ap.add_argument("--timeout", type=float, default=TIMEOUT_SEC)
    args = ap.parse_args(argv)
    root = Path(args.root).resolve() if args.root else REPO_ROOT
    conf = _ai_conf(root)
    if args.calibrate:
        doc = run_calibration(root, conf=conf, timeout=args.timeout)
        return 0 if doc is not None else 1
    if args.week:
        doc = run_week(args.week, root=root)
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
