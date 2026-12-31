# -*- coding: utf-8 -*-
"""同花顺概念成员表（只读，仅服务共振块）。

边界（重要）：
- 成员表与概念名映射独立落盘，**不写入** theme_pool / theme_index /
  concept_cache / theme_crosswalk / theme_alias 任何一个。
- 本模块只做读取与统计，不改变任何既有板块的题材归属。
- 关联强度（strength）当前一律为空：关键词规则实测 76/117 未命中，
  核心票也漏（三未信安、电科网安、格尔软件），自动分档会制造假精度。
  标注由人工或模型另行完成，标注前所有统计按全量成员计算。
  强度只用于呈现层分档，不参与共振判定。

口径说明（两个指标分母不同，不可相加、不可互换）：
- in_concept_rate（C）= 概念内当日涨停家数 / 该概念成分股数
  分母固定，与全市场情绪无关，不同宽窄的概念可比 -> 用于横向排序
- market_share（A）= 概念内当日涨停家数 / 当日全市场涨停家数
  反映当日资金集中度，但受全市场涨停家数波动带偏 -> 只在 M >= 60 时可比

共振口径 v2 见 docs/DECISION_2026-12-11_resonance_caliber.md。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

MEMBERS_PATH = Path("data/ths_concept_members.json")
THEME_MAP_PATH = Path("data/ths_theme_map.json")
ZT_POOL_DIR = Path("data/zt_pool")

# strength 为空时归入 unknown；标注后可用 core/related/nominal 分档做呈现
STRENGTH_LEVELS = ("core", "related", "nominal", "unknown")

# 共振口径 v2 阈值（季度校准，人工确认后改，不自动调）
C_RESONANCE = 0.10   # 概念内涨停率 >= 10%
C_WATCH = 0.05       # 5% ~ 10% 记观察
M_FLOOR = 8          # 家数下限，防止小概念靠低基数骗过比例
M_SMALL_DENOM = 60   # 全市场涨停低于此数时，行业口径准入要求至少 3 家
# 星号是另一条线：只有分母小到 2 家票就能占 5% 时，占比才真的会骗人。
# 2/M >= 5% 等价于 M <= 40，所以 40 是这条提示真正起作用的位置；
# 按 60 标星会把多数交易日都标上，读者反而看不见异常日。
M_STAR_DENOM = 40
# C = m/N 的上界。C >= 10% 等价于 m >= 0.1N，N 一大这条线就永远够不到：
# N=502（人形机器人）要 51 家同日涨停，N=1245（机器人概念）要 125 家，
# 而全市场单日涨停通常 40~110 家。反过来用窗口内最大单题材涨停（12-03 量子 16 家）
# 反推，N <= 160 才可能靠现实家数达标，取 150 留余量。
# 超过上界的概念不走 C，回落行业口径，由页面标明原因。
N_MAX_FOR_C = 150

# ── 共振口径 v3：规模无关的富集判据（影子并行，2026-12-11 起） ──────────
# v2 的 C = m/N 有个绕不开的形状：C >= 10% 等价于 m >= 0.1N。
# N < 80 时 8 家下限先起作用（C 线闲置），N > 150 时要 15 家以上同日涨停
# （现实到不了，只能被排除），C 实际只在 N 属于 [80,150] 这条窄带里生效。
# 这不是阈值调得不对，是「固定比例」本身带规模：同一份抱团强度，
# 小概念的 C 天然高、大概念天然低。所以 v3 不再用比例当判据。
#
# v3 用两个规模无关量：
#   enr（富集倍数）= (m/N) / (M/S)。S 为全市场股票数，M 为当日全市场涨停家数。
#       随机选股时期望恰为 1，与 N 无关；enr=3 读作「该概念的涨停概率是随机
#       选股的 3 倍」。11-27 大盘普涨 304 家涨停，量子 enr 只有 1.5，能识别搭车。
#   z（超几何显著性）= (m - N*p0) / sqrt(N*p0*(1-p0)*(S-N)/(S-1))，p0 = M/S。
#       回答「一个随机抽 N 只票的组合，出现 m 家涨停有多罕见」。
# 两者互补，缺一不可：
#   enr 免疫规模，但小样本会虚高（n=10 里 1 家涨停就是 10 倍）；
#   z 自带样本量校正，但大概念容易「倍数平平却显著」（n=502 时 1.7 倍就有 z=3.9，
#   那正是 11-27 的搭车日）。所以两个都要过，再加绝对家数下限。
S_MARKET = 5457        # 全市场涨跌家数（2026-12-10 实测 4671+786）
E_RESONANCE = 2.0      # 富集倍数线：涨停概率 >= 随机选股的 2 倍
E_WATCH = 1.5
Z_RESONANCE = 2.0      # 显著性线（单尾约 2.3%）
Z_WATCH = 1.5
M_MIN_FOR_Z = 3        # 绝对家数下限：1~2 家票撑不起「题材共振」
N_MIN_FOR_Z = 20       # 概念太小不做显著性判断（样本不足，倍数会虚高）

LEVEL_RESONANCE = "resonance"
LEVEL_WATCH = "watch"
LEVEL_NONE = "none"


def load_members(path: Optional[Path] = None) -> Dict[str, Any]:
    """读取成员表；文件缺失时返回空结构，调用方按"无成员表"处理。"""
    p = Path(path) if path else MEMBERS_PATH
    if not p.exists():
        return {"schema": 1, "concepts": {}}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    doc.setdefault("concepts", {})
    return doc


def load_theme_map(path: Optional[Path] = None) -> Dict[str, str]:
    """读取 lianban 题材名 -> 同花顺概念名 的映射；缺失时返回空表。"""
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    mapping = doc.get("map") if isinstance(doc, dict) else None
    return dict(mapping or {})


def load_composite(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """读取 ``composite``：题材名 -> 多个同花顺概念的合成口径（并集）。

    与 ``map`` 分开：``map`` 是单一概念口径；``composite`` 用于同花顺没有
    同名单板块、但用户确认可用多个概念并集近似的小众题材，并集成员数明显
    宽于题材池时按 ``width_note.cover`` 的 reference 档使用。
    """
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    mapping = doc.get("composite") if isinstance(doc, dict) else None
    return dict(mapping) if isinstance(mapping, dict) else {}


def load_dedupe(path: Optional[Path] = None) -> Dict[str, str]:
    """读取「仅用于呈现去重」的别名表；缺失时返回空表。

    与 ``map`` 分开：``map`` 参与口径换算（把 lianban 家数换成概念口径），
    ``dedupe`` 只在概念条目已覆盖该题材时，避免同一批票以行业口径再出现一次。
    两者混在一起会把行业名当成概念名，所以物理隔离。
    """
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    mapping = doc.get("dedupe") if isinstance(doc, dict) else None
    return dict(mapping or {})


def load_alias(path: Optional[Path] = None) -> Dict[str, str]:
    """读取「题材名 -> 题材池当期叫法」的别名表；缺失时返回空表。

    与 ``map``／``dedupe``／``concept_merge`` 四者语义各不相同：

      · ``map``：lianban 题材名 -> 同花顺概念名，参与口径换算；
      · ``dedupe``：概念已覆盖该题材时，行业口径条目不再重复出现；
      · ``concept_merge``：两个同花顺概念本身同源，概念侧只出主口径一条线；
      · ``alias``：题材名 -> ``data/theme_pool/pool.json`` 里的当期叫法。

    ``alias`` 只服务「按题材名取 lianban 成员池」这一件事（次日盘面校验的
    回落、热度补全）。``map`` 的键收的是题材名全集，含新闻侧与主线矩阵的
    历史叫法，与题材池当期叫法不一定一致；对不上时直接按名字取成员池会取空，
    ``alias`` 补这一层。它不参与同花顺板块解析——那是 ``map`` 的职责。
    """
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    mapping = doc.get("alias") if isinstance(doc, dict) else None
    return dict(mapping or {})


def resolve_pool_key(theme_name: str, alias_map: Optional[Dict[str, str]] = None) -> str:
    """把题材名归一到题材池（pool.json）的当期叫法。

    只做整名替换，不做模糊匹配：对不上就原样返回，由调用方按「池里没有」处理。
    """
    from .theme_key import unescape_markdown_label
    name = unescape_markdown_label(theme_name).strip()
    if not name:
        return ""
    return (alias_map or {}).get(name, name)


def load_concept_merge(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """读取「同源概念合并」表：从属概念 -> {primary, reason, overlap}。

    与 ``map``／``dedupe`` 三者语义各不相同，物理放在同一文件的不同键：

      · ``map``：lianban 题材名 -> 同花顺概念名，参与口径换算；
      · ``dedupe``：该题材的盘面结论已由概念覆盖时，行业口径条目不再重复出现；
      · ``concept_merge``：两个同花顺概念本身同源（机器人概念 1234 只与人形机器人
        502 只交集 434 只），概念侧只出主口径一条线。

    混用会把「同一批票的两个口径」当成两个独立题材，所以单独一个键、单独一个加载器。
    """
    p = Path(path) if path else THEME_MAP_PATH
    if not p.exists():
        return {}
    with p.open("r", encoding="utf-8") as fh:
        doc = json.load(fh)
    mapping = doc.get("concept_merge") if isinstance(doc, dict) else None
    if not isinstance(mapping, dict):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for key, val in mapping.items():
        if isinstance(val, dict) and val.get("primary"):
            out[str(key)] = dict(val)
        elif isinstance(val, str) and val:
            out[str(key)] = {"primary": val}
    return out


def resolve_concept(theme_name: str, theme_map: Dict[str, str]) -> Optional[str]:
    """把 lianban 题材名解析到同花顺概念名；解析不到返回 None（不做模糊匹配）。"""
    if not theme_name:
        return None
    return theme_map.get(theme_name.strip())


def _norm_code(code: str) -> str:
    """统一成 6 位数字，便于与 zt_pool 的 code 字段对齐。"""
    c = str(code or "").strip().upper()
    for suffix in (".SH", ".SZ", ".BJ"):
        if c.endswith(suffix):
            c = c[: -len(suffix)]
            break
    return c


def _select(members: Sequence[Dict[str, Any]], levels: Iterable[str]) -> List[Dict[str, Any]]:
    keep = set(levels)
    return [m for m in members if (m.get("strength") or "unknown") in keep]


def limit_up_code_set(rows: Sequence[Dict[str, Any]]) -> Set[str]:
    """从 zt_pool 的 rows 取当日涨停代码集合。"""
    codes = set()
    for row in rows or []:
        code = _norm_code((row or {}).get("code"))
        if code:
            codes.add(code)
    return codes


def concept_stats(
    concept: str,
    members_doc: Dict[str, Any],
    limit_up_codes: Set[str],
    *,
    levels: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """算单概念当日两个口径的涨停强度。

    limit_up_codes 为当日全市场涨停的 6 位代码集合，market_total 取其长度。
    levels 为 None 表示全量成员；传 core/related 等则只在该档内统计。
    """
    concepts = (members_doc or {}).get("concepts") or {}
    block = concepts.get(concept) or {}
    all_members = block.get("members") or []
    members = all_members if levels is None else _select(all_members, levels)

    name_by_code = {}
    for m in members:
        code = _norm_code(m.get("code"))
        if code:
            name_by_code[code] = m.get("name") or ""
    codes = set(name_by_code)
    hit = sorted(codes & set(limit_up_codes))
    member_count = len(codes)
    market_total = len(limit_up_codes)

    # 口径 v3：富集倍数与超几何显著性。两者都以「随机选股」为基准，
    # 所以与概念规模无关，可跨 N 比较；p0 用当日全市场涨停率。
    p0 = (market_total / S_MARKET) if S_MARKET else 0.0
    enrichment = None
    z_score = None
    p_value = None
    if member_count and p0 > 0:
        enrichment = round((len(hit) / member_count) / p0, 3)
        mu = member_count * p0
        # 超几何方差：无放回抽样比二项略窄，N 接近 S 时差别不可忽略
        var = (
            member_count
            * p0
            * (1.0 - p0)
            * (S_MARKET - member_count)
            / (S_MARKET - 1)
        )
        if var > 0:
            z_score = round((len(hit) - mu) / math.sqrt(var), 2)
            p_value = round(0.5 * math.erfc(z_score / math.sqrt(2)), 8)

    return {
        "concept": concept,
        "levels": "all" if levels is None else "+".join(sorted(levels)),
        "member_count": member_count,
        "matched": len(hit),
        "matched_codes": hit,
        "matched_names": [name_by_code.get(c, "") for c in hit],
        "market_total": market_total,
        "in_concept_rate": (len(hit) / member_count) if member_count else 0.0,
        "market_share": (len(hit) / market_total) if market_total else 0.0,
        "market_share_comparable": market_total >= M_STAR_DENOM,
        # v3 并列量：不改任何既有字段的含义，只增加规模无关的读法
        "market_universe": S_MARKET,
        "enrichment": enrichment,
        "z_score": z_score,
        "p_value": p_value,
    }


def judge(stat: Dict[str, Any]) -> Dict[str, Any]:
    """按共振口径 v2 判定档位。

    只看 C 口径与家数下限，A 口径不参与判定（分母波动会带偏）。
    返回档位、触发条件与不达标的理由，便于落 shadow 与人工核对。
    """
    m = int(stat.get("matched") or 0)
    n = int(stat.get("member_count") or 0)
    c = stat.get("in_concept_rate") or 0.0

    if not n:
        return {"level": LEVEL_NONE, "reason": "概念成员表缺失"}

    if c >= C_RESONANCE and m >= M_FLOOR:
        return {
            "level": LEVEL_RESONANCE,
            "reason": f"概念内涨停率 {c*100:.2f}% ≥ {C_RESONANCE*100:.0f}% 且 {m} 家 ≥ {M_FLOOR}",
        }
    if c >= C_RESONANCE and m < M_FLOOR:
        return {
            "level": LEVEL_WATCH,
            "reason": f"比例达标但家数不足（{m} < {M_FLOOR}）",
        }
    if c >= C_WATCH:
        return {
            "level": LEVEL_WATCH,
            "reason": f"概念内涨停率 {c*100:.2f}% 在 {C_WATCH*100:.0f}%~{C_RESONANCE*100:.0f}% 之间",
        }
    return {
        "level": LEVEL_NONE,
        "reason": f"概念内涨停率 {c*100:.2f}% < {C_WATCH*100:.0f}%",
    }


def judge_v3(stat: Dict[str, Any]) -> Dict[str, Any]:
    """共振口径 v3：规模无关的富集倍数 + 超几何显著性（影子并行）。

    与 v2 的 ``judge`` 并列输出，**不替换**任何现有档位：先影子跑两周，
    回验脚本逐日对照，确认不漏不炸再切页面。返回里的 ``enr``/``z`` 是
    原始读数，页面与模型直接印，不在这里换算成别的单位。
    """
    m = int(stat.get("matched") or 0)
    n = int(stat.get("member_count") or 0)
    enr = stat.get("enrichment")
    z = stat.get("z_score")
    base = {"enr": enr, "z": z, "m": m, "n": n}

    if not n:
        return {"level": LEVEL_NONE, "reason": "概念成员表缺失", **base}
    if n < N_MIN_FOR_Z:
        return {
            "level": LEVEL_NONE,
            "reason": f"成分股 {n} 只 < {N_MIN_FOR_Z}，样本不足",
            **base,
        }
    if m < M_MIN_FOR_Z:
        return {
            "level": LEVEL_NONE,
            "reason": f"{m} 家涨停 < {M_MIN_FOR_Z}，绝对家数不够",
            **base,
        }
    if not isinstance(enr, (int, float)) or not isinstance(z, (int, float)):
        return {"level": LEVEL_NONE, "reason": "当日全市场无涨停，算不出基准", **base}

    if enr >= E_RESONANCE and z >= Z_RESONANCE:
        return {
            "level": LEVEL_RESONANCE,
            "reason": f"富集 {enr:.2f}× >= {E_RESONANCE:.1f}× 且 z={z:.2f} >= {Z_RESONANCE:.1f}",
            **base,
        }
    if enr >= E_WATCH or z >= Z_WATCH:
        return {
            "level": LEVEL_WATCH,
            "reason": (
                f"富集 {enr:.2f}×（线 {E_RESONANCE:.1f}×）/ "
                f"z={z:.2f}（线 {Z_RESONANCE:.1f}）未同时达标"
            ),
            **base,
        }
    return {
        "level": LEVEL_NONE,
        "reason": f"富集 {enr:.2f}× < {E_WATCH:.1f}× 且 z={z:.2f} < {Z_WATCH:.1f}",
        **base,
    }


def strength_breakdown(
    concept: str,
    members_doc: Dict[str, Any],
    limit_up_codes: Set[str],
) -> Dict[str, Dict[str, Any]]:
    """按关联强度分档统计；strength 未标注时全部落在 unknown 档。

    只用于呈现层分档，不参与共振判定。
    """
    out: Dict[str, Dict[str, Any]] = {}
    for level in STRENGTH_LEVELS:
        out[level] = concept_stats(concept, members_doc, limit_up_codes, levels=(level,))
    return out


def load_limit_up_rows(
    zt_dir: Optional[Path] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """逐日读涨停池的**完整行**（含换手、封单、首封、开板、连板）。

    ``load_limit_up_pools`` 只留代码集合，够算 m；筹码质量要用字段，
    所以另开一个入口，两边读同一批文件，不各自解析。
    """
    root = Path(zt_dir) if zt_dir else ZT_POOL_DIR
    out: Dict[str, List[Dict[str, Any]]] = {}
    if not root.is_dir():
        return out
    for path in sorted(root.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        date = str(doc.get("date") or path.stem)
        rows = [r for r in (doc.get("rows") or []) if isinstance(r, dict)]
        if date and rows:
            out[date] = rows
    return out


def load_limit_up_pools(zt_dir: Optional[Path] = None) -> Dict[str, Set[str]]:
    """逐日读涨停池，返回 {日期: 当日涨停代码集合}。

    概念口径的 m 靠「成分股 ∩ 涨停代码」算，不靠 lianban 的题材归类家数，
    所以必须拿到代码集合；缺某天就少一天，不补 0——补 0 会把「当天没采到」
    误读成「当天零家涨停」，把连续走势凭空打断。
    """
    root = Path(zt_dir) if zt_dir else ZT_POOL_DIR
    pools: Dict[str, Set[str]] = {}
    if not root.is_dir():
        return pools
    for path in sorted(root.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        date = str(doc.get("date") or path.stem)
        codes = limit_up_code_set(doc.get("rows") or [])
        if date and codes:
            pools[date] = codes
    return pools
