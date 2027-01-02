"""题材与新闻的共振判定。

两侧各自回答一半：
  盘面侧（theme_streak）：这个题材连着几天被买，板块涨幅跑没跑赢当日中位数。
  新闻侧（news_pool）：这个题材最近几天有没有事实性新闻。

为什么要用候选池：一个题材完全可能每天各有两条新闻、条条都不够格进当日 33 条，
累积起来却是最硬的证据。用「今天什么最重要」的横向榜单去回答「这个题材
连续发酵了吗」，方向就错了。

判定三个条件同时满足才进候选：
  1. 盘面连续达标（涨停家数 + 占比阈值，来自 theme_streak）；
  2. 板块涨幅相对当日中位数为正（涨停家数会骗人，必须扣掉 beta）；
  3. 新闻侧近 N 天有至少 1 条命中。

只有前两条、没有第三条的，单独列为「盘面强但无新闻」——那不是共振，
但也不能直接丢，读者需要知道它是纯资金驱动。

新闻侧只看文本命中，**不看新闻分数**。分数里含题材加权，而过热线不加权，
用分数判定等于让「过热」把共振信号抹掉——而过热恰恰是共振最强的形态。
加权只应影响「该不该读」的排序，不应影响「盘面和新闻有没有对上」这个事实。
过热由 ``overheat`` 参数传入，只写进 ``hot`` 字段供渲染标注，不参与筛选。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import market_calendar

DEFAULT_NEWS_DAYS = 7  # 新闻回查窗口：比盘面的 10 交易日短，因为太久以前的新闻解释不了今天的走强
MIN_TOKEN_LEN = 2

GENERIC_SUFFIXES = (
    "概念", "板块", "产业", "技术", "科技", "行业", "指数",
    "主题", "题材", "赛道",
)  # 太短的词会满屏匹配（「电子」两字）


def _token_kinds(
    name: str, extra_tokens: Optional[Iterable[str]] = None
) -> List[Any]:
    """题材名 -> [(词, 强度)]。整词命中记 full，剥后缀的核心词记 loose。

    整词包括原名、括号里的名字、去掉括号后的主名，以及同义表里的别名：
    读者看到「量子科技」四个字出现在标题里，就是这条新闻在讲这个题材。
    只命中「量子」两个字不算——那可能是量子计算、抗量子密码，也可能只是
    「量子」被别的行业借去用，它比原名宽，必须单独标出来。

    两个字的概念名（「军工」「金融」）保留：它们本身就是题材名，整词命中
    仍然精确，只是不能再靠剥后缀放宽。
    """
    raw = str(name or "").strip()
    if not raw:
        return []
    parts = [raw]
    m = re.search(r"[（(]([^）)]+)[）)]", raw)
    if m:
        parts.append(m.group(1))
        head = re.sub(r"[（(][^）)]+[）)]", "", raw).strip()
        if head:
            parts.append(head)
    for extra in extra_tokens or []:
        extra = str(extra or "").strip()
        if extra:
            parts.append(extra)
    full: List[str] = []
    for p in parts:
        p = p.strip()
        if len(p) >= MIN_TOKEN_LEN and p not in full:
            full.append(p)
    pairs: List[Any] = [(p, "full") for p in full]
    # 剥通用后缀得核心词：量子科技 -> 量子。
    # 东财体系里没有「量子计算」「量子通信」这些名字，新闻写这些词就命中不了
    # 原名，只能靠核心词兜住。它比原名宽，命中时只能算 loose。
    core = raw
    for suf in GENERIC_SUFFIXES:
        if core.endswith(suf) and len(core) - len(suf) >= MIN_TOKEN_LEN:
            core = core[: -len(suf)]
            break
    if core != raw and core not in full:
        pairs.append((core, "loose"))
    return pairs


def _tokens_of(name: str) -> List[str]:
    """题材名 -> 可用于文本匹配的词（只要词，不要强度）。"""
    return [tok for tok, _ in _token_kinds(name)]


def load_pool(out_dir: Path, *, days: int = DEFAULT_NEWS_DAYS) -> List[Dict[str, Any]]:
    """按日期升序读候选池，只取最近 days 个交易日文件。

    2027-01-01 起：休市日的候选池不进窗口。窗口按交易日数算，不是按文件数算——
    01-01 元旦早报留下的 data/news_pool/2027-01-01.json 占掉一个名额，会把窗口
    最老的交易日挤出（01-04 只剩 6 个交易日，页面仍写「近 7 天」）。
    """
    out_dir = Path(out_dir)
    if not out_dir.exists():
        return []
    files = [p for p in sorted(out_dir.glob("*.json")) if market_calendar.is_session(p.stem)][-days:]
    rows: List[Dict[str, Any]] = []
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        day = str(doc.get("date") or path.stem)
        for item in doc.get("items") or []:
            if not isinstance(item, dict):
                continue
            rows.append(
                {
                    "date": day,
                    "title": str(item.get("title") or ""),
                    "excerpt": str(item.get("excerpt") or ""),
                    "url": str(item.get("url") or ""),
                    "source": str(item.get("source") or item.get("profile") or ""),
                    "published_at": str(item.get("published_at") or ""),
                    # 原始分（加权前）。共振判定只看文本命中，
                    # 不看分；但回查统计要能拿到未被加权污染的分。
                    "score_raw": item.get("score_raw"),
                }
            )
    return rows


# ── 新闻类型闸门 ───────────────────────────────────────────────
# 共振要回答的是「这个题材最近有没有能解释它为什么涨的事」。所以新闻侧
# 必须先过类型闸门：盘面播报（谁涨了多少）和机构评级观点都不是「发生了
# 什么」，不能当催化。
#
# 2026-12-10 数字经济（量子科技）的共振证据是「A股收评：创业板指缩量跌超
# 1%，量子科技概念逆势走强」；改成只认标题后，它换成了「量子科技板块首只
# 翻倍股出炉！龙头已五连板」——换了一条，病没变：标题里有题材名就算共振，
# 盘面报道永远能混进来。所以判定按「先排除、后放行」：明确是盘面播报或
# 评级观点的剔掉，其余放行。反过来用事件词表做正向准入，实测 1721 条
# 候选池里 84% 落不进任何事件类，会把「芯片级抗量子安全底座来了」这类
# 真进展一起误杀。
PANEL_MARKERS = (
    # 栏目名：这些标题复述的是当天涨跌，不是发生了什么
    "收评", "午评", "早评", "盘前", "盘中", "尾盘", "收盘", "开盘", "复盘",
    "异动", "快讯", "龙虎榜", "资金流向", "涨幅榜", "跌幅榜",
    # 盘面动词
    "走强", "走弱", "拉升", "跳水", "领涨", "领跌", "逆势", "爆发", "大涨",
    "大跌", "飙升", "暴涨", "暴跌", "冲高", "回落", "收涨", "收跌", "震荡",
    "回调", "反弹", "活跃", "强势",
    # 盘面名词
    "涨停", "跌停", "连板", "翻倍", "封板", "炸板", "打板", "首板", "晋级",
    "换手", "成交额", "主力资金", "净流入", "净流出", "涨幅", "跌幅", "指数",
    "板块", "概念股", "股价", "市值", "市盈率", "北向", "融资余额",
    "涨停潮", "新高", "新低", "下挫", "相关股", "个股",
)

# 机构评级与观点：说明「别人怎么看」，不是「发生了什么」。
RATING_MARKERS = (
    "评级", "目标价", "机构称", "分析师", "研报", "点评", "展望", "预测",
    "预计", "有望", "或将", "看好", "维持买入", "上调", "下调",
)

# 少数强事件词：出现即算事实，即便标题同时带盘面词。
# 「证监会部署活跃资本市场」含「活跃」、「某公司中标后股价涨停」含「涨停」，
# 这两类都是真事件被盘面词连带，不能因为盘面词就丢掉。
STRONG_EVENT_MARKERS = (
    "政策", "印发", "发文", "部署", "条例", "法案", "规划", "意见", "方案",
    "通知", "试点", "补贴", "降准", "降息", "出口管制", "制裁", "关税",
    "中标", "订单", "合同", "签约", "投产", "量产", "扩产", "获批", "批准",
    "过会", "并购", "重组", "财报", "业绩", "营收", "净利", "涨价", "提价",
    "降价", "召回", "停产", "立案", "处罚", "罚没", "专利", "突破",
)

NEWS_FACT = "fact"
NEWS_PANEL = "panel"
NEWS_RATING = "rating"

# ── 新闻方向 ───────────────────────────────────────────────────
# 共振是「盘面在买」与「消息在推」同向。2026-12-10 芯片那 10 条里，
# 「存储芯片合约价近两年首跌」「台积电、三星暂停部分中国客户的先进制程
# 车规芯片项目」「奥迪将再裁员 12500 人」讲的都是这条线的景气在往下走，
# 列成共振证据等于拿利空证明利多。所以按标题极性分正反两组：只有正向
# （含中性事实）构成共振，反向单独标出来给读者看。
#
# 只按标题里的动作与状态词判，不猜因果；同时出现正反两面的记 mixed，
# 和没有任何极性词的 flat 一样，都不算反向，但也不当成强利好。
UP_MARKERS = (
    "涨价", "提价", "上涨", "增长", "超预期", "创新高", "中标", "订单", "签约",
    "获批", "批准", "量产", "扩产", "投产", "交付", "装机", "并网", "突破",
    "增持", "回购", "紧缺", "供不应求", "放量", "补贴", "试点", "支持", "加码",
    "大增", "提升", "上调", "翻倍", "首发", "下线", "上线", "发布",
)
DOWN_MARKERS = (
    "下跌", "下调", "首跌", "跌价", "降价", "亏损", "预亏", "下滑", "缩减",
    "暂停", "裁员", "减产", "停产", "砍单", "退单", "取消", "处罚", "立案",
    "调查", "召回", "裂痕", "过剩", "走弱", "遇冷", "萎缩", "退坡", "禁令",
    "加征", "反倾销", "抛售", "关停", "破产", "违约", "延期", "不及预期",
    "低于预期", "承压", "腰斩", "退市", "警示", "减少", "裁撤",
    "下挫", "跌",
)


def news_direction(title: str) -> str:
    """标题对该题材的方向：up / down / mixed / flat。"""
    t = str(title or "")
    up = any(m in t for m in UP_MARKERS)
    down = any(m in t for m in DOWN_MARKERS)
    if up and down:
        return "mixed"
    if down:
        return "down"
    if up:
        return "up"
    return "flat"



def classify_news(title: str) -> str:
    """标题 -> fact / panel / rating。空标题按 panel 处理（没有信息量）。"""
    t = str(title or "")
    if not t:
        return NEWS_PANEL
    if any(m in t for m in STRONG_EVENT_MARKERS):
        return NEWS_FACT
    if any(m in t for m in PANEL_MARKERS):
        return NEWS_PANEL
    if any(m in t for m in RATING_MARKERS):
        return NEWS_RATING
    return NEWS_FACT


def match_news(
    items: Iterable[Dict[str, Any]],
    theme_name: str,
    extra_tokens: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """在候选池里找这个题材的事实性新闻，最新的排前。

    三道闸门，缺一不可：
      1. 只认标题命中——正文里带一句题材名太常见，2026-12-10 虎牙那条
         罚没新闻就是靠正文里的「旅游」混进共振的；
      2. 标题必须是事实性事件——盘面播报与机构评级观点都不算催化，
         拿「A股收评…量子科技概念逆势走强」当共振就是错在这里；
      3. 命中强度分两级——整词命中记 full，剥后缀的核心词记 loose。
         loose 只证明「相关」，不证明「就是这条新闻推的」，去留由
         build_resonance 决定。
    """
    pairs = _token_kinds(theme_name, extra_tokens)
    if not pairs:
        return []
    hits: List[Dict[str, Any]] = []
    for item in items:
        title = str(item.get("title") or "")
        if not title:
            continue
        kind = classify_news(title)
        if kind != NEWS_FACT:
            continue
        for token, strength in pairs:
            if token not in title:
                continue
            hit = dict(item)
            hit["matched"] = token
            hit["match_kind"] = strength
            hit["in_title"] = True
            hit["news_kind"] = kind
            hit["direction"] = news_direction(title)
            hits.append(hit)
            break
    hits.sort(key=lambda x: (x.get("date") or "", x.get("published_at") or ""), reverse=True)
    return hits


def _build_from_rules(
    streaks_doc: Dict[str, Any],
    news_dir: Path,
    *,
    news_days: int = DEFAULT_NEWS_DAYS,
    require_flow_positive: bool = False,
    alias_map: Optional[Dict[str, List[str]]] = None,
    overheat: Optional[Dict[str, List[str]]] = None,
    limit: int = 8,
) -> Dict[str, Any]:
    """旧判定：词表 + 正则。现在只作影子对照，以及模型调用失败时的降级路径。

    2026-12-11 起读者看到的共振结论由 ``build_resonance`` 的模型判定决定，
    这个函数不再单独决定页面。保留它只做两件事：模型不可用时整块还能出；
    以及每天把两套判定的分歧写进 ``shadow``，供回验。
    """
    streaks = (streaks_doc or {}).get("streaks") or []
    items = load_pool(news_dir, days=news_days)
    news_available = bool(items)
    # 当日全市场涨停家数：占比可不可比只由它决定，页面据此标 *。
    totals = (streaks_doc or {}).get("day_totals") or []
    market_total: Optional[int] = None
    if totals:
        try:
            market_total = int(totals[-1].get("limit_up"))
        except (TypeError, ValueError, AttributeError):
            market_total = None

    resonated: List[Dict[str, Any]] = []
    strong_only: List[Dict[str, Any]] = []
    dropped_by_flow: List[Dict[str, Any]] = []

    for s in streaks:
        theme_name = s.get("name") or ""
        rel = s.get("latest_board_pct_rel")
        flow_ok = not (require_flow_positive and isinstance(rel, (int, float)) and rel < 0)
        base = {
            "key": s.get("key"),
            "name": s.get("name"),
            "days": s.get("days"),
            "latest_limit_up": s.get("latest_limit_up"),
            "latest_share_pct": s.get("latest_share_pct"),
            "latest_in_concept_rate": s.get("latest_in_concept_rate"),
            "gap_to_resonance": s.get("gap_to_resonance"),
            "latest_share_comparable": s.get("latest_share_comparable"),
            "latest_market_total": s.get("latest_market_total"),
            "latest_classified_total": s.get("latest_classified_total"),
            "latest_wide_concept": s.get("latest_wide_concept"),
            "latest_wide_concept_members": s.get("latest_wide_concept_members"),
            "caliber": s.get("caliber"),
            "level": s.get("level"),
            "concept": s.get("concept"),
            "concept_members": s.get("concept_members"),
            "latest_board_pct": s.get("latest_board_pct"),
            "latest_board_pct_rel": rel,
            "latest_main_force_net": s.get("latest_main_force_net"),
            "flow_conflict_days": s.get("flow_conflict_days") or [],
            # 过热是共振最强的形态，不是取消共振的理由。
            # 标上它，读者才知道“这条线走强但已充分交易”；不标，风险就被藏了。
            "hot": bool((overheat or {}).get(theme_name)),
            # 筹码质量与动量：只并列呈现，不参与档位判定（判定仍在 level 上）。
            "latest_tape_note": s.get("latest_tape_note"),
            "latest_tape": s.get("latest_tape") or {},
            "m_delta": s.get("m_delta"),
            "m_vs_peak5": s.get("m_vs_peak5"),
            "head_lost": s.get("head_lost"),
            "head_turnover_vs_5d": s.get("head_turnover_vs_5d"),
        }
        if not flow_ok:
            base["reason"] = "板块涨幅落后于当日中位数，涨停家数不代表走强"
            dropped_by_flow.append(base)
            continue
        aliases = (alias_map or {}).get(theme_name) or []
        hits = match_news(items, theme_name, aliases)
        # 只有整词命中才算共振证据。loose（「量子」这种剥后缀的核心词）只
        # 证明相关，不证明就是这条新闻推的——2026-12-10 页面上印着
        # 「新闻 1 条（其中 0 条原名命中）」却仍判共振，就是拿 loose 当了硬证据。
        strict = [h for h in hits if h.get("match_kind") == "full"]
        forward = [h for h in strict if h.get("direction") != "down"]
        backward = [h for h in strict if h.get("direction") == "down"]
        # 概念口径只有「共振档」才算盘面达标。观察档（5%~10%，或比例够但家数不足）
        # 即使新闻命中也不进共振块——口径 v2 把档位定在 C 上，新闻不能替它升级。
        # 但新闻照旧列出来：读者要能看到「盘面差一点、新闻有哪些」。
        # 行业口径没有成分股分母、算不出 C，沿用旧判据（能进 streaks 即已达标）。
        if s.get("caliber") == "concept" and s.get("level") != "resonance":
            base["reason"] = "概念内涨停率未达共振线，属观察档"
            base["news_count"] = 0
            base["news_loose_count"] = len(hits)
            if strict:
                base["news_related"] = strict[:3]
            strong_only.append(base)
            continue
        if forward:
            base["news_count"] = len(forward)
            base["news_days"] = sorted({h["date"] for h in forward}, reverse=True)
            base["news"] = forward[:3]
            base["news_loose_count"] = len(hits) - len(strict)
            if backward:
                base["news_down_count"] = len(backward)
                base["news_down"] = backward[:2]
            resonated.append(base)
        elif strict:
            # 全名命中但方向全反：盘面在涨、消息在说变差，这恰恰不是共振。
            base["news_count"] = 0
            base["news_conflict"] = True
            base["news_related"] = strict[:3]
            base["news_loose_count"] = len(hits) - len(strict)
            strong_only.append(base)
        else:
            base["news_count"] = 0
            base["news_loose_count"] = len(hits)
            if hits:
                # 有新闻但没命中全名：列给读者自己看，不当共振结论。
                base["news_related"] = hits[:3]
            strong_only.append(base)

    resonated.sort(key=lambda x: (-(x.get("latest_in_concept_rate") or 0), -(x.get("days") or 0)))
    strong_only.sort(key=lambda x: (-(x.get("latest_in_concept_rate") or 0), -(x.get("days") or 0)))

    return {
        "date": (streaks_doc or {}).get("date") or "",
        "news_available": news_available,
        "news_days": news_days,
        "news_total": len(items),
        "market_total": market_total,
        "require_flow_positive": require_flow_positive,
        "resonated": resonated[:limit],
        "strong_only": strong_only[:limit],
        "dropped_by_flow": dropped_by_flow[:limit],
        "counts": {
            "streaks": len(streaks),
            "resonated": len(resonated),
            "strong_only": len(strong_only),
            "dropped_by_flow": len(dropped_by_flow),
        },
    }


# ── 模型判定 ───────────────────────────────────────────────────
# 判定交给模型，代码只做两件不属于判断的事：把盘面数字回填进结论行、
# 把模型给的证据下标换回候选池里的原文标题。模型改不了数字，也改不了标题。


def _merge_judge(
    legacy: Dict[str, Any], judge: Dict[str, Any], *, limit: int = 8
) -> Dict[str, Any]:
    """用模型判定重排 legacy 的盘面字段，产出页面要的结构。"""
    pool: Dict[str, Dict[str, Any]] = {}
    flow_blocked = set()
    for bucket in ("resonated", "strong_only", "dropped_by_flow"):
        for row in legacy.get(bucket) or []:
            name = str(row.get("name") or "")
            if not name:
                continue
            pool.setdefault(name, dict(row))
            if bucket == "dropped_by_flow":
                flow_blocked.add(name)

    resonated: List[Dict[str, Any]] = []
    strong_only: List[Dict[str, Any]] = []
    for t in judge.get("themes") or []:
        name = str(t.get("name") or "")
        base = pool.get(name)
        if base is None:
            # 模型给了名单外的题材：校验层已挡过一次，这里再挡一次不猜。
            continue
        if name in flow_blocked:
            # 盘面侧判「涨停多但板块跑输中位数」的线不进共振，这是盘面条件，
            # 不是新闻条件；模型说 yes 也不改。
            continue
        row = {
            k: base.get(k)
            for k in (
                "key",
                "name",
                "days",
                "latest_limit_up",
                "latest_share_pct",
                "latest_in_concept_rate",
                "gap_to_resonance",
                "latest_share_comparable",
                "latest_market_total",
                "latest_classified_total",
                "latest_wide_concept",
                "latest_wide_concept_members",
                "caliber",
                "level",
                "concept",
                "concept_members",
                "latest_board_pct",
                "latest_board_pct_rel",
                "latest_main_force_net",
                "flow_conflict_days",
                "hot",
            )
        }
        row["judge_reason"] = t.get("reason")
        row["judge_direction"] = t.get("direction")
        evidence = t.get("evidence") or []
        # 盘面档位是硬条件：概念内涨停率没到共振线，模型说 yes 也不升级。
        # 与上面 flow_blocked 同理——这是盘面条件，不是新闻条件。
        if base.get("caliber") == "concept" and base.get("level") != "resonance":
            row["news_count"] = len(evidence)
            row["news_related"] = evidence[:3]
            # 盘面没到线，但新闻可能已经对上——两句话都要留，页面对读者
            # 说「盘面差多少」和「新闻有没有对上」，不能只留前一句。
            row["judge_reason"] = "概念内涨停率未达共振线，盘面属观察档"
            row["news_matched"] = bool(t.get("resonance"))
            strong_only.append(row)
            continue
        if t.get("resonance") and t.get("direction") != "down" and evidence:
            row["news_count"] = len(evidence)
            row["news"] = evidence[:3]
            row["news_days"] = sorted(
                {e.get("date") for e in evidence if e.get("date")}, reverse=True
            )
            resonated.append(row)
        elif evidence:
            # 模型找到了相关新闻但判不成共振（方向相反，或讲的是别的事）。
            row["news_count"] = 0
            row["news_conflict"] = t.get("direction") == "down"
            row["news_related"] = evidence[:3]
            strong_only.append(row)
        else:
            row["news_count"] = 0
            strong_only.append(row)

    resonated.sort(key=lambda x: (-(x.get("latest_in_concept_rate") or 0), -(x.get("days") or 0)))
    strong_only.sort(key=lambda x: (-(x.get("latest_in_concept_rate") or 0), -(x.get("days") or 0)))
    shadow = {
        "legacy_resonated": [r.get("name") for r in legacy.get("resonated") or []],
        "legacy_strong_only": [r.get("name") for r in legacy.get("strong_only") or []],
        "model_resonated": [r.get("name") for r in resonated],
        "model_strong_only": [r.get("name") for r in strong_only],
        "model_rejected": judge.get("rejected") or [],
        # 被盘面条件挡掉、但召回里有新闻的题材：模型没机会判，这里留痕。
        # 2026-12-10 机器人概念就是这样——召回 21 条、含 DeepSeek 投机器人公司，
        # 板块涨幅落后中位数，旧规则整条剔除。是否该让模型也判，待实跑后定。
        "flow_blocked_with_news": [
            {
                "name": name,
                "recalled": ((judge.get("input") or {}).get("news_counts") or {}).get(name, 0),
            }
            for name in sorted(flow_blocked)
        ],
    }
    return {
        "date": legacy.get("date") or "",
        "judged_by": "model",
        "shadow": shadow,
        "news_available": legacy.get("news_available"),
        "news_days": legacy.get("news_days"),
        "news_total": legacy.get("news_total"),
        "market_total": legacy.get("market_total"),
        "require_flow_positive": legacy.get("require_flow_positive"),
        "resonated": resonated[:limit],
        "strong_only": strong_only[:limit],
        "dropped_by_flow": (legacy.get("dropped_by_flow") or [])[:limit],
        "counts": {
            "streaks": (legacy.get("counts") or {}).get("streaks", 0),
            "resonated": len(resonated),
            "strong_only": len(strong_only),
            "dropped_by_flow": len(legacy.get("dropped_by_flow") or []),
        },
    }


def _log_caliber(res: Dict[str, Any]) -> None:
    """判定来源与口径分布打一行日志。

    2026-12-10 那次跑完，日志里既没有 judge failed 也没有 judged_by，
    只能靠页面文案反推走了模型还是规则。判定来源属于运行时事实，
    必须自己说出来，不能留给读者猜。
    """
    counts = res.get("counts") or {}
    print(
        f"  resonance: judged_by={res.get('judged_by')}"
        f" · 共振 {counts.get('resonated', 0)}"
        f" · 观察 {counts.get('strong_only', 0)}"
        f" · 当日涨停 {res.get('market_total')}"
    )


def build_resonance(
    streaks_doc: Dict[str, Any],
    news_dir: Path,
    *,
    news_days: int = DEFAULT_NEWS_DAYS,
    require_flow_positive: bool = False,
    alias_map: Optional[Dict[str, List[str]]] = None,
    overheat: Optional[Dict[str, List[str]]] = None,
    limit: int = 8,
    judge: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """把盘面连续表和模型判定合成共振结论。

    ``judge`` 是 ``resonance_judge.judge_resonance`` 的返回值。给了就用模型的
    判断，没给（或模型没跑起来）就回落 ``_build_from_rules``——整块不能因为
    模型不可用而消失。两套判定的分歧写进 ``shadow``，只落盘、不上页面。
    """
    legacy = _build_from_rules(
        streaks_doc,
        news_dir,
        news_days=news_days,
        require_flow_positive=require_flow_positive,
        alias_map=alias_map,
        overheat=overheat,
        limit=limit,
    )
    if not judge or not (judge.get("themes")):
        legacy["judged_by"] = "rules"
        _log_caliber(legacy)
        return legacy

    merged = _merge_judge(legacy, judge, limit=limit)
    _log_caliber(merged)
    return merged
