"""判断台账：每晚把三类判断落盘，次日回填，用来算命中率。

为什么要有：口径改一条、prompt 改一句，没有回填就无法归因。2026-11-26 晚报的
三类对 11-27 实际盘面是 主线 3/3、活跃 2/3、潜伏 0/3——这个数当时是手工对出来
的，现在每天自动生成。

存什么：连板网三张候选表（它给了什么）+ 我们模型的三类（我们判断了什么）+ 次日
回填（谁对了）。不存原始 payload：原始数据在源站，重放没有意义。

多大：11-26 那份三类 JSON 实测 1,405 B；模型三类按同样 9 条题材 19 只票约 4 KB；
回填约 1 KB。合计约 6.7 KB/日，250 个交易日约 1.7 MB/年。按月分片，一个月
140 KB 上下，grep 得动，不必上 gzip。

命中怎么算：一条题材的票里，次日有任意一只涨停，或该题材本身进了次日的主线追踪
（当日涨停 ≥2 的那张表），记为命中。两档都算，是因为读者按题材看——涨停在题材里
还是在题材外，对他是一件事。
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.request
from datetime import date as _date
from pathlib import Path
from typing import Any, Dict, List, Optional

from .zt_pool import normalize_rows as _normalize_zt_rows

# 测试与回放时可以指到别处；CI 里就是仓库下的 data/focus_ledger。
_DIR = Path(os.environ.get("HORIZON_LEDGER_DIR") or "data/focus_ledger")

# 规则版本号：同一个号对应同一套选股与三档参数。参数一改就升一位。
RULE_VERSION = 1

# 2026-12-07：这两行以前漏了。record() 里用了 logger.warning，但文件既没
# import logging 也没定义 logger，只要 AI 返回了三类判断就抛 NameError，
# 整个台账写不进去。异常又被 post_market 吞进 payload["errors"]，而那段
# 打印在调用之前，于是 12-04 起静默失败了三个交易日。
logger = logging.getLogger(__name__)

BUCKETS = ("主线", "活跃", "潜伏")


def _norm(text: Any) -> str:
    """去括号内容与空白：光刻机（胶）与 光刻机 是同一件事。"""
    raw = re.sub(r"[（(][^）)]*[）)]", "", str(text or ""))
    return re.sub(r"\s+", "", raw)


def _loose(text: Any) -> str:
    """页面 _theme_members / _loose 的同一条归一：去括号、间隔号与空白。"""
    return re.sub(r"[（）()·\s]", "", str(text or ""))


def _theme_members(payload: Dict[str, Any]) -> Dict[str, set]:
    """题材 -> 当日 theme_watch 成员名（_loose 归一）；取不到就是空表。"""
    out: Dict[str, set] = {}
    for card in payload.get("theme_watch") or []:
        if not isinstance(card, dict):
            continue
        theme = _loose(card.get("theme"))
        names = {
            _loose(m.get("name"))
            for m in card.get("members") or []
            if isinstance(m, dict) and m.get("name")
        }
        if theme and names:
            out[theme] = names
    return out


def _path(day: str) -> Path:
    return _DIR / f"{day[:7]}.jsonl"


def _read_month(month: str) -> List[Dict[str, Any]]:
    path = _DIR / f"{month}.jsonl"
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("date"):
            out.append(row)
    return out


def _write_month(month: str, rows: List[Dict[str, Any]]) -> None:
    _DIR.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=False) for r in rows)
    (_DIR / f"{month}.jsonl").write_text(body + ("\n" if body else ""), encoding="utf-8")


def _upsert(entry: Dict[str, Any]) -> Path:
    """同一天重跑时覆盖那一行，不追加第二条。"""
    month = str(entry["date"])[:7]
    rows = [r for r in _read_month(month) if r.get("date") != entry["date"]]
    rows.append(entry)
    rows.sort(key=lambda r: str(r.get("date") or ""))
    _write_month(month, rows)
    return _path(str(entry["date"]))


def _months_back(day: str, count: int = 2) -> List[str]:
    year, month = int(day[:4]), int(day[5:7])
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return out


def latest_before(day: str) -> Optional[Dict[str, Any]]:
    """最近一条早于 ``day`` 的记录。跨月时回看上一个月。"""
    best: Optional[Dict[str, Any]] = None
    for month in _months_back(day):
        for row in _read_month(month):
            if str(row.get("date") or "") < day and (
                best is None or str(row["date"]) > str(best["date"])
            ):
                best = row
    return best


def recent(days: int = 20) -> List[Dict[str, Any]]:
    """最近 ``days`` 条已回填的记录，按日期升序。"""
    months = _months_back(_date.today().isoformat(), 4)
    rows: List[Dict[str, Any]] = []
    for month in months:
        rows.extend(r for r in _read_month(month) if r.get("verify"))
    rows.sort(key=lambda r: str(r.get("date") or ""))
    return rows[-days:]


def _theme_hit(
    theme: Any,
    lines: List[Dict[str, Any]],
    zt_names: set,
    members: List[Dict[str, Any]],
) -> str:
    """这条题材次日算不算命中，返回依据；不命中返回空串。"""
    key = _norm(theme)
    if not key:
        return ""
    for line in lines:
        name = _norm(line.get("line"))
        if not name or not (key in name or name in key):
            continue
        # 主线追踪的口径是「当日涨停 ≥2 的那张表」。matrix 给的是全量产业线，
        # 0～1 家的线今天没走出来，不能记命中——12-10 回放里「医药生物」当日
        # 0 家涨停被记成命中，就是这个漏判。0～1 家继续往下查题材明细里的成员涨停。
        try:
            today = int(line.get("today") or 0)
        except (TypeError, ValueError):
            today = 0
        if today < 2:
            continue
        return f"进主线追踪（{line.get('today')} 家涨停）"
    for card in members:
        card_theme = _norm(card.get("theme"))
        if not card_theme or not (key in card_theme or card_theme in key):
            continue
        ups = [
            str(m.get("name") or "").strip()
            for m in card.get("members") or []
            if str(m.get("name") or "").strip() in zt_names
        ]
        if ups:
            return "题材内涨停 " + "、".join(ups[:3])
    return ""


def _theme_seen(
    theme: Any,
    lines: List[Dict[str, Any]],
    members: List[Dict[str, Any]],
) -> bool:
    """今天的数据里有没有这条线的任何痕迹。

    有痕迹而没命中，是「未成立」；连痕迹都没有（题材名今天压根不在主线追踪里、
    也不在题材明细里），是「无样本」——把它算进未成立，会把改名、换口径造成的
    对不上记成判断错了。
    """
    key = _norm(theme)
    if not key:
        return False
    for line in lines:
        name = _norm(line.get("line"))
        if name and (key in name or name in key):
            return True
    for card in members:
        card_theme = _norm(card.get("theme"))
        if card_theme and (key in card_theme or card_theme in key):
            return True
    return False


# 题材别名：模型写下的说法 → 盘面分类里可能的名字。
# 只放已经确认过的等价关系，不做同义词扩展：映射越宽，越多不相干的题材会被判成
# 「对得上」，那比判成「尚需对齐」更糟。键与值都按 _norm 归一后的写法。
# 2026-12-12 用户确认：虚拟人就是数字人，属同一条线；题材库里没有这两个名字，
# 最贴近的条目是「元宇宙概念」「AIGC概念」。
_THEME_ALIASES = {
    "虚拟人": ("数字人", "虚拟数字人", "元宇宙", "AIGC"),
    "数字人": ("虚拟人", "虚拟数字人", "元宇宙", "AIGC"),
}

# 题材库就是盘面分类的名单：名字在里面找不到，拿这条线去比涨停池本来就比不出
# 结果。这里只读名单，不读成员（成员每天在变，名单相对稳定）。
_POOL_PATH = Path(__file__).resolve().parents[2] / "data" / "theme_pool" / "pool.json"
_POOL_NORMS: Optional[List[str]] = None
_POOL_TRIED = False


def _theme_pool_norms() -> Optional[List[str]]:
    """题材库里的题材名（已归一）。读不到返回 None，与「读到了但是空的」区分开。"""
    global _POOL_NORMS, _POOL_TRIED
    if _POOL_TRIED:
        return _POOL_NORMS
    _POOL_TRIED = True
    try:
        doc = json.loads(_POOL_PATH.read_text(encoding="utf-8"))
        norms = [_norm(name) for name in (doc.get("themes") or {})]
        _POOL_NORMS = [n for n in norms if n] or None
    except Exception as exc:  # noqa: BLE001 - 名字对不齐只是少一个分支
        logger.warning("Theme pool unavailable for name alignment: %s", exc)
        _POOL_NORMS = None
    return _POOL_NORMS


def _theme_keys(theme: Any) -> List[str]:
    """题材名的候选集合：原名 + 已确认的别名，都按 _norm 归一。"""
    key = _norm(theme)
    if not key:
        return []
    keys = [key]
    for alias in _THEME_ALIASES.get(key, ()):
        alias_key = _norm(alias)
        if alias_key and alias_key not in keys:
            keys.append(alias_key)
    return keys


def _name_aligned(theme: Any) -> Optional[bool]:
    """这条题材的名字，在题材库里有没有对应物。

    判 no_sample 时，「成员票没涨停」是确定的；但名字本身对不上分类时，
    「今天没炒」就不成立——是没得比。返回 None 表示取不到题材库，调用方
    不写这个字段，页面回落原来的说法，不猜 True。

    别名只在这里用，不动 _theme_seen()：那边问的是「当天数据里有没有这条线
    的痕迹」，把别名塞进去会把「元宇宙进主线追踪」算成「虚拟人有痕迹」，从而
    把状态从 no_sample 改成 miss——那是判定逻辑变更，另立事项。
    """
    keys = _theme_keys(theme)
    norms = _theme_pool_norms()
    if not keys or not norms:
        return None
    return any(k in name or name in k for k in keys for name in norms)


def _name_code_map() -> Dict[str, str]:
    """全 A 股名称→代码（data/stock_codes.json），取不到返回空表。"""
    path = Path(__file__).resolve().parent.parent.parent / "data" / "stock_codes.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        rows = doc.get("rows") or {}
        return {str(k).replace(" ", ""): str(v.get("code") or "").strip() for k, v in rows.items()
                if isinstance(v, dict) and str(v.get("code") or "").strip()}
    except Exception:  # noqa: BLE001 - 缺表时市值留空，不阻断台账
        logger.warning("stock_codes.json unreadable; market cap left empty")
        return {}


def _fetch_float_mv(codes: List[str], timeout: float = 12.0) -> Dict[str, float]:
    """腾讯行情批量取当日流通市值（亿元），字段 44；失败返回空表。"""
    uniq = sorted({c for c in codes if len(c) == 6 and c.isdigit()})
    out: Dict[str, float] = {}
    for i in range(0, len(uniq), 60):
        batch = uniq[i:i + 60]
        q = ",".join(("sh" if c.startswith("6") else "bj" if c.startswith(("4", "8", "92")) else "sz") + c
                     for c in batch)
        try:
            req = urllib.request.Request("https://qt.gtimg.cn/q=" + q, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                text = resp.read().decode("gbk", "replace")
        except Exception as exc:  # noqa: BLE001 - 行情失败只留空并告警
            logger.warning("float_mv fetch failed: %s", exc)
            continue
        for line in text.split(";"):
            if '"' not in line:
                continue
            fields = line.split('"')[1].split("~")
            if len(fields) > 45 and len(str(fields[2])) == 6:
                try:
                    out[str(fields[2])] = round(float(fields[44]), 2)
                except (TypeError, ValueError):
                    continue
    return out


def _fetch_quotes(codes: List[str], timeout: float = 12.0) -> Dict[str, Dict[str, Any]]:
    """腾讯行情批量取当日最新价与涨跌幅（字段 3/32）；失败返回空表。"""
    uniq = sorted({c for c in codes if len(c) == 6 and c.isdigit()})
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(uniq), 60):
        batch = uniq[i:i + 60]
        q = ",".join(("sh" if c.startswith("6") else "bj" if c.startswith(("4", "8", "92")) else "sz") + c
                     for c in batch)
        try:
            req = urllib.request.Request("https://qt.gtimg.cn/q=" + q, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                text = resp.read().decode("gbk", "replace")
        except Exception as exc:  # noqa: BLE001
            logger.warning("quote fetch failed: %s", exc)
            continue
        for line in text.split(";"):
            if '"' not in line:
                continue
            fields = line.split('"')[1].split("~")
            if len(fields) > 32 and len(str(fields[2])) == 6:
                try:
                    out[str(fields[2])] = {"price": round(float(fields[3]), 2), "pct": round(float(fields[32]), 2)}
                except (TypeError, ValueError):
                    continue
    return out


def record(payload: Dict[str, Any], day: str, read: Optional[Dict[str, Any]]) -> Optional[Path]:
    """落当天这一份：连板网三张表 + 模型三类。读不到模型输出也照落，留空即可。"""
    focus = (read or {}).get("focus") or {}
    # 每只票的 60 日位置在晚报里已经算好：面板票用源站原值，其余按日线现算，
    # 落在 payload["focus_pos"]。此前 model 三档只落名字，早报拿到的是一张没有
    # 位置的名单，分不出「还在低位」与「已经涨到高位」。这里补两列；取不到的
    # 留空串，与 lianban 三档的写法一致——空表示没有这个数，不是 0。
    pos = payload.get("focus_pos") or {}
    name_code = _name_code_map()
    member_map = _theme_members(payload)
    model: Dict[str, List[Dict[str, Any]]] = {}
    for bucket in BUCKETS:
        rows = []
        for item in focus.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            theme = str(item.get("theme") or "").strip()
            if not theme:
                continue
            stocks = []
            for s in item.get("stocks") or []:
                if not isinstance(s, dict):
                    continue
                name = str(s.get("name") or "").strip()
                if not name:
                    continue
                hit = pos.get(name.replace(" ", "")) or {}
                code = str(s.get("code") or name_code.get(name.replace(" ", ""), "")).strip()
                stocks.append(
                    {
                        "name": name,
                        "code": code,
                        "role": str(s.get("role") or "").strip(),
                        "gain60": str(hit.get("gain60") or "").strip(),
                        "from_high60": str(hit.get("from_high") or "").strip(),
                    }
                )
            # 与页面同一条规则：主线/活跃的票必须是该题材当日 theme_watch 成员；
            # 主线里只有补涨的题材不在「明日关注·主线」展示（只出现在「主线低位补涨」），
            # 回验不计入推荐分母（2026-12-15 审计 P1-8：12-14 电力被并进推荐凑成 9 个）。
            allowed = member_map.get(_loose(theme))
            if allowed is not None and bucket in ("主线", "活跃"):
                kept = []
                for s in stocks:
                    if bucket == "主线" and s.get("role") == "补涨":
                        kept.append(s)
                    elif _loose(s.get("name")) in allowed:
                        kept.append(s)
                stocks = kept
            shown = bool(stocks)
            if bucket == "主线":
                shown = any(str(s.get("role") or "").strip() != "补涨" for s in stocks)
            rows.append(
                {
                    "theme": theme,
                    # 页面没展示的题材不存 signal，避免次日回验引用了页面上不存在的原话
                    "signal": str(item.get("signal") or "").strip() if shown else "",
                    "stocks": stocks,
                    "shown": shown,
                }
            )
        if rows:
            model[bucket] = rows

    # 台账的档位全靠晚报 payload 里的 role 字段，缺了就落空串，早报那边只能
    # 当成非补涨。补涨是四档里权重最高的一档（重复×2.2），空了就等于这一档
    # 静默消失，而日志里看不出来。这里每次落盘都打一行分布，便于区分「本周
    # 真没有补涨」和「晚报没打标」。
    role_counts: Dict[str, int] = {}
    for rows in model.values():
        for row in rows:
            for stock in row["stocks"]:
                label = stock["role"] or "未标"
                role_counts[label] = role_counts.get(label, 0) + 1
    if role_counts:
        logger.warning("Focus roles: %s", role_counts)
        if not role_counts.get("补涨"):
            logger.warning(
                "Focus roles: 本次晚报一只补涨都没标，台账补涨档为空"
            )

    lianban: Dict[str, List[Dict[str, Any]]] = {}
    for label, block in (payload.get("filter") or {}).items():
        rows = [
            {
                "name": str(r.get("name") or "").strip(),
                "code": str(r.get("code") or "").strip(),
                "sector": str(r.get("sector") or "").strip(),
                "gain60": str(r.get("gain60") or "").strip(),
                "from_high60": str(r.get("from_high60") or "").strip(),
            }
            for r in (block or {}).get("rows") or []
            if str(r.get("name") or "").strip()
        ]
        if rows:
            lianban[label] = rows

    # 监管异动：晚报当天已经从早盘页取到（parse_alerts），并带 snapshot 日期校验。
    # 早报 09:45 跑的时候早盘页还没定版，只能读晚报这一份；落进台账，早报就不必
    # 再去外部信源查一遍。snapshot 对不上当天的一律不收——宁可这一栏空着，也不要
    # 把上一交易日的名单当成今天的。
    risk: List[Dict[str, Any]] = []
    regulatory = payload.get("regulatory") or {}
    if str(regulatory.get("snapshot") or "") == day:
        for item in regulatory.get("items") or []:
            name = str(item.get("name") or "").strip() if isinstance(item, dict) else ""
            if not name:
                continue
            risk.append(
                {
                    "name": name,
                    "kind": str(item.get("kind") or "").strip(),
                    "boards": item.get("boards"),
                }
            )

    # 当日流通市值（亿元）：给「推荐票市值中位数」用，只写当日实时值，不回溯历史。
    all_codes = [str(s.get("code") or "") for rows in model.values() for r in rows for s in r["stocks"]]
    for rows in lianban.values():
        all_codes.extend(str(r.get("code") or "") for r in rows)
    mv_map = _fetch_float_mv(all_codes)
    for rows in model.values():
        for r in rows:
            for s in r["stocks"]:
                mv = mv_map.get(str(s.get("code") or ""))
                if mv is not None:
                    s["float_mv"] = mv
    for rows in lianban.values():
        for r in rows:
            mv = mv_map.get(str(r.get("code") or ""))
            if mv is not None:
                r["float_mv"] = mv
    if all_codes and not mv_map:
        logger.warning("float_mv empty for %d codes", len(all_codes))
    # 推荐票排序实际读取市值档权重（由 market_cap_loop 前一晚写入；失败保持原顺序）。
    try:
        from . import market_cap_loop
        _w = market_cap_loop.load_weights()
        for rows in model.values():
            market_cap_loop.sort_stocks(rows, _w)
    except Exception as exc:  # noqa: BLE001
        logger.warning("market cap weights skipped: %s", exc)

    if not lianban and not model:
        return None
    return _upsert(
        {"date": day, "rule_version": RULE_VERSION, "lianban": lianban, "model": model, "risk": risk, "verify": None}
    )


def _concept_zt_names(
    theme: Any, zt_rows: List[Dict[str, Any]], concepts: Dict[str, Any]
) -> List[str]:
    """涨停池里属于这条题材的票：按个股概念索引反查（与题材库同一套归一）。"""
    key = _norm(theme)
    if not key or not concepts:
        return []
    out: List[str] = []
    for r in zt_rows:
        code = str(r.get("code") or "").strip()
        info = concepts.get(code) or {}
        labels: List[str] = []
        if isinstance(info, dict):
            labels.extend(str(x) for x in (info.get("themes") or []) if x)
            for c in info.get("concepts") or []:
                if isinstance(c, dict) and c.get("name"):
                    labels.append(str(c.get("name")))
                elif isinstance(c, str):
                    labels.append(c)
        elif isinstance(info, list):
            labels.extend(str(x) for x in info if x)
        if any(k and (key == k or key in k or k in key) for k in (_norm(x) for x in labels)):
            name = str(r.get("name") or "").strip()
            if name and name not in out:
                out.append(name)
    return out


def _theme_zt_detail(
    theme: Any,
    lines: List[Dict[str, Any]],
    zt_rows: List[Dict[str, Any]],
    zt_names: set,
    members: List[Dict[str, Any]],
    concepts: Dict[str, Any],
) -> Dict[str, Any]:
    """按当日涨停池逐题材计数：题材涨停家数、进主线追踪家数、题材内涨停名单。"""
    key = _norm(theme)
    if not key:
        return {"count": 0, "line_count": 0, "names": [], "line_hit": False}
    line_count = 0
    for line in lines:
        name = _norm(line.get("line"))
        if not name or not (key in name or name in key):
            continue
        try:
            today = int(line.get("today") or 0)
        except (TypeError, ValueError):
            today = 0
        line_count = max(line_count, today)
    # 2026-12-18 审计 P1-4：兑现计数统一取主线追踪口径（矩阵当日家数；矩阵没列时
    # 用题材库成员里的涨停票数）；同花顺概念口径只作参考另记 ths_count，
    # 不再并进 names/count，避免同一页对同一题材给出 3 家与 4 家两个数。
    names: List[str] = []
    for card in members:
        card_theme = _norm(card.get("theme"))
        if not card_theme or not (key in card_theme or card_theme in key):
            continue
        for m in card.get("members") or []:
            nm = str(m.get("name") or "").strip()
            if nm and nm in zt_names and nm not in names:
                names.append(nm)
    ths_names = [nm for nm in _concept_zt_names(theme, zt_rows, concepts)]
    # 主线追踪列了这条线：家数以矩阵为准（与主线追踪同一份数），名单也必须是
    # 同一批票；名单条数与矩阵家数对不上时只写家数、不列名单，避免「3 家」
    # 后面跟 4 个名字。矩阵没列的题材才回退到涨停名单计数，并标明口径来源。
    if line_count:
        basis = "line"
        out_names = names if len(names) == line_count else []
        count = line_count
    elif names:
        basis = "library"
        out_names, count = names, len(names)
    elif ths_names:
        basis = "ths"
        out_names, count = list(ths_names), len(ths_names)
    else:
        basis = ""
        out_names, count = [], 0
    return {
        "count": count,
        "line_count": line_count,
        "names": out_names,
        "line_hit": line_count >= 2,
        "ths_count": len(ths_names),
        "basis": basis,
    }


def verify(payload: Dict[str, Any], day: str) -> Optional[Path]:
    """把上一条记录回填：拿今天的涨停池与主线追踪，判它昨天说的中没中。"""
    prev = latest_before(day)
    if not prev or prev.get("verify"):
        return None
    lines = (payload.get("matrix") or {}).get("lines") or []
    # 2026-12-17 审计 P0-2：东财 pool 返回的是短字段（c/n/...），原先只读 name
    # 得到空集合，导致 Web3.0、减速器这类不在主线追踪里的题材全被判「无样本」。
    zt_rows = _normalize_zt_rows(payload.get("em_zt") or [])
    zt_names = {
        str(r.get("name") or "").strip()
        for r in zt_rows
        if str(r.get("name") or "").strip()
    }
    members = (payload.get("extra") or {}).get("theme_members") or []
    concepts = payload.get("concepts") or {}
    zt_boards = {str(r.get("name") or "").strip(): r.get("boards") for r in zt_rows}
    name_code = _name_code_map()
    want: List[str] = []
    for _rows in (prev.get("model") or {}).values():
        for _row in _rows:
            if isinstance(_row, dict) and _row.get("shown") is not False:
                for _s in _row.get("stocks") or []:
                    if isinstance(_s, dict):
                        _c = str(_s.get("code") or name_code.get(str(_s.get("name") or "").strip()) or "")
                        if _c:
                            want.append(_c)
    quotes = _fetch_quotes(want)
    if want and not quotes:
        logger.warning("verify quotes empty for %d codes", len(want))
    verdicts = []
    for bucket, rows in (prev.get("model") or {}).items():
        for row in rows:
            if not isinstance(row, dict):
                continue
            # 页面未展示的题材（如只在「主线低位补涨」出现的补涨票）不进入推荐兑现统计。
            if row.get("shown") is False:
                continue
            theme = row.get("theme")
            detail = _theme_zt_detail(theme, lines, zt_rows, zt_names, members, concepts)
            stock_names = [
                str(s.get("name") or "").strip()
                for s in row.get("stocks") or []
                if isinstance(s, dict) and str(s.get("name") or "").strip()
            ]
            member_ups = [nm for nm in stock_names if nm in zt_names]
            theme_names = list(detail["names"])
            theme_count = int(detail["count"] or 0)
            stock_hit = bool(member_ups)
            theme_hit = theme_count >= 2 or bool(detail["line_hit"])
            why_bits: List[str] = []
            if member_ups:
                why_bits.append("推荐成员涨停：" + "、".join(member_ups[:3]))
            ths_count = int(detail.get("ths_count") or 0)
            basis = str(detail.get("basis") or "")
            if theme_names:
                label = {"line": "主线追踪口径", "library": "涨停池口径", "ths": "同花顺概念口径"}.get(
                    basis, "涨停池口径"
                )
                why = (
                    f"题材当日 {theme_count} 家涨停（{label}："
                    + "、".join(theme_names[:5])
                    + "）"
                )
                if ths_count and basis != "ths":
                    why += f"；同花顺概念口径 {ths_count} 家（仅参考）"
                why_bits.append(why)
            elif detail["line_hit"]:
                why_bits.append(f"进主线追踪（{detail['line_count']} 家涨停）")
            elif ths_count:
                why_bits.append(f"同花顺概念口径 {ths_count} 家（仅参考）")
            why = "；".join(why_bits)
            hit = bool(stock_hit or theme_hit or theme_names)
            if hit:
                status = "hit"
            elif _theme_seen(theme, lines, members):
                status = "miss"
            else:
                status = "no_sample"
            if stock_hit and theme_hit:
                layer = "全部兑现"
            elif theme_hit:
                layer = "部分兑现（题材兑现，个股未兑现）"
            elif stock_hit:
                layer = "个股兑现"
            elif theme_names:
                layer = "部分兑现（题材有涨停，未成板块效应）"
            elif hit:
                layer = "部分兑现"
            else:
                layer = "未兑现"
            verdict = {
                "bucket": bucket,
                "theme": theme,
                # 昨日晚报写下的「什么条件下才算启动」：核验时一并印出来，
                # 读者才知道未成立的是哪一句话没兑现，而不是只看到一个题材名。
                "signal": str(row.get("signal") or "").strip(),
                "stocks": [
                    {
                        "name": str(s.get("name") or "").strip(),
                        "role": str(s.get("role") or "").strip(),
                        "code": str(s.get("code") or name_code.get(str(s.get("name") or "").strip()) or ""),
                        "pct": (quotes.get(str(s.get("code") or name_code.get(str(s.get("name") or "").strip()) or "")) or {}).get("pct"),
                        "limit_up": str(s.get("name") or "").strip() in zt_names,
                        "boards": zt_boards.get(str(s.get("name") or "").strip()),
                    }
                    for s in row.get("stocks") or []
                    if isinstance(s, dict) and str(s.get("name") or "").strip()
                ],
                "hit": hit,
                "status": status,
                "why": why,
                # 两层兑现：题材当日涨停家数、推荐成员是否涨停（2026-12-17 审计 P0-2/P1-4）。
                "theme_zt_count": theme_count,
                "theme_zt_names": theme_names,
                "member_ups": member_ups,
                "stock_hit": stock_hit,
                "theme_hit": bool(theme_hit),
                "layer": layer,
            }
            if status == "no_sample":
                # 名字对不上盘面分类时，拿它比涨停池本来就比不出结果：这不是
                # 「今天没炒」，是「今天没得比」。取不到题材库就不写这个字段。
                aligned = _name_aligned(theme)
                if aligned is not None:
                    verdict["name_aligned"] = aligned
            verdicts.append(verdict)
    prev["verify"] = {"checked_on": day, "verdicts": verdicts}
    return _upsert(prev)


def stats(days: int = 20) -> Dict[str, Dict[str, int]]:
    """``{bucket: {hit, total}}``，只统计已经回填过的记录。"""
    agg: Dict[str, Dict[str, int]] = {}
    for entry in recent(days):
        for row in (entry.get("verify") or {}).get("verdicts") or []:
            bucket = str(row.get("bucket") or "")
            if bucket not in BUCKETS:
                continue
            cell = agg.setdefault(bucket, {"hit": 0, "total": 0})
            cell["total"] += 1
            if row.get("hit"):
                cell["hit"] += 1
    return agg
