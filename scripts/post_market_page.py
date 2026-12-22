#!/usr/bin/env python3
"""The evening brief's page: one self-contained document, worn by a phone.

Split out of post_market.py because the page and the data have different
failure modes and different readers: this half is only HTML, and every number
in it arrives already computed. The one exception is the model's watch list,
which is text the model wrote — it is rendered as written, never recomputed.

    from post_market_page import render_html
"""

from __future__ import annotations

import html as _html
import json
import re
import sys
from typing import Any, Dict, List, Tuple

import catalysts
from lianban_extra import EXTRA_CSS, high_position, render_sections
from renqi import window_ready


def _esc(value: Any) -> str:
    # 2026-12-21 验收：全角字母数字统一半角展示（「粤宏远Ａ」→「粤宏远A」）。
    raw = str(value if value is not None else "")
    raw = "".join(
        chr(ord(c) - 0xFEE0)
        if ("０" <= c <= "９" or "Ａ" <= c <= "Ｚ" or "ａ" <= c <= "ｚ")
        else c
        for c in raw
    )
    return _html.escape(raw)


_FIELD_WORDS = [
    ("third_party_review", "第三方复盘"),
    ("next_day_base_rate", "次日基准率"),
    ("breadth_history", "市场宽度历史"),
    ("industry_lines", "产业线数据"),
    ("theme_watch", "题材监控"),
    ("pct_rank_60d", "60日分位"),
    ("peak_10d", "10日峰值"),
    ("delta_1d", "单日变化"),
    ("delta_3d", "3日变化"),
    ("recent5", "近5日"),
    ("limit_up", "涨停家数"),
    ("above_ma20", "站上20日线"),
    ("from_high", "60日高点"),
    ("gain60", "60日涨幅"),
    ("vol_ud", "量比"),
    ("streak", "连续天数"),
    ("relay", "连板接力"),
    ("flows", "板块资金"),
    ("board_flow", "资金流向近期趋势"),
    ("lhb", "龙虎榜"),
    ("members", "成分股"),
    ("candidates", "候选股"),
    ("lianban.net", "第三方信源"),
    ("连板网", "第三方信源"),
]


def _plain(text: Any) -> str:
    """把模型爱写的字段名翻成读者能懂的业务词。

    模型照着输入 JSON 的键名复述（``industry_lines``、``limit_up=6``），
    读者看到的是代码而不是判断。prompt 已要求它说人话，这里再做一层兜底：
    它不听话时，渲染层不能把字段名原样端上去。
    """
    s = str(text if text is not None else "")
    if not s:
        return ""
    for key, word in _FIELD_WORDS:
        s = re.sub(r"(?<![A-Za-z_])" + re.escape(key) + r"(?![A-Za-z_])", word, s)
    s = re.sub(r"(?<![A-Za-z_])board(?=\s*=)", "连板高度", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s*=\s*", "为", s)
    s = re.sub(r"连板高度为(\d+)连板", r"\1连板", s)
    return s


def _poem_text(raw: Any) -> str:
    """诗句只留本体：去掉《题名》、引号与作者署名，其余原样。"""
    text = str(raw or "").strip()
    text = re.sub(r"^《[^》]{1,20}》\s*", "", text)
    text = text.strip().strip("「」“”\"'《》")
    text = re.sub(r"[（(][^）)]{0,20}[）)]\s*$", "", text).strip()
    # 整首绝句四句连写，模型可能带换行或空格；页面按句自己断行，这里先压平。
    return re.sub(r"\s+", "", text)[:48]


def _poem_lines(poem: str) -> List[str]:
    """按句切开，每两句一行：四句诗排四行会把开篇撑到半屏。"""
    parts = [x for x in re.findall(r"[^，。！？；]+[，。！？；]?", poem) if x.strip()]
    if len(parts) <= 1:
        return [poem] if poem else []
    return ["".join(parts[i : i + 2]) for i in range(0, len(parts), 2)]


def _poem_from(raw: Any) -> str:
    """出处只留《诗名》：作者与年份各有自己的字段，这里不许混进来。"""
    text = str(raw or "").strip().strip("「」“”\"'")
    text = re.sub(r"^[-—–~·\s]+", "", text)
    # 老回复把「《登高》· 杜甫」写在同一项里，作者交给 _poem_by，这里只取题名。
    text = text.split("·")[0].split("，")[0].strip()
    hit = re.search(r"《([^》]{1,20})》?", text)
    if hit:
        return f"《{hit.group(1)}》"
    text = text.strip("《》").strip()
    return f"《{text}》" if text else ""


def _poem_year(raw: Any) -> str:
    """创作年份：只要四位数字，补一个「年」；拿不准就是空，不猜。"""
    hit = re.search(r"(\d{3,4})", str(raw or ""))
    return f"{hit.group(1)}年" if hit else ""


def _poem_by(raw: Any) -> str:
    """诗人（朝代）：半角括号统一成全角。"""
    text = str(raw or "").strip().strip("「」“”\"'")
    text = re.sub(r"^[-—–~\s]+", "", text)
    text = text.replace("(", "（").replace(")", "）")
    return text[:20]


def _dissent_view(dis: Any) -> Dict[str, Any]:
    """把模型的 dissent 归一成 {checks, summary}，渲染层只面对一种形状。

    新契约是对象；老回复是字符串或 {agree, disagree}，三种都要能读。字符串
    一律当 summary、checks 留空，页面据此回落到单段——不因为模型没按结构
    输出就整节消失。
    """
    if isinstance(dis, dict):
        checks = []
        for c in dis.get("checks") or []:
            if not isinstance(c, dict):
                continue
            claim = str(c.get("claim") or "").strip()
            if not claim:
                continue
            verdict = str(c.get("verdict") or "").strip()
            # 「它没说」对读者没有信息量：这一条不渲染，也不占一行位置。
            if any(k in verdict for k in ("没说", "没提", "未提", "未覆盖", "未涉及", "未说明", "未给出")):
                continue
            checks.append(
                {
                    "claim": _plain(claim),
                    "verdict": _plain(verdict),
                    "basis": _plain(c.get("basis")),
                }
            )
        summary = _plain(
            dis.get("summary") or dis.get("disagree") or dis.get("agree") or ""
        ).strip()
        return {"checks": checks, "summary": summary}
    return {"checks": [], "summary": str(dis or "").strip()}


def _dissent_html(dis: Dict[str, Any]) -> str:
    """逐条核对按「异 / 同」分组，每条上面是它说的、下面是我们查到的。

    原先是三列并排：标记、它说、我们查到，后两列各分到一半宽度，长句子在
    窄栏里读一半就断。分组之后每条独占整行宽度，先看它说了什么、再看数据
    怎么说，同与异的对照反而更清楚。
    """
    groups: Dict[str, list] = {"diff": [], "same": []}
    for c in dis.get("checks") or []:
        verdict = c.get("verdict") or ""
        # 契约写的是「同／异／它没说」，但模型会写「不同」「未覆盖」这类变体；
        # 按关键词判而不是按首字，避免「不同」被归到「同」。
        if "异" in verdict or "不同" in verdict:
            groups["diff"].append(c)
        else:
            groups["same"].append(c)
    blocks = []
    for key, label in (("diff", "异"), ("same", "同")):
        rows = groups[key]
        if not rows:
            continue
        items = "".join(
            f"<div class='ditem'><p class='dc'>{_esc(c.get('claim') or '')}</p>"
            f"<p class='db'>{_esc(c.get('basis') or '')}</p></div>"
            for c in rows
        )
        blocks.append(
            f"<div class='dgroup'><p class='dgh dgh-{key}'>{label}</p>{items}</div>"
        )
    # 结语不再渲染：读者要的是逐条核对，一句总结只是把清单又概括一遍，
    # 而且容易写成「它缺乏数据支撑」这类无法核对的话。summary 仍留在
    # _dissent_view 的返回里，只给日志看长度，不上页面。
    if not blocks:
        return ""
    return f"<h3>与第三方复盘结论对比</h3><div class='dissent'>{''.join(blocks)}</div>"


# 可转债与可交换债的代码段：沪市 11x / 132，深市 12x。龙虎榜「净买额前 15」
# 里混进转债，读者没法跟个股比涨跌幅，也看不出它属于哪条线。
_BOND_PREFIX = ("110", "111", "113", "118", "132", "123", "127", "128")


def _is_bond(code: Any) -> bool:
    return str(code or "").strip().startswith(_BOND_PREFIX)


def _num(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    return str(int(number)) if number == int(number) else f"{number:.1f}"


# 面板标签 → kpi 字段 → 今日值单位 → 变化量单位
_PANEL_FIELDS = (
    ("涨停", "limit_up", "", ""),
    ("跌停", "limit_down", "", ""),
    ("连板", "lianban", "", ""),
    ("最高板", "max_board", "板", "板"),
    ("封板率（封板/触及）", "seal_rate_pct", "%", "点"),
)


def _panel_fix(payload: Dict[str, Any]) -> None:
    """把盘面条的「较昨日」改成东财口径重算。

    六个数字已经换成东财，而这一行仍是源站卡片的原文：11-27 卡片印连板 24，
    同一行写「+15（昨 14）」——14+15=29，读者怎么算都不平。这里按东财今日值与
    东财上一交易日重写 value/sub，_panel_html 据此反算昨值，两套数不再并排。
    拿不到上一交易日就清空 sub，整行不印：宁可不印，不印对不上的。
    """
    rows = (payload.get("extra") or {}).get("panel") or []
    if not rows:
        return
    kpi = payload.get("kpi") or {}
    prev = payload.get("breadth_prev") or {}
    for row in rows:
        name = str(row.get("label") or "").replace(" ", "")
        if name == "新高/新低63日":
            # 源站的 63/2 没单位，读者不知道哪个是新高的家数。
            hit = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", str(row.get("value") or ""))
            if hit:
                row["value"] = f"{hit.group(1)} 家 / {hit.group(2)} 家"
            continue
        if name == "炸板":
            today, before = kpi.get("zhaban"), prev.get("zhaban")
            up_t, up_p = kpi.get("limit_up"), prev.get("limit_up")
            if None in (today, before, up_t, up_p) or not (up_t + today) or not (up_p + before):
                row["sub"] = ""
                continue
            row["value"] = _num(today)
            row["sub"] = (
                f"率 {today / (up_t + today) * 100:.1f}% · "
                f"昨 {before / (up_p + before) * 100:.1f}%"
            )
            continue
        for label, field, unit, delta_unit in _PANEL_FIELDS:
            if name != label:
                continue
            today, before = kpi.get(field), prev.get(field)
            if today is None or before is None:
                row["sub"] = ""
                break
            delta = float(today) - float(before)
            row["value"] = f"{_num(today)}{unit}"
            # 变化为 0 时印「较前值 +0板」是噪音，直接写持平。
            row["sub"] = "较前值 " + ("持平" if not delta else f"{delta:+g}{delta_unit}")
            break


_BADGE = re.compile(r"^(?P<base>[^（(]+)[（(]对应当日题材\s*(?P<ref>[^）)]+)[）)]\s*$")


def _strip_badge(theme: str) -> str:
    """蓄势题材后面那句「（对应当日题材 X）」只在真同义时保留。

    11-27 出现「快递概念（对应当日题材 先进封装）」，两个词一个字都不重，
    是模型硬套的；这种括号只会误导，去掉。
    """
    text = str(theme or "").strip()
    hit = _BADGE.match(text)
    if not hit:
        return text
    base, ref = hit.group("base").strip(), hit.group("ref").strip()
    if base and ref and (base in ref or ref in base or len(set(base) & set(ref)) >= 2):
        return text
    return base


def _theme_members(payload: Dict[str, Any]) -> Dict[str, set]:
    """题材 → 当日逐只成员。用来挡「活跃」里硬凑进来的票。"""
    out: Dict[str, set] = {}
    for card in payload.get("theme_watch") or []:
        theme = str(card.get("theme") or "")
        names = {
            _loose(m.get("name"))
            for m in (card.get("members") or [])
            if str(m.get("name") or "").strip()
        }
        if theme and names:
            out[_loose(theme)] = names
    return out


def _catalyst_html(payload: Dict[str, Any]) -> str:
    """今日催化：盘中的政策与产业消息，命中题材的挂当日涨幅。"""
    doc = payload.get("catalysts")
    if not doc:
        # post_market 还没把这一步接进来时（或单测里），页面自己取一次；
        # 取不到就整块不印，不影响其余内容。
        extra = payload.get("extra") or {}
        try:
            doc = catalysts.collect(
                str((payload.get("kpi") or {}).get("date") or ""),
                extra.get("strength_em") or extra.get("strength") or [],
            )
        except Exception as exc:  # noqa: BLE001 - 少一块不该让页面失败
            print(f"catalysts unavailable: {exc}", file=sys.stderr)
            return ""
    return catalysts.render_html(doc)


def _pct_class(raw: str) -> str:
    text = str(raw or "").strip()
    if text.startswith("+"):
        return "up"
    if text.startswith("-"):
        return "down"
    return ""


def _state_class(state: str) -> str:
    return {
        "扩散": "up",
        "新上榜": "up",
        "过热": "hot",
        "收缩": "down",
        "缺席": "mute",
    }.get(state, "mute")


_PAGE_CSS = """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:#606c71;
  font:17px/1.75 "Open Sans","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
.page-header{color:#fdf1e0;text-align:center;background-color:#7a3b1e;
  background-image:linear-gradient(120deg,#5b2c14,#a85a24);
  padding:38px 20px 32px;padding-top:calc(38px + env(safe-area-inset-top))}
.project-name{margin:0 0 8px;font-size:23px;font-weight:600;letter-spacing:.2px;line-height:1.3;word-break:keep-all}
.page-header .project-tagline{margin:0;font-size:14px;font-weight:400;color:rgba(253,241,224,.85);letter-spacing:.3px}
main{max-width:680px;margin:0 auto;padding:22px 18px calc(44px + env(safe-area-inset-bottom))}
main h2{margin:32px 0 12px;font-size:19px;font-weight:600;color:#a1521a;line-height:1.4}
main h2:first-child{margin-top:6px}
p{margin:0 0 1em}
.lede{margin:0 0 20px;color:#4c5866}
a{color:#a1521a;text-decoration:none}
.read{border-left:3px solid #c97a33;padding:2px 0 2px 14px}
.read p:last-child{margin-bottom:0}
.read .verdict{font-size:19px;line-height:1.5;font-weight:600;color:#22313f;margin:0 0 14px}
.read .resonance-verdict{font-size:15px;line-height:1.75;font-weight:600;color:#22313f;margin:8px 0 14px;padding:10px 12px;background:#faf6f0;border-radius:4px}
.read.poem-block{margin:0 0 18px;border-left:0;padding-left:0}
.read.verdict-block{margin:0 0 20px}
.read .poem{text-align:center;font-size:19px;line-height:1.6;letter-spacing:.1em;color:#a8663a;font-weight:600;margin:0 0 8px}
.read .poem-from{text-align:center;font-size:13px;line-height:1.75;letter-spacing:.04em;color:#a8663a;margin:0 0 2px}
.read h3{margin:16px 0 6px;font-size:15px;font-weight:600;color:#a1521a;letter-spacing:.2px}
.read h3:first-of-type{margin-top:0}
.read .tag{margin-right:6px}
.read .dissent{margin:6px 0 0}
.read .dgroup{margin:0 0 10px}
.read .dgroup:last-child{margin-bottom:0}
.read .dgh{font-size:12px;font-weight:600;margin:0 0 4px;display:flex;align-items:center;gap:6px}
.read .dgh::before{content:"";width:3px;height:11px;border-radius:2px;background:currentColor}
.read .dgh-diff{color:#b3402c}
.read .dgh-same{color:#2f6b3f}
.read .ditem{padding:7px 0;border-bottom:1px solid #f0f2f4}
.read .ditem:last-child{border-bottom:0}
.read .dc{font-size:13px;line-height:1.65;color:#4c5866;margin:0}
.read .db{font-size:13px;line-height:1.65;color:#22313f;margin:3px 0 0}
.read .dsum{margin:8px 0 0;font-size:13.5px;color:#4c5866}
.wl{margin:0 0 18px}
.wl-h{display:flex;align-items:baseline;gap:8px;margin:16px 0 4px}
.wl-h:first-child{margin-top:2px}
.wl-h b{font-size:16px;color:#22313f;font-weight:600}
.wl-h .tag{flex:none}
.wl-g{margin:0 0 8px;font-size:13px;color:#8a94a6;line-height:1.6}
.wl-u{list-style:none;margin:0 0 4px;padding:0}
.wl-u li{padding:9px 0;border-bottom:1px dashed #eff0f1}
.wl-u li:last-child{border-bottom:0}
.wl-u .nm{font-size:15.5px;color:#2b3440;font-weight:600}
.wl-u .tag{margin-left:8px}
.wl-n{display:block;margin-top:3px;font-size:13.5px;color:#8a94a6;line-height:1.65}
.tc{margin:0 0 4px}
.tc .wl-u li{padding:10px 0}
.focus h3{margin:16px 0 4px;font-size:17px;font-weight:700;color:#22313f;line-height:1.35;
  padding-left:9px;border-left:3px solid #f37021}
.focus h3 .tag{margin-left:8px;vertical-align:1px;font-weight:500}
.focus .wl{margin:0 0 14px}
.focus .wl-g{padding-left:12px}
.focus .wl-u{padding-left:12px}
.focus .wl-u li{padding:8px 0}
.focus .wl-u .nm{font-size:14.5px;font-weight:600}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:#e9ebec;
  border:1px solid #e9ebec;border-radius:8px;overflow:hidden}
.stat{background:#fff;padding:12px 4px;text-align:center}
.stat b{display:block;font-size:20px;font-weight:600;color:#2b3440;line-height:1.25}
.stat span{font-size:11px;color:#8a94a6}
.lines{list-style:none;margin:0;padding:0}
.line{padding:13px 0;border-bottom:1px solid #eff0f1}
.line:last-child{border-bottom:0}
.line-h{display:flex;align-items:center;gap:8px}
.line-h b{font-size:17px;color:#2b3440;font-weight:600}
.line-n{margin-top:4px;font-size:13.5px;color:#8a94a6}
.line-n b{color:#2b3440;font-weight:600}
.note{margin:6px 0;font-size:12px;line-height:1.75;color:#8a94a6}
.tag{font-size:11px;line-height:1;padding:3px 7px;border-radius:9px;background:#f0f2f5;color:#8a94a6}
.tag.up{background:#fdecec;color:#d14343}
.tag.down{background:#eaf6ef;color:#2e9e5b}
.tag.hot{background:#fdf3e3;color:#c87a12}
.tag.lhb{background:#eef1fd;color:#4257b2}
.drv{list-style:none;margin:0;padding:0}
.drv li{padding:11px 0;border-bottom:1px solid #eff0f1}
.drv li:last-child{border-bottom:0}
.drv b{color:#2b3440;font-weight:600}
.drv .cnt{color:#d14343;font-weight:600;margin-left:6px}
.drv .why{display:block;margin-top:3px;font-size:13.5px;color:#8a94a6}
.drv .ld{display:inline-block;margin-top:5px;font-size:12px;color:#c87a12}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13.5px}
th{font-weight:600;color:#8a94a6;font-size:11.5px;text-align:right;padding:7px 6px;
  border-bottom:1px solid #e9ebec;background:#fafbfc}
th:nth-child(-n+2){text-align:left}
td{padding:9px 6px;border-bottom:1px solid #eff0f1;vertical-align:top}
td.rk{color:#b3bcc9;font-variant-numeric:tabular-nums}
td.nm{overflow:hidden}
td.nm b{display:block;color:#2b3440;font-weight:600;font-size:14.5px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
td.nm .sub{display:block;font-size:11px;color:#8a94a6;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
.num{text-align:right;font-variant-numeric:tabular-nums}
.up{color:#d14343}
.down{color:#2e9e5b}
.hot{color:#c87a12}
.mute{color:#8a94a6}
.hint{font-size:12px;color:#8a94a6;margin:0 0 8px}
.reg{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:1fr 1fr;
  gap:1px;background:#e9ebec;border:1px solid #e9ebec;border-radius:8px;overflow:hidden}
.reg li{background:#fff;padding:8px 10px;min-width:0}
.reg b{display:block;font-size:14px;color:#2b3440;font-weight:600;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.reg .sub{display:block;font-size:11px;color:#8a94a6;
  font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@media (max-width:360px){body{font-size:16px}.project-name{font-size:22px}.stat b{font-size:18px}.reg{grid-template-columns:1fr}}
@media (prefers-color-scheme:dark){main h2,.read h3{color:#e8a765}.read .verdict{color:#f2e6d8}.read .resonance-verdict{color:#f2e6d8;background:#2a2520}.read .poem{color:#e0a878}.read .poem-from{color:#e0a878}a{color:#e8a765}
  body{background:#14171c;color:#c3cad6}
  .stat{background:#14171c}.stat b,.line-h b,td.nm b,.drv b,.line-n b{color:#e6ebf2}
  th{background:#1a1f26;color:#8a94a6}
  .line,.drv li,td,footer,.stats{border-color:#252b33}
  .wl-h b,.wl-u .nm,.focus h3{color:#e6ebf2}
  .wl-u li{border-color:#252b33}
  .reg{background:#252b33;border-color:#252b33}.reg li{background:#14171c}
  .reg b{color:#e6ebf2}
}
"""

# lianban_extra 的 EXTRA_CSS 在 _PAGE_CSS 之后加载，会把题材强度条的绿色带回来，
# 所以在两份样式之后补一条同特异性的覆盖，让它落到暖色上。
_THEME_OVERRIDE = ".st-bar i{background:#c97a33}"


def _theme_meta(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """题材 → 当日涨停家数与龙头，用脚本里的数给题材组做注脚。

    The model names the theme; the count and the leader are the page's own
    numbers, so they are attached here rather than asked for in the prompt —
    a model that paraphrases them is a model that can get them wrong.

    When the 每日主线 block is a session behind, its counts belong to the
    previous day and must not be hung on today's themes — that is how the page
    came to print "光刻机（胶）11 家涨停" on a day whose own count was unknown.
    The matrix column for today is current, but it is the coarser 产业线
    taxonomy, so a theme with no line of its own goes without a count rather
    than borrowing a neighbour's.
    """
    matrix = payload.get("matrix") or {}
    day = matrix.get("day") or {}
    dates = matrix.get("dates") or []
    stale = day.get("stale")
    if stale is None:
        stale = bool(day.get("date") and dates and day.get("date") != dates[0])

    out: Dict[str, Dict[str, Any]] = {}
    if stale:
        for row in matrix.get("lines") or []:
            name = row.get("line") or ""
            if name and row.get("today"):
                out[name] = {"count": row.get("today"), "leader": ""}
    else:
        for line in day.get("lines") or []:
            name = line.get("name") or ""
            if name:
                out[name] = {"count": line.get("count"), "leader": line.get("leader") or ""}
    # 涨停（池未收录）只作为附注单独给出，不改主线追踪的涨停家数：
    # 2026-12-15 审计 P1-4：同一题材在页面出现 13 与 14 两个数，读者无法判断。
    for name, add in (payload.get("focus_limit_bonus") or {}).items():
        if name in out and add:
            try:
                out[name]["bonus"] = int(add)
            except (TypeError, ValueError):
                pass
    return out


def _loose(text: str) -> str:
    return re.sub(r"[（）()·\s]", "", str(text or ""))


def _watch_html(watch: List[Dict[str, Any]], meta: Dict[str, Dict[str, Any]]) -> str:
    """个股段：每个题材一组，组内是该题材里值得盯的几只。

    A flat list of names loses the one thing a reader needs after the close —
    which theme each name belongs to — so the theme is the heading and the names
    sit under it. Each row carries the board height and the role in one line,
    because on a phone two lines per name is already a lot.
    """
    loose = {_loose(k): v for k, v in meta.items()}
    groups = []
    for item in watch:
        info = meta.get(item["theme"]) or loose.get(_loose(item["theme"])) or {}
        chip = (
            f"<span class='tag'>{info['count']} 家涨停</span>" if info.get("count") else ""
        )
        lead = f"龙头 {info['leader']}" if info.get("leader") else ""
        rows = []
        for st in item.get("stocks") or []:
            tag = f"<span class='tag'>{_esc(st['tag'])}</span>" if st.get("tag") else ""
            note = f"<span class='wl-n'>{_esc(st['note'])}</span>" if st.get("note") else ""
            rows.append(f"<li><span class='nm'>{_esc(st['name'])}</span>{tag}{note}</li>")
        note = " · ".join(x for x in [lead, item.get("signal") or ""] if x)
        signal = f"<div class='wl-g'>{_esc(note)}</div>" if note else ""
        groups.append(
            f"<div class='wl'><div class='wl-h'><b>{_esc(item['theme'])}</b>{chip}</div>"
            f"{signal}<ul class='wl-u'>{''.join(rows)}</ul></div>"
        )
    return "<h3>重点关注个股</h3>" + "".join(groups)


def _lhb_map(payload: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """龙虎榜个股 → 净额与当日涨跌，用来在活跃块里标注来源。

    The model already knows the name; the page supplies the number, for the same
    reason it supplies the 60-day position — a figure the model retypes is a
    figure it can get wrong.
    """
    out: Dict[str, Dict[str, str]] = {}
    for x in (payload.get("lhb") or {}).get("items") or []:
        out[(x.get("name") or "").replace(" ", "")] = {
            "net": x.get("net") or "",
            "chg": x.get("chg") or "",
        }
    return out


# 2026-12-08：改回「蓄势」（2026-11-29 曾叫潜伏）。蓄势不是次日热点候选，
# 排在主线与活跃之后——读者按「明天买什么」的顺序读，蓄势是留给愿意等结构的人。
# 内部 key 仍是「潜伏」，改 key 会让旧产物读不到。
_FOCUS_ORDER = ("主线", "活跃", "潜伏", "外溢")
_FOCUS_LABELS = {"主线": "主线", "活跃": "活跃", "潜伏": "蓄势", "外溢": "概念外溢（不作推荐依据）"}


def _risk_html(payload: Dict[str, Any]) -> str:
    """明日风险：模型写的一段话，已在 post_market 侧过完数字校验。

    空字符串表示今天没有可写的风险，或者校验没过——两种情况都不出这一节。
    """
    text = str(payload.get("risk_text") or "").strip()
    if not text:
        return ""
    return "<h2>明日风险</h2><div class='read'><p>" + _esc(text) + "</p></div>"


def _focus_html(
    focus: Dict[str, Any],
    meta: Dict[str, Dict[str, Any]],
    pos: Dict[str, Dict[str, Any]],
    lhb: Dict[str, Dict[str, str]],
    members: Dict[str, set] | None = None,
) -> str:
    """明日关注分三类，每类是一组「题材 → 该题材的重点个股」。

    The old page answered "what to watch tomorrow" with one flat list plus a
    separate candidate block, which forced the reader to work out which names
    were already moving and which were not. Splitting by bucket does that work
    once, on the page: 蓄势 names have no limit-up behind them yet, 主线 names
    are riding a line that has already run, 活跃 names moved today and have to
    prove it again tomorrow.
    """
    loose_meta = {_loose(k): v for k, v in meta.items()}
    members = members or {}
    blocks = []
    for bucket in _FOCUS_ORDER:
        items = focus.get(bucket) or []
        if not items:
            continue
        groups = []
        for item in items:
            theme = _strip_badge(str(item.get("theme") or ""))
            info = meta.get(theme) or loose_meta.get(_loose(theme)) or {}
            # 主线与活跃的票必须真属于这条题材：11-27「金融 11 家涨停」下面挂了
            # 九阳股份（净水概念）和兴欣新材（光刻胶），是模型拿龙虎榜凑的。
            allowed = members.get(_loose(theme))
            # 蓄势的题材是票自己的板块，不是当日涨停线，不挂涨停家数
            bonus = info.get("bonus")
            chip = (
                f"<span class='tag'>{info['count']} 家涨停</span>"
                + (
                    f"<span class='tag'>另有 {bonus} 只涨停（池未收录）</span>"
                    if bonus
                    else ""
                )
                if bucket not in ("潜伏", "外溢") and info.get("count")
                else ""
            )
            rows: List[Tuple[str, str]] = []
            for st in item.get("stocks") or []:
                key = (st.get("name") or "").replace(" ", "")
                role = str(st.get("role") or "").strip()
                # 明日关注·主线只留主攻；补涨统一由下方「主线低位补涨」承接。
                if bucket == "主线" and role == "补涨":
                    continue
                if bucket not in ("潜伏", "外溢") and allowed is not None and _loose(key) not in allowed:
                    continue
                hit = pos.get(key) or {}
                bits = []
                if hit.get("today"):
                    bits.append(f"今日 {hit['today']}")
                if hit.get("gain60"):
                    bits.append(f"60日 {hit['gain60']}")
                if hit.get("from_high"):
                    bits.append(high_position(hit["from_high"]))
                if st.get("note"):
                    bits.append(st["note"])
                if st.get("overflow_from"):
                    bits.append(f"外溢自{st['overflow_from']}（不作推荐理由）")
                elif st.get("theme_flag"):
                    bits.append(st["theme_flag"])
                if st.get("fund_note"):
                    bits.append(st["fund_note"])
                tag = f"<span class='tag'>{_esc(st['tag'])}</span>" if st.get("tag") else ""
                # 活跃块里凡是能在龙虎榜上查到的，标出净额——"今天为什么动"
                # 的最直接证据，比模型转述一句席位说明可靠
                board = lhb.get(key) or {}
                if bucket == "活跃" and board.get("net"):
                    # 模型已经把来源写进 tag 时只补净额，否则连来源一起补——
                    # 净额是这一行最有信息量的数字，不该因为措辞不同就丢掉
                    if "龙虎榜" in (st.get("tag") or ""):
                        tag += f"<span class='tag lhb'>{_esc(board['net'])}</span>"
                    else:
                        tag += f"<span class='tag lhb'>龙虎榜 {_esc(board['net'])}</span>"
                note = f"<span class='wl-n'>{_esc(' · '.join(bits))}</span>" if bits else ""
                rows.append(
                    (
                        role,
                        f"<li><span class='nm'>{_esc(st['name'])}</span>{tag}{note}</li>",
                    )
                )
            if not rows:
                continue
            signal = item.get("signal") or ""
            sig = f"<div class='wl-g'>{_esc(signal)}</div>" if signal else ""
            reason = str(item.get("reason") or "").strip()
            # 主线低位补涨的连续入选理由由下方独立块展示，不挂在主攻题材上。
            if reason and bucket != "主线":
                sig += f"<div class='wl-g'>连续入选理由：{_esc(reason)}</div>"
            # 主线只留主攻；补涨已由下方独立块承接，这里不再重复分档。
            inner = f"<ul class='wl-u'>{''.join(li for _, li in rows)}</ul>"
            badge = str(item.get("badge") or "").strip()
            badge_html = f"<span class='tag'>{_esc(badge)}</span>" if badge else ""
            groups.append(
                f"<div class='wl'><h3>{_esc(theme)}{chip}{badge_html}</h3>{sig}{inner}</div>"
            )
        if groups:
            title = (
                _FOCUS_LABELS.get(bucket, bucket)
                if bucket == "外溢"
                else f"明日关注 · {_FOCUS_LABELS.get(bucket, bucket)}"
            )
            blocks.append(
                f"<h2>{_esc(title)}</h2>"
                f"<div class='focus'>{''.join(groups)}</div>"
            )
        # 补涨另起一块：明日关注·主线只留主攻，补涨统一在这里承接。
        if bucket == "主线":
            pb = _pullback_summary_html(items, pos)
            if pb:
                blocks.append(pb)
    return "".join(blocks)


def _pullback_summary_html(rows, pos):
    """主线低位补涨的独立汇总块。

    原先补涨只作为每个题材块里的一个小灰标签（wl-g）出现，读者要逐条题材
    扫下去才看得到，而它是模型从题材池完整成员里筛的、不依赖第三方榜单，
    值得单独一块。明日关注·主线不再重复呈现补涨，统一由这一段承接。
    数据全部复用 pos 里已经算好的 gain60 / from_high，不另算。
    """
    groups = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        theme = str(row.get("theme") or "").strip()
        picks = []
        for st in row.get("stocks") or []:
            if not isinstance(st, dict):
                continue
            if str(st.get("role") or "主攻").strip() != "补涨":
                continue
            name = str(st.get("name") or "").strip()
            if not name:
                continue
            hit = pos.get(name.replace(" ", "")) or {}
            bits = []
            if hit.get("gain60"):
                bits.append("60日 " + str(hit["gain60"]))
            if hit.get("from_high"):
                bits.append(high_position(hit["from_high"]))
            note = ("<span class='wl-n'>" + _esc(" · ".join(bits)) + "</span>") if bits else ""
            picks.append("<li><span class='nm'>" + _esc(name) + "</span>" + note + "</li>")
        if not picks:
            continue
        title = _esc(theme) if theme else "主线内未归题材"
        reason = str(row.get("reason") or "").strip()
        reason_html = f"<div class='wl-g'>连续入选理由：{_esc(reason)}</div>" if reason else ""
        groups.append("<div class='wl'><h3>" + title + "</h3>" + reason_html + "<ul class='wl-u'>" + "".join(picks) + "</ul></div>")
    if not groups:
        return ""
    lead = (
        "<div class='wl-g'>由模型从题材池完整成员里筛选："
        "当日未涨停、60 日涨幅不超 30%。不是第三方榜单。"
        "</div>"
    )
    return (
        "<h2>主线低位补涨</h2>"
        "<div class='focus'>" + lead + "".join(groups) + "</div>"
    )


def _share_star(row: Dict[str, Any]) -> str:
    """全市场涨停不足 60 家时占比不可跨日比较，标 * 并在块说明里统一解释。

    口径只写了「A 只在 M>=60 时可比」，没写怎么让读者看见不可比。
    不标，读者会把退潮日的 10.2% 和放量日的 10.2% 当成同一件事。
    """
    return "" if row.get("latest_share_comparable") else "*"


def _tape_line(row: Dict[str, Any]) -> str:
    """当日涨停股的封板质量，一行白话。

    文案在 theme_tape.describe 里生成，模型读的是同一段，不在页面另拼一份。
    行业口径没有成分表、算不出筹码，这里自然为空，不占位。
    """
    note = str(row.get("latest_tape_note") or "").strip()
    return f"<div class='line-n'>{_esc(note)}</div>" if note else ""


def _momentum_line(row: Dict[str, Any]) -> str:
    """涨停家数的变化：这条线在加速还是在退潮。

    只印变化，不印「持平」——「较前一日 0」对读者没有信息量。
    退潮的三件事分开说：家数少了多少、离峰值多远、上一日的头部票今天还在不在。
    """
    bits: List[str] = []
    delta = row.get("m_delta")
    if isinstance(delta, (int, float)) and delta:
        verb = "多" if delta > 0 else "少"
        bits.append(f"涨停家数比前一日{verb} {abs(delta):.0f} 家")
    peak = row.get("m_vs_peak5")
    if isinstance(peak, (int, float)) and 0 < peak < 1:
        bits.append(f"约为近 5 日峰值的 {peak * 100:.0f}%")
    lost = row.get("head_lost")
    if isinstance(lost, int) and lost > 0:
        bits.append(f"前一日领涨的 {lost} 只今天未再涨停")
    if not bits:
        return ""
    return f"<div class='line-n'>{' · '.join(bits)}</div>"


def _resonance_html(payload: Dict[str, Any]) -> str:
    """题材与新闻共振。独立成块，不占主线、活跃、补涨任何块的名额。

    两侧证据各自回答一半：盘面说「连着几天被买、板块跑赢中位数」，
    新闻说「最近有没有事实」。只有盘面的单独列在下面，不往上混——
    那是纯资金驱动，不是共振。
    """
    res = payload.get("resonance") or {}
    if not res or not (res.get("resonated") or res.get("strong_only")):
        return ""
    strong_rows = [r for r in res.get("strong_only") or [] if isinstance(r, dict)]
    resonated_rows = [r for r in res.get("resonated") or [] if isinstance(r, dict)]

    def _is_conflict(r: Dict[str, Any]) -> bool:
        return bool(r.get("news_conflict") or r.get("judge_direction") == "down")

    # 有能展示给读者的中文标题才算「有相关新闻」；全是英文原文的等同未找到。
    def _shown_news(r: Dict[str, Any]) -> bool:
        return any(
            isinstance(it, dict)
            and any("一" <= c <= "鿿" for c in str(it.get("title") or ""))
            for it in (r.get("news_related") or [])
        )

    conflict_rows = [r for r in strong_rows if _is_conflict(r)]
    no_news_rows = [
        r for r in strong_rows if not _is_conflict(r) and not _shown_news(r)
    ]
    other_rows = [
        r for r in strong_rows if not _is_conflict(r) and _shown_news(r)
    ]

    def _rel_text(rel: Any) -> str:
        if not isinstance(rel, (int, float)):
            return ""
        if rel > 0:
            return f"板块涨幅高于全市场板块涨幅中位数 <b>{rel:.2f}</b> 个百分点"
        if rel < 0:
            return f"板块涨幅低于全市场板块涨幅中位数 <b>{abs(rel):.2f}</b> 个百分点"
        return "板块涨幅与全市场板块涨幅中位数持平"

    def _news_links(items: Any) -> str:
        """逐条列出新闻标题与来源；来源缺失时只列标题，不编来源。"""
        parts: List[str] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            # 2026-12-18 审计 P2-21：英文源标题（标题里一个中文都没有）不直接展示给读者，
            # 宁可这张卡少一条，也不把英文原文当读者正文。
            if not any("一" <= c <= "鿿" for c in title):
                continue
            link = str(item.get("url") or "").strip()
            text = (
                f"<a href='{_esc(link)}' target='_blank' rel='noopener'>{_esc(title)}</a>"
                if link
                else _esc(title)
            )
            source = str(item.get("source") or "").strip()
            if source:
                text += f"（{_esc(source)}）"
            parts.append(text)
        return "<br>".join(parts)

    def _resonated_row_html(row: Dict[str, Any]) -> str:
        bits: List[str] = []
        if row.get("caliber") == "concept":
            bits.append(
                f"概念 <b>{row.get('concept_members')}</b> 只成分股中 "
                f"<b>{row.get('latest_limit_up')}</b> 只涨停"
            )
            bits.append(f"概念内涨停率 <b>{row.get('latest_in_concept_rate')}%</b>")
            bits.append(f"占当日涨停 {row.get('latest_share_pct')}%{_share_star(row)}")
        else:
            bits.append(f"涨停 <b>{row.get('latest_limit_up')}</b> 家")
            bits.append(
                f"占当日已归类涨停 {row.get('latest_share_pct')}%{_share_star(row)}"
            )
        rel_text = _rel_text(row.get("latest_board_pct_rel"))
        if rel_text:
            bits.append(rel_text)
        days = res.get("news_days")
        news_count = row.get("news_count")
        news_lead = (
            f"近 {days} 天有 <b>{news_count}</b> 条相关新闻"
            if days
            else f"有 <b>{news_count}</b> 条相关新闻"
        )
        days_txt = "、".join(str(d)[5:] for d in (row.get("news_days") or [])[:3])
        if days_txt:
            news_lead += f"（最近 {days_txt}）"
        bits.append(news_lead)
        if row.get("news_down_count"):
            bits.append(f"另有 {row.get('news_down_count')} 条消息方向相反")
        hot_tag = "<span class='tag hot'>已过热</span>" if row.get("hot") else ""
        title_html = _news_links(row.get("news") or [])
        return (
            "<li class='line'>"
            f"<div class='line-h'><b>{_esc(row.get('name'))}</b>"
            f"<span class='tag up'>共振 {row.get('days')} 天</span>{hot_tag}</div>"
            f"<div class='line-n'>{' · '.join(bits)}</div>"
            f"{_tape_line(row)}{_momentum_line(row)}"
            + (f"<div class='line-n'>相关新闻：{title_html}</div>" if title_html else "")
            + "</li>"
        )

    def _weak_row_html(row: Dict[str, Any], group: str) -> str:
        bits: List[str] = [f"连续 <b>{row.get('days')}</b> 天走强"]
        if row.get("caliber") == "concept":
            bits.append(
                f"概念 <b>{row.get('concept_members')}</b> 只成分股中 "
                f"<b>{row.get('latest_limit_up')}</b> 只涨停"
            )
            bits.append(f"概念内涨停率 <b>{row.get('latest_in_concept_rate')}%</b>")
        else:
            bits.append(f"涨停 <b>{row.get('latest_limit_up')}</b> 家")
        rel_text = _rel_text(row.get("latest_board_pct_rel"))
        if rel_text:
            bits.append(rel_text)
        gap = row.get("gap_to_resonance")
        if isinstance(gap, (int, float)) and gap > 0:
            bits.append(f"距共振线还差 <b>{gap:.2f}</b> 个百分点")
        hot_tag = "<span class='tag hot'>已过热</span>" if row.get("hot") else ""
        related = row.get("news_related") or []
        r_html = _news_links(related)
        is_concept_watch = (
            row.get("caliber") == "concept" and row.get("level") != "resonance"
        )
        if group == "conflict":
            tag = "<span class='tag mute'>新闻内容反向</span>"
        elif is_concept_watch:
            tag = "<span class='tag mute'>盘面强度未到共振线</span>"
        elif r_html:
            # 2026-12-19 复核：英文原文标题全被过滤（或翻译失败）时下面没有新闻行，
            # 标签不能还写「有报道」，回退为「未找到相关新闻」。
            tag = "<span class='tag mute'>有报道但未形成共振</span>"
        else:
            tag = "<span class='tag mute'>未找到相关新闻</span>"
        if row.get("news_count") and group != "conflict" and r_html:
            news_tag = "<span class='tag up'>已有相关新闻</span>"
        else:
            news_tag = ""
        if group == "conflict" and r_html:
            news_line = f"<div class='line-n'>反向消息：{r_html}</div>"
        elif r_html:
            news_line = f"<div class='line-n'>相关新闻：{r_html}</div>"
        elif group == "no_news":
            news_line = "<div class='line-n'>相关新闻：近期未找到相关报道</div>"
        else:
            news_line = ""
        return (
            "<li class='line'>"
            f"<div class='line-h'><b>{_esc(row.get('name'))}</b>"
            f"{tag}{news_tag}{hot_tag}</div>"
            f"<div class='line-n'>{' · '.join(bits)}</div>"
            f"{_tape_line(row)}{_momentum_line(row)}"
            f"{news_line}</li>"
        )

    resonated_block = ""
    if resonated_rows:
        if res.get("news_days"):
            res_note = (
                f"以下题材连续走强，且近 {res.get('news_days')} 天有能解释今天上涨的新闻。"
            )
        else:
            res_note = "以下题材连续走强，且有能解释今天上涨的新闻。"
        resonated_block = (
            "<h3>与新闻共振</h3>"
            f"<p class='note'>{res_note}</p>"
            "<ul class='lines'>"
            + "".join(_resonated_row_html(r) for r in resonated_rows)
            + "</ul>"
        )

    def _weak_group_html(
        title: str, note: str, rows: List[Dict[str, Any]], group: str
    ) -> str:
        if not rows:
            return ""
        return (
            f"<h3>{title}</h3>"
            f"<p class='note'>{note}</p>"
            "<ul class='lines'>"
            + "".join(_weak_row_html(r, group) for r in rows)
            + "</ul>"
        )

    if res.get("news_available"):
        no_news_note = (
            f"以下题材连续走强，但近 {res.get('news_days')} 天没有找到能解释今天上涨的新闻。"
            if res.get("news_days")
            else "以下题材连续走强，但没有找到能解释今天上涨的新闻。"
        )
    else:
        no_news_note = (
            "以下题材连续走强；新闻候选池暂无当前窗口内容，暂不能判断是否有新闻支撑。"
        )
    weak_html = (
        _weak_group_html(
            "仅盘面有反应、未找到新闻内容支撑",
            no_news_note,
            no_news_rows,
            "no_news",
        )
        + _weak_group_html(
            "盘面走强、但新闻内容反向",
            "以下题材盘面在涨，但相关新闻讲的是跌价、砍单、裁员等反向消息。",
            conflict_rows,
            "conflict",
        )
        + _weak_group_html(
            "有报道但未形成共振",
            "以下题材有相关报道，但要么盘面强度还没到共振线，要么报道内容不足以解释今天的上涨，均未形成共振。",
            other_rows,
            "other",
        )
    )

    market_total = res.get("market_total")
    starred = [
        r
        for r in (res.get("resonated") or []) + (res.get("strong_only") or [])
        if not r.get("latest_share_comparable")
    ]
    # 星号讲的是「这个占比的分母偏小」，所以说明里的数必须是占比自己的分母
    # （当日已归类涨停），不是全市场涨停——12-07 是 46 vs 51、12-08 是 92 vs 108，
    # 印全市场数会和页面上「占当日已归类涨停」的分母打架。缺字段时回落旧值。
    star_total = next(
        (
            r.get("latest_classified_total")
            for r in starred
            if r.get("latest_classified_total")
        ),
        None,
    ) or market_total
    star_note = (
        f"带 * 的占比：当日已归类涨停 {star_total} 家，家数偏少，不可跨日比较。"
        if starred and star_total
        else ""
    )
    if not res.get("news_available"):
        head_note = (
            "新闻候选池尚无当前窗口内容，本块只印盘面侧，"
            "不做共振结论。"
        )
    else:
        head_note = (
            f"盘面连续走强的题材；新闻侧回查近 "
            f"{res.get('news_days')} 天候选池（{res.get('news_total')} 条），"
            f"看的是这条新闻讲的事能不能解释这个题材今天为什么涨。"
            f"有同花顺成分表、且成分股不太多的题材按概念口径判：概念内涨停率＝概念内涨停家数 "
            f"÷ 该概念成分股数，分母固定，不受全市场涨停家数波动影响；"
            f"其余题材（没有成分表，或成分股过多、涨停率被摊薄到失真）算不出概念内涨停率，"
            f"判定看连续天数与新闻，占比按「占当日已归类涨停」列示。"
            f"{star_note}"
        )
    counts = res.get("counts") or {}

    def _row_names(rows: List[Dict[str, Any]]) -> str:
        names: List[str] = []
        for r in rows:
            nm = str(r.get("name") or "").strip()
            if nm and nm not in names:
                names.append(nm)
        return "、".join(names)
    resonated_n = (
        len(resonated_rows)
        if resonated_rows
        else int(counts.get("resonated") or 0)
    )
    if not res.get("news_available"):
        breakdown = (
            "今日新闻候选池暂无当前窗口内容，暂不判断题材与新闻是否共振；"
            "下方只列出盘面连续走强的题材。"
        )
    else:
        sentences: List[str] = []
        if resonated_n:
            names = _row_names(resonated_rows)
            lead = f"今日捕捉到 {resonated_n} 个题材与新闻共振的迹象"
            sentences.append(lead + (f"：{names}。" if names else "。"))
        else:
            sentences.append("今日未捕捉到题材与新闻共振的迹象。")
        if no_news_rows:
            sentences.append(
                f"仅盘面有反应、未找到新闻内容支撑的有 {len(no_news_rows)} 个："
                f"{_row_names(no_news_rows)}。"
            )
        else:
            sentences.append("仅盘面有反应、未找到新闻内容支撑的：无。")
        if conflict_rows:
            sentences.append(
                f"盘面走强、但新闻内容反向的有 {len(conflict_rows)} 个："
                f"{_row_names(conflict_rows)}。"
            )
        else:
            sentences.append("盘面走强、但新闻内容反向的：无。")
        if other_rows:
            sentences.append(
                f"另有 {len(other_rows)} 个题材有相关报道，但报道不足以解释上涨、"
                f"未形成共振：{_row_names(other_rows)}。"
            )
        breakdown = "".join(sentences)

    return (
        "<h2>题材与新闻共振</h2>"
        f"<div class='read'><p class='resonance-verdict'>{breakdown}</p>"
        f"<p class='note'>{head_note}</p>"
        f"{resonated_block}{weak_html}</div>"
    )


def _lhb_html(payload: Dict[str, Any]) -> str:
    """站点给的净买额前 15 只（本地已按净买/流通市值重排），每只票后面挂题材。

    The board is the one place a name appears with no theme attached: the site
    explains why a stock was disclosed (a 7% move, a 20% turnover), never what it
    trades as. The index answers that, so the table prints the theme beside the
    number and the reader no longer has to look it up elsewhere.

    A stock the index does not carry says so, rather than borrowing a
    neighbour's theme.
    """
    items = (payload.get("lhb") or {}).get("items") or []
    if not items:
        return ""
    concepts = payload.get("concepts") or {}
    rows = []
    for x in items:
        if len(rows) >= 15:
            break
        if _is_bond(x.get("code")):
            continue
        hit = concepts.get(x.get("code") or "") or {}
        themes = list(hit.get("themes") or [])
        labels = [t for t in themes[:3]]
        if not labels:
            labels = [c.get("name") for c in (hit.get("concepts") or [])[:2] if c.get("name")]
        label = " / ".join(labels) or "题材未收录"
        sub = " · ".join(v for v in [x.get("code") or "", label] if v)
        net = x.get("net") or ""
        rows.append(
            "<tr>"
            f"<td class='nm'><b>{_esc(x.get('name'))}</b>"
            f"<span class='sub'>{_esc(sub)}</span></td>"
            f"<td class='num {_pct_class(x.get('chg'))}'>{_esc(x.get('chg'))}</td>"
            f"<td class='num {'down' if '-' in net else ('up' if net else '')}'>{_esc(net)}</td>"
            "</tr>"
        )
    return (
        "<h2>龙虎榜 · 题材归属</h2>"
        "<p class='hint'>按净买 / 流通市值从高到低；样本是站点给出的净买额前 15 只</p>"
        "<table><colgroup><col><col style='width:66px'><col style='width:78px'></colgroup>"
        "<thead><tr><th>个股 / 所属题材</th><th>涨跌</th><th>净额</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>"
    )


def _regulatory_html(payload: Dict[str, Any]) -> str:
    """监管异动：交易所异常波动公告提醒，只作风险展示。

    Deliberately a roster and nothing more: no theme column, no position in any
    panel, no path into tomorrow's candidates. The three buckets above answer
    "what to watch"; this list answers "what the exchange already flagged", and
    letting the two touch is how a risk list turns into a buy list. The count,
    the order and the wording are the site's.
    """
    reg = payload.get("regulatory") or {}
    items = reg.get("items") or []
    if not items:
        return ""
    chips = []
    for x in items:
        bits = [x.get("code") or ""]
        if x.get("boards"):
            bits.append(f"今年{x['boards']}板")
        else:
            bits.append("—")
        chips.append(
            f"<li><b>{_esc(x.get('name'))}</b>"
            f"<span class='sub'>{_esc(' · '.join(b for b in bits if b))}</span></li>"
        )
    return (
        "<h2>监管异动 · 异常波动提醒</h2>"
        f"<p class='hint'>共 {len(items)} 只，按今年连板数排序；今年 X 板＝今年以来累计涨停次数（源站口径），缺数据记「—」</p>"
        "<ul class='reg'>" + "".join(chips) + "</ul>"
    )



def _renqi_html(payload: Dict[str, Any], seen: Optional[Dict[str, str]] = None) -> str:
    """今日人气榜：两源自建，排在页面最末。

    与「主线追踪」共用同一套 ul.lines / li.line 样式，标题也是同一个 h2，
    所以它看起来就是原有板块之一，不需要新增 CSS。
    """
    doc = payload.get("renqi") or {}
    rows = doc.get("rows") or []
    if not rows:
        return ""
    # 历史只有一两天时，连续上榜恒等于 1，不印；
    # 近30日／近1年必须历史覆盖满对应自然日才印，短样本不冒充长窗口。
    enough = int(doc.get("history_days") or 0) >= 5
    show_30 = window_ready(doc, 30)
    show_365 = window_ready(doc, 365)
    items = []
    for r in rows:
        concepts = [str(x) for x in (r.get("concepts") or []) if x]
        sub_bits = [str(r.get("code") or "")] + concepts
        if r.get("tag"):
            sub_bits.append(str(r["tag"]))
        # 人气榜是最低优先级：上面三张面板已经出现的票，这里标一句就够，不再当新机会。
        if seen and str(r.get("name") or "") in seen:
            sub_bits.append(f"另见「{seen[str(r.get('name'))]}」")
        src = " / ".join(
            x for x in [
                f"同花顺{r['ths']}" if r.get("ths") else "",
                f"东财{r['em']}" if r.get("em") else "",
            ] if x
        )
        if src:
            sub_bits.append(src)
        sub = " · ".join(x for x in sub_bits if x)
        stat_bits = []
        if enough:
            stat_bits.append(f"连续上榜 <b>{r.get('streak', 1)}</b> 天")
        if show_30:
            stat_bits.append(f"近30日 <b>{r.get('d30', 1)}</b> 次")
        if show_365:
            stat_bits.append(f"近1年 <b>{r.get('d365', 1)}</b> 次")
        items.append(
            "<li class='line'>"
            f"<div class='line-h'><b>{_esc(r.get('rank'))} {_esc(r.get('name'))}</b>"
            f"<span class='{_pct_class(r.get('pct') or '')}'>{_esc(r.get('pct') or '')}</span></div>"
            f"<div class='line-n'>{_esc(sub)}</div>"
            + (f"<div class='line-n'>{' · '.join(stat_bits)}</div>" if stat_bits else "")
            + "</li>"
        )
    hint = (
        "自建榜单，来源：同花顺人气日榜、东方财富人气榜；先按同时上榜的来源数排序，"
        "来源数相同时按平均名次。历史记录不足 30 日 / 1 年时，不显示对应区间次数。"
        "「N天M板」为源站人气榜口径，指近 N 个交易日内涨停 M 次（非连续板数），与个股当日连板数分开看。"
    )
    return (
        f"<h2>今日人气榜</h2><p class='hint'>{_esc(hint)}</p>"
        f"<ul class='lines'>{''.join(items)}</ul>"
    )

# 三张选股面板与人气榜会重复同一只票：2026-12-02 三个面板共 11 行里有 4 行重复，读者会当成四个不同的机会。
# 去重不是删行：低优先级面板里保留该行，只把两个数字换成「另见 X」，否则一个面板会忽然少一只。
PICK_PRIORITY = ["主线强攻", "放量上攻", "优选蓄势"]


def _pick_order(picks: Dict[str, Any]) -> List[str]:
    """按优先级排面板：主线强攻 → 放量上攻 → 优选蓄势，其余模板按原顺序跟在后面。"""
    labels = [k for k in PICK_PRIORITY if k in picks]
    labels += [k for k in picks if k not in labels]
    return labels


def _filter_pos(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """个股 → 它出现在哪张筛选面板、位置多少。

    Only the fifteen names in the three free panels have a 60-day position, so a
    name the model picked from elsewhere comes back empty and the row prints no
    numbers rather than an estimate.
    """
    out: Dict[str, Dict[str, Any]] = {}
    concepts = payload.get("concepts") or {}
    for label, block in (payload.get("filter") or {}).items():
        for row in block.get("rows") or []:
            hit = concepts.get(row.get("code") or "") or {}
            out[row["name"].replace(" ", "")] = {
                "panel": label,
                "sector": row.get("sector") or "",
                "themes": hit.get("themes") or [],
                "gain60": row.get("gain60"),
                "from_high": row.get("from_high60"),
            }
    # 模型选的票不在三张面板里，位置由 post_market 按日线补过一份，只补缺。
    for name, hit in (payload.get("focus_pos") or {}).items():
        cur = out.get(name)
        if cur is None:
            out[name] = dict(hit)
        else:
            # 面板那份 60 日两项是源站原值，只补它没有的（今日涨幅）。
            for key, val in hit.items():
                if val and not cur.get(key):
                    cur[key] = val
    return out


def _tomorrow_html(items: List[Dict[str, Any]], pos: Dict[str, Dict[str, Any]]) -> str:
    """明日候选：还没涨、但结构就绪的那几只。

    Kept for replies written before the three-bucket contract; the current
    prompt returns ``focus`` instead.

    The position is filled in from the screening panel, not from the model: a
    number the model retypes is a number it can get wrong, and this block is
    about position more than anything else. The model supplies the theme and the
    reason; the panel supplies the 60-day gain and the distance from the high.
    """
    rows = []
    for item in items:
        key = (item.get("name") or "").replace(" ", "")
        hit = pos.get(key) or {}
        # The panel knows every name's sector; the model only knows the ones it
        # bothered to look up. So a missing or "未归类" theme falls back to the
        # sector rather than printing a label that says nothing.
        theme = item.get("theme") or ""
        if not theme or "未归类" in theme:
            theme = hit.get("sector") or ""
        tags = ""
        if theme:
            tags += f"<span class='tag'>{_esc(theme)}</span>"
        if hit.get("panel") and hit["panel"] != "优选蓄势":
            tags += f"<span class='tag'>{_esc(hit['panel'])}</span>"
        bits = []
        if hit.get("today"):
            bits.append(f"今日 {hit['today']}")
        if hit.get("gain60"):
            bits.append(f"60日 {hit['gain60']}")
        if hit.get("from_high"):
            bits.append(high_position(hit["from_high"]))
        if item.get("note"):
            bits.append(item["note"])
        note = f"<span class='wl-n'>{_esc(' · '.join(bits))}</span>" if bits else ""
        rows.append(f"<li><span class='nm'>{_esc(item.get('name'))}</span>{tags}{note}</li>")
    return (
        "<h3>明日候选（优选蓄势）</h3>"
        "<div class='wl-g'>取自第三方信源「优选蓄势」：当日未涨停、结构就绪；标签是该票的题材归属，位置由页面数据回填</div>"
        f"<div class='tc'><ul class='wl-u'>{''.join(rows)}</ul></div>"
    )


def _recap_html(read: Dict[str, Any]) -> str:
    """昨日观点回检：昨天写下的观察点，今天兑现了没有。

    2026-12-10 审计第 3、4 条：晚报从不回顾自己前一日的判断，早报的开盘
    异动也只停在事实呈现。这一段把两件事收在一处，判定由模型给，判据是
    prior_watch 里带过来的早盘与收盘读数。

    只收三态齐全的条目：没有 verdict、或 verdict 不在那三个词里的，宁可不
    印，也不印一条读者没法用的判断。
    """
    parts = []
    for item in read.get("review") or []:
        if not isinstance(item, dict):
            continue
        cond = str(item.get("if") or "").strip()
        verdict = str(item.get("verdict") or "").strip()
        triggered = str(item.get("triggered") or "").strip()
        conclusion = str(item.get("conclusion") or "").strip()
        c_verdict = str(item.get("conclusion_verdict") or "").strip()
        new_style = bool(triggered or c_verdict or conclusion)
        if not cond:
            continue
        # 2026-12-18 审计第 2/18 条：整体结论单独 1 条，不再拆成「昨日条件／昨日结论」两行。
        if str(item.get("kind") or "").strip() == "整体结论":
            c_ev = str(item.get("conclusion_evidence") or "").strip()
            if c_verdict in ("成立", "不成立", "无法判定"):
                body = f" —— <b>{_esc(c_verdict)}</b>"
            else:
                body = ""
            if c_ev:
                body += "：" + _esc(c_ev)
            if body:
                parts.append(f"<p><b>整体结论</b>{body}</p>")
            continue
        if not new_style and verdict not in ("成立", "未成立", "无法判定"):
            continue
        then = str(item.get("then") or "").strip()
        evidence = str(item.get("evidence") or "").strip()
        if new_style:
            if triggered in ("触发", "未触发", "无法判定"):
                head = cond + ("，则 " + then if then else "")
                body = f" —— <b>{_esc(triggered)}</b>"
                if evidence:
                    body += "：" + _esc(evidence)
                parts.append(f"<p><b>昨日条件：{_esc(head)}</b>{body}</p>")
            if conclusion and c_verdict in ("成立", "不成立", "无法判定"):
                c_ev = str(item.get("conclusion_evidence") or "").strip()
                body = f" —— <b>{_esc(c_verdict)}</b>"
                if c_ev:
                    body += "：" + _esc(c_ev)
                parts.append(f"<p><b>昨日结论：{_esc(conclusion)}</b>{body}</p>")
            continue
        head = cond + ("，则 " + then if then else "")
        body = f" —— <b>{_esc(verdict)}</b>"
        if evidence:
            body += "：" + _esc(evidence)
        parts.append(f"<p><b>{_esc(head)}</b>{body}</p>")
    if not parts:
        return ""
    return f"<h2>昨日观点回检</h2><div class='read'>{''.join(parts)}</div>"


def _prior_result_html(payload: Dict[str, Any]) -> str:
    """昨日推荐兑现：前一晚推荐的题材，今天兑现了几个、没兑现的错在哪。

    与上面「昨日观点回检」分工不同：那一段核的是晚报写下的条件式观察点
    （如果……则……），这一段核的是题材推荐本身——题材进没进主线追踪、
    成员有没有涨停。数字全部来自前一晚写下的那份推荐，这一段不重新判断，也不重新取数；
    取不到就不印。
    """
    data = payload.get("prior_result") or {}
    if not isinstance(data, dict) or not data or not data.get("total"):
        return ""
    try:
        judged_total = int(data.get("total") or 0)
    except (TypeError, ValueError):
        judged_total = 0
    try:
        hit_total = int(data.get("hit") or 0)
    except (TypeError, ValueError):
        hit_total = 0
    no_sample = [v for v in data.get("no_sample") or [] if isinstance(v, dict)]
    if not judged_total and not no_sample:
        return ""
    # 分母是台账全部条数，不是「今天能验证的那几条」：只印「4/4」读者会当成全中，
    # 实际还有 5 条根本没验证（2026-12-11 用户反馈：整块看不懂）。
    ledger_total = judged_total + len(no_sample)

    src_date = str(data.get("source_date") or "")
    head = f"{src_date[5:]} 晚报" if len(src_date) >= 10 else "前一晚晚报"
    # 2026-12-18 审计 P2-11：小结统一成「N 个全部兑现 / N 个部分兑现 / N 个个股兑现 /
    # N 个未兑现 / N 个暂不判断」，合计等于推荐数；不再写「能看出结果」这类含糊说法。
    seg: List[str] = []
    layers = data.get("layers") or {}
    if judged_total and layers:
        full = int(layers.get("全部兑现") or 0)
        partial = int(layers.get("部分兑现（题材兑现，个股未兑现）") or 0)
        stock_only = int(layers.get("个股兑现") or 0)
        miss_n = int(layers.get("未兑现") or 0)
        weak = sum(
            int(v or 0)
            for k, v in layers.items()
            if k not in ("全部兑现", "部分兑现（题材兑现，个股未兑现）", "个股兑现", "未兑现", "暂不判断")
        )
        if full:
            seg.append(f"{full} 个全部兑现")
        if partial:
            seg.append(f"{partial} 个部分兑现（题材兑现，个股未兑现）")
        if stock_only:
            seg.append(f"{stock_only} 个个股兑现")
        if weak:
            seg.append(f"{weak} 个部分兑现（题材有涨停，未成板块效应）")
        if miss_n:
            seg.append(f"{miss_n} 个未兑现")
    elif judged_total:
        if hit_total:
            seg.append(f"{hit_total} 个兑现")
        if judged_total - hit_total:
            seg.append(f"{judged_total - hit_total} 个未兑现")
    if no_sample:
        # 名单直接写在小结里（12-11 用户要求）：只给「另 5 个」读者还得往下找是谁。
        # 名字在题材库里找不到对应物的（name_aligned is False）写「题材名待对齐」，
        # 不并进「未兑现」。
        quiet = [v for v in no_sample if v.get("name_aligned") is not False]
        unaligned = [v for v in no_sample if v.get("name_aligned") is False]
        if quiet:
            names = "、".join(_esc(str(v.get("theme") or "")) for v in quiet)
            seg.append(f"{len(quiet)} 个暂不判断（{names}，题材成员今日无涨停）")
        if unaligned:
            names = "、".join(_esc(str(v.get("theme") or "")) for v in unaligned)
            # 2026-12-18 审计 P2-20：读者文案不写「题材名与盘面分类尚需对齐」这类内部术语。
            seg.append(f"{len(unaligned)} 个暂不判断（{names}，题材名待对齐）")
    line = f"<p><b>{_esc(head)}</b>推荐 {ledger_total} 个题材：" + ("、".join(seg) if seg else "暂无结论")
    parts = [line + "。</p>"]
    pullback_only = [
        str(x).strip() for x in (data.get("pullback_only") or []) if str(x).strip()
    ]
    pullback_merged = [
        str(x).strip() for x in (data.get("pullback_merged") or []) if str(x).strip()
    ]
    if pullback_only or pullback_merged:
        # 2026-12-19 复核：只有合并项、没有单独补涨项时，不再拼「另有主线低位补涨另有…」
        # （重复「另有」且前半句无宾语），直接成句。
        merged_txt = (
            f"另有 {len(pullback_merged)} 个题材的补涨与主线重合，已并入主线，补涨清单不再重复列出（"
            f"{'、'.join(_esc(x) for x in pullback_merged)}）"
            if pullback_merged
            else ""
        )
        if pullback_only:
            tail = f"；{merged_txt}" if merged_txt else ""
            parts.append(
                f"<p class='note'>另有主线低位补涨 {len(pullback_only)} 个题材（"
                f"{'、'.join(_esc(x) for x in pullback_only)}），"
                f"属主线内的低位候选，不纳入上方兑现统计{tail}。</p>"
            )
        else:
            parts.append(f"<p class='note'>{merged_txt}。</p>")

    # 昨日判断的写法与未兑现共用（12-16 用户要求）：昨日晚报判断「…」；今日观察：…，已兑现。
    def _advice(theme_raw: str, signal_raw: Any) -> str:
        signal = str(signal_raw or "").strip()
        if not signal:
            return ""
        # 旧台账里模型写下的条件句可能没有主语（如「若成功晋级3连板…」），
        # 展示时补成「电力板块内个股若…」，读者才知道说的是谁。
        if signal.startswith(("若", "如果")):
            signal = f"{theme_raw}板块内个股{signal}"
        return f"昨日晚报判断「{_esc(signal.rstrip(chr(12290)))}」；"

    def _ai_review(v: Dict[str, Any]) -> str:
        ai = v.get("ai_review") if isinstance(v.get("ai_review"), dict) else {}
        return str(ai.get("review") or "").strip().rstrip("。；;，,")

    def _eval_obs(v: Dict[str, Any], ev: Dict[str, Any]) -> list:
        """把 signal_eval 转成读者能读的今日观察：先核对昨日条件，再列个股涨跌。"""
        checks = [
            c for c in ev.get("checks") or []
            if isinstance(c, dict) and str(c.get("text") or "").strip()
        ]
        obs = []
        subject = str(ev.get("subject") or "").strip()
        spct = ev.get("subject_pct")
        if (
            subject
            and isinstance(spct, (int, float))
            and not any(c.get("kind") in ("boards", "subject") for c in checks)
        ):
            move = f"涨{spct:.1f}%" if spct > 0 else (f"跌{abs(spct):.1f}%" if spct < 0 else "平盘")
            obs.append(f"{_esc(subject)}今日{move}")
        for c in checks:
            obs.append(_esc(str(c.get("text") or "").strip()))
        if not obs:
            stocks = []
            for s in v.get("stock_pct") or []:
                if not isinstance(s, dict) or s.get("pct") is None:
                    continue
                try:
                    pct = float(s["pct"])
                except (TypeError, ValueError):
                    continue
                name = str(s.get("name") or "").strip()
                if not name:
                    continue
                if pct > 0:
                    stocks.append(f"{_esc(name)}今日涨{pct:.1f}%")
                elif pct < 0:
                    stocks.append(f"{_esc(name)}今日跌{abs(pct):.1f}%")
                else:
                    stocks.append(f"{_esc(name)}今日平盘")
            if stocks:
                obs.append("、".join(stocks[:3]))
        return obs

    # 兑现的也要点名并给依据（12-11 用户要求）：只说「4 个兑现」，读者不知道是哪 4 个、
    # 凭什么算兑现。依据来自逐条判定写下的 why，本段只做排版，不重新判断。
    hits = [
        v
        for v in data.get("items") or []
        if isinstance(v, dict) and str(v.get("status") or "") == "hit"
    ]
    if hits:
        # 段首带上条数（12-12 用户两次以为兑现清单没了）：头条说「4 个能看出结果」，
        # 这一段就该从「兑现 4 个」起头，读者一眼知道名单在下面、条数对得上。
        parts.append(f"<p><b>兑现 {len(hits)} 个</b>：</p>")
        for v in hits:
            theme_raw = str(v.get("theme") or "").strip()
            theme = _esc(theme_raw)
            advice = _advice(theme_raw, v.get("signal"))
            why = _esc(str(v.get("why") or "").strip())
            ev = v.get("signal_eval") if isinstance(v.get("signal_eval"), dict) else {}
            obs = _eval_obs(v, ev)
            met = ev.get("condition_met")
            layer = str(v.get("layer") or "").strip()
            ai_text = _ai_review(v)
            if layer:
                # 2026-12-17 审计 P0-2/P1-4：兑现分两层（题材、个股），不再用
                # 「全部兑现」盖住「条件未成立」。有模型回验时优先用模型句，
                # 但兑现分层与统计仍由代码定。
                today_txt = (
                    "今日回验：" + _esc(ai_text)
                    if ai_text
                    else "今日观察：" + ("；".join(obs) if obs else (why or "暂无法核对昨日判断的条件"))
                )
                if layer == "全部兑现":
                    tail = f"，全部兑现（题材与个股均兑现；{why}）。" if why else "，全部兑现。"
                elif layer == "部分兑现（题材兑现，个股未兑现）":
                    members = "、".join(_esc(str(x)) for x in (v.get("member_ups") or [])) or "推荐成员"
                    tail = (
                        f"，部分兑现：题材兑现（{theme}今日{_esc(why)}），"
                        f"个股未兑现（{_esc(members)}未涨停）。"
                    )
                elif layer == "个股兑现":
                    ups = "、".join(_esc(str(x)) for x in (v.get("member_ups") or []))
                    cnt = v.get("theme_zt_count")
                    tail = f"，个股兑现（推荐成员{ups}涨停；{theme}题材当日 {cnt} 家涨停）。"
                else:
                    tail = f"，{_esc(layer)}" + (f"：{_esc(why)}。" if why else "。")
            elif ai_text:
                today_txt = "今日回验：" + _esc(ai_text)
                tail = f"，已兑现（{why}）。" if why else "，已兑现。"
            elif not obs and why:
                # 老台账没有 signal_eval：保留原依据，不凭空补观察。
                today_txt = f"今日观察：{why}"
                tail = "，已兑现。"
            elif met is False:
                # 昨日条件与今日事实不一致（如点名个股下跌），不能拿题材命中当条件成立。
                today_txt = "今日观察：" + "；".join(obs)
                tail = "，昨日判断的条件未成立；"
                tail += f"不过{theme}今日{why}，题材整体兑现。" if why else "题材整体兑现。"
            elif met is True:
                today_txt = "今日观察：" + "；".join(obs)
                tail = "，与昨日判断一致；"
                tail += f"{theme}今日{why}，已兑现。" if why else "已兑现。"
            else:
                today_txt = "今日观察：" + ("；".join(obs) if obs else "暂无法核对昨日判断的条件")
                tail = "，昨日判断的条件暂无法核对；"
                tail += f"{theme}今日{why}，题材整体已兑现。" if why else "题材整体已兑现。"
            # 每个题材单独一段（12-16 用户要求），与未兑现逐条分行一致。
            parts.append(f"<p><b>{theme}</b>：{advice}{today_txt}{tail}</p>")

    miss = [v for v in data.get("miss") or [] if isinstance(v, dict)]
    # 只有「今日观察」和「昨日判断」明确不一致，才写成未兑现（12-15 用户裁定）。
    # 「题材未进入今日主线追踪」是另一个维度的结果，不能拿来当条件落空的证据。
    confirmed_miss = []
    pending_miss = []
    for v in miss:
        ev = v.get("signal_eval") if isinstance(v.get("signal_eval"), dict) else {}
        if ev.get("condition_met") is False:
            confirmed_miss.append(v)
        else:
            pending_miss.append(v)

    def _miss_row(v: Dict[str, Any]) -> str:
        theme_raw = str(v.get("theme") or "").strip()
        theme = _esc(theme_raw)
        advice = _advice(theme_raw, v.get("signal"))
        ev = v.get("signal_eval") if isinstance(v.get("signal_eval"), dict) else {}
        obs = _eval_obs(v, ev)
        ai_text = _ai_review(v)
        today_txt = (
            "今日回验：" + _esc(ai_text)
            if ai_text
            else "今日观察：" + ("；".join(obs) if obs else "暂无法核对昨日判断的条件")
        )
        met = ev.get("condition_met")
        if met is False:
            tail = "，昨日推荐未兑现。" if ai_text else "，与昨日判断不一致，未兑现。"
        elif met is True:
            tail = "，与昨日判断一致。"
        else:
            tail = "，今日无法确认与昨日判断不一致，不计为未兑现。"
        return f"<p><b>{theme}</b>：{advice}{today_txt}{tail}</p>"

    if confirmed_miss:
        parts.append(f"<p><b>没兑现 {len(confirmed_miss)} 个</b>：</p>")
        for v in confirmed_miss:
            parts.append(_miss_row(v))
    if pending_miss:
        parts.append(
            f"<p class='note'>另有 {len(pending_miss)} 个今日观察与昨日判断未核对为不一致，"
            "不计为未兑现：</p>"
        )
        for v in pending_miss:
            parts.append(_miss_row(v))

    # 不再追加解释段（2026-12-11 用户裁定）：头条已经写了「未出现明显资金炒作迹象，
    # 题材成员无涨停」，结论与依据都在那一句里，再解释一遍是重复。
    # 事实来源仍是 focus_ledger.verify()：判 no_sample 前先拿本条推荐的成员票比当日涨停池，
    # 有票涨停就记「题材内涨停 X」并判兑现，所以 no_sample 必然意味着成员票没涨停。
    return f"<h2>昨日推荐今日是否兑现</h2><div class='read'>{''.join(parts)}</div>"


def _pct_number(value: Any):
    """把 ``-1.01%`` / ``-1.01`` 读成浮点数；读不出返回 None。"""
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(value or ""))
    return float(m.group(0)) if m else None


def _pct_text(value: Any) -> str:
    """统一成带两位小数的百分号文本；原值已是文本时保留原样。"""
    if isinstance(value, str) and value.strip():
        return value.strip()
    num = _pct_number(value)
    return f"{num:+.2f}%" if num is not None else ""


def _overnight_transmission_html(payload: Dict[str, Any]) -> str:
    """隔夜外盘传导观察（2026-12-15 用户修订）。

    只做涨跌方向对照：隔夜外盘 → 今日亚太 → 今日 A 股指数/涨停结构。
    早报归档里有隔夜快照时，补一行早报当时给出的传导方向；没有就用
    ``extra.overseas`` 的前夜美股。缺隔夜外盘与早报传导时整段不印；
    不把指数同向或分化写成因果。
    """
    data = payload.get("morning_today") or {}
    if not isinstance(data, dict):
        data = {}
    ov = data.get("overnight") or {}
    if not isinstance(ov, dict):
        ov = {}
    extra = payload.get("extra") or {}
    groups = extra.get("overseas") or []

    def _group(word: str) -> Dict[str, Any]:
        for g in groups:
            if isinstance(g, dict) and word in str(g.get("label") or ""):
                return g
        return {}

    def _rows(items: Any) -> List[Tuple[str, str, Any]]:
        out: List[Tuple[str, str, Any]] = []
        for r in items or []:
            if not isinstance(r, dict):
                continue
            name = str(r.get("name") or "").strip()
            pct = _pct_text(r.get("pct"))
            if name and pct:
                out.append((name, pct, _pct_number(r.get("pct"))))
        return out

    # 隔夜外盘：优先早报落盘的指数（含费半等因子），没有再用晚报外盘参考。
    us_rows = _rows(ov.get("indices"))
    if not us_rows:
        us_rows = _rows(_group("美股").get("items"))
    macro = "；".join(
        x for x in (str(ov.get("macro_line") or "").strip(), str(ov.get("macro_map") or "").strip()) if x
    )
    if not us_rows and not macro:
        return ""

    # 2026-12-16 用户修订：外盘事实（隔夜指数、早报传导提示、今日亚太）已有「外盘参考」
    # 等块交代，这里不再重复；只留 A 股观察到的事实与涨跌方向对照结论。
    bits: List[str] = []

    # 今日 A 股：只取最强与最弱两个指数，既交代分化又不把六个指数铺满一段。
    idx_rows = _rows(extra.get("indices"))
    idx_rows = [x for x in idx_rows if x[2] is not None]
    a_dir = ""
    if idx_rows:
        nums = [x[2] for x in idx_rows]
        if all(n > 0 for n in nums):
            a_dir = "up"
        elif all(n < 0 for n in nums):
            a_dir = "down"
        elif any(n > 0 for n in nums) and any(n < 0 for n in nums):
            a_dir = "mixed"
        strongest = max(idx_rows, key=lambda x: x[2])
        weakest = min(idx_rows, key=lambda x: x[2])
        if a_dir == "up":
            bits.append(
                f"A股主要指数收涨（{strongest[0]} {strongest[1]}、{weakest[0]} {weakest[1]}）"
            )
        elif a_dir == "down":
            bits.append(
                f"A股主要指数收跌（{weakest[0]} {weakest[1]}、{strongest[0]} {strongest[1]}）"
            )
        elif a_dir == "mixed":
            bits.append(
                f"A股主要指数分化（{strongest[0]} {strongest[1]}、{weakest[0]} {weakest[1]}）"
            )

    cl = data.get("close") or {}
    if not isinstance(cl, dict):
        cl = {}
    kpi = payload.get("kpi") or {}
    limit_up = cl.get("limit_up") if cl.get("limit_up") is not None else kpi.get("limit_up")
    themes = [
        x
        for x in (cl.get("top_themes") or [])
        if isinstance(x, dict) and x.get("name") and x.get("count") is not None
    ]
    op = data.get("opening") or {}
    has_open = isinstance(op, dict) and op.get("sealed_open") is not None
    if themes:
        # 涨停总数放在后一段「开盘异动盘后对比」里，这里只交代涨停集中方向。
        bits.append("涨停集中：" + "、".join(f"{x['name']} {x['count']} 家" for x in themes[:2]) + "居前")
    elif limit_up is not None and not has_open:
        bits.append(f"收盘涨停 {limit_up} 家")

    # 只按涨跌方向给对照结论，不写「因为外盘跌所以 A 股……」。
    us_nums = [x[2] for x in us_rows if x[2] is not None]
    us_dir = ""
    us_desc = ""
    if us_nums:
        up = sum(1 for n in us_nums if n > 0)
        down = sum(1 for n in us_nums if n < 0)
        if down == len(us_nums):
            us_dir, us_desc = "down", "普跌"
        elif up == len(us_nums):
            us_dir, us_desc = "up", "普涨"
        elif down > up:
            us_dir, us_desc = "down", "多数下跌"
        elif up > down:
            us_dir, us_desc = "up", "多数上涨"
        else:
            us_dir, us_desc = "mixed", "涨跌互现"
    if us_dir and a_dir:
        if us_dir == "down":
            if a_dir == "down":
                verdict = f"外盘{us_desc}与A股回落同向"
            elif a_dir == "up":
                verdict = f"外盘{us_desc}而A股主要指数收涨，未同向传导"
            else:
                verdict = f"外盘{us_desc}而A股指数分化，未形成全面同向传导"
        elif us_dir == "up":
            if a_dir == "up":
                verdict = f"外盘{us_desc}与A股走强同向"
            elif a_dir == "down":
                verdict = f"外盘{us_desc}而A股主要指数收跌，未同向传导"
            else:
                verdict = f"外盘{us_desc}而A股指数分化，未形成全面同向传导"
        else:
            verdict = "外盘涨跌互现，A股" + ("指数分化" if a_dir == "mixed" else "走出独立方向")
        bits.append("从涨跌方向看，" + verdict)

    if not bits:
        return ""
    return (
        "<p class='note overnight-transmission'><b>隔夜外盘传导观察</b>："
        + _esc("；".join(bits))
        + "。</p>"
    )


def _morning_check_html(payload: Dict[str, Any]) -> str:
    """开盘异动盘后对比（2026-12-15 用户修订）。

    只保留 09:45 开盘封板与收盘涨停的对照；不再挂隔夜外盘、今日涨停集中
    或早报个股，避免标题与内容错位。缺开盘快照时整段不印。
    """
    data = payload.get("morning_today") or {}
    if not isinstance(data, dict):
        return ""
    op = data.get("opening") or {}
    cl = data.get("close") or {}
    if not isinstance(op, dict) or op.get("sealed_open") is None:
        return ""
    # 2026-12-16 用户修订：每只带板数。原写法「最高 4 板（大连热电、首开股份、…）」
    # 会被读成五只都是 4 板；实际只有大连热电 4 板，收盘它未涨停，收盘最高 3 板是首开股份。
    top_rows = [
        (str(r.get("name")), r.get("boards"))
        for r in op.get("top_boards") or []
        if isinstance(r, dict) and r.get("name")
    ]

    def _fmt(name: str, boards: Any) -> str:
        return f"{name} {boards} 板" if boards not in (None, "") else name

    text = f"早报 09:45 开盘封板 {op.get('sealed_open')} 只、最高 {op.get('max_board')} 板"
    if top_rows:
        text += f"（{'、'.join(_fmt(n, b) for n, b in top_rows[:5])}）"
    if isinstance(cl, dict) and cl.get("limit_up") is not None:
        kept = [str(x) for x in cl.get("opening_kept") or [] if x]
        bmap = {n: b for n, b in top_rows}
        mb = cl.get("max_board")
        mb_names = [n for n in kept if bmap.get(n) == mb]
        text += f"；收盘涨停 {cl.get('limit_up')} 家、最高 {mb} 板"
        if mb_names:
            text += f"（{'、'.join(mb_names)}）"
        if kept:
            text += "，上述开盘高标中 {} 只收盘仍涨停（{}）".format(
                len(kept), "、".join(_fmt(n, bmap.get(n)) for n in kept)
            )
            dropped = [n for n, _ in top_rows if n not in set(kept)]
            if dropped:
                # 未涨停的只能报开盘时板数，并写「开盘 X 板的 Y」，免得和收盘最高板数打架。
                text += "，{} 只收盘未涨停（{}）".format(
                    len(dropped),
                    "、".join(
                        f"开盘 {bmap.get(n)} 板之后炸板的{n}"
                        if bmap.get(n) not in (None, "")
                        else n
                        for n in dropped
                    ),
                )
        elif top_rows:
            text += "，上述开盘高标收盘均未涨停"
    return (
        "<p class='note morning-check'><b>开盘异动盘后对比</b>："
        + _esc(text)
        + "。</p>"
    )


def _morning_blocks_html(payload: Dict[str, Any]) -> str:
    """盘面变动归因后的两个固定段：先外盘传导，再开盘异动对比。"""
    return "".join(
        p
        for p in (
            _overnight_transmission_html(payload),
            _morning_check_html(payload),
        )
        if p
    )


def _next_day_block(payload: Dict[str, Any], read: Any) -> str:
    """写给明早早报读的 ``next-day-brief`` JSON 块。

    ``src/processing/next_day.py`` 一直在找这个 id 的块，但晚报从没写过它——
    早报至今走的是「按标题结构兜底解析」那条路。块里除了早报已经在用的三类桶
    （主线／活跃／潜伏），再补两块它现在拿不到的市场事实：

    - ``leaders``：题材 → 当日涨停家数 → 龙头，口径与页面「当日主线」一致；
    - ``movers``：逐只成员，带连板高度与来源（panel／eastmoney），早报据此在
      题材行尾追加「市场载体」，让「新闻挂的票」和「市场真买的票」同屏。

    只写事实，不写判断：早报怎么用是它的事，这里不做筛选。
    """
    if not isinstance(read, dict):
        return ""
    focus = read.get("focus") or {}
    members = _theme_members(payload)
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for bucket in ("主线", "活跃", "潜伏"):
        rows = []
        for item in focus.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            # 与页面同一条规则：假括号去掉，非本题材成员的票不写进这份 JSON——
            # 明早早报读的就是它，错的名字会顺着传下去。
            theme = _strip_badge(str(item.get("theme") or "").strip())
            if not theme:
                continue
            allowed = members.get(_loose(theme))
            stocks = []
            for s in (item.get("stocks") or []):
                if not isinstance(s, dict):
                    continue
                name = str(s.get("name") or "").strip()
                if not name:
                    continue
                # 补涨票按定义当日不在涨停池，不在 members 里；不能按成员表剔掉，
                # 否则只有补涨票的题材整行消失，早报「承接」集合就漏掉它。
                role = str(s.get("role") or "").strip()
                if (
                    bucket != "潜伏"
                    and role != "补涨"
                    and allowed is not None
                    and _loose(name) not in allowed
                ):
                    continue
                stocks.append(
                    {
                        "name": name,
                        "tag": str(s.get("tag") or "").strip(),
                        # 主线内部的主攻／补涨要传到早报：补涨票是次日热点
                        # 候选，早报的开盘验证要盯它有没有启动。
                        "role": role,
                        "pos": dict((payload.get("focus_pos") or {}).get(name) or {}),
                    }
                )
            if not stocks and bucket != "潜伏":
                continue
            rows.append(
                {
                    "theme": theme,
                    "badge": str(item.get("badge") or "").strip(),
                    "signal": str(item.get("signal") or "").strip(),
                    "stocks": stocks,
                }
            )
        if rows:
            buckets[bucket] = rows
    if not buckets:
        return ""

    meta = _theme_meta(payload)
    day = (payload.get("matrix") or {}).get("day") or {}
    drivers = {
        str(line.get("name") or ""): str(line.get("driver") or "")
        for line in (day.get("lines") or [])
    }
    movers: List[Dict[str, Any]] = []
    seen = set()
    for card in payload.get("theme_watch") or []:
        theme = str(card.get("theme") or "")
        for m in card.get("members") or []:
            name = str(m.get("name") or "").strip()
            key = (theme, name.replace(" ", ""))
            if not name or key in seen:
                continue
            seen.add(key)
            movers.append(
                {
                    "name": name,
                    "code": str(m.get("code") or "").strip(),
                    "board": str(m.get("board") or "").strip(),
                    "theme": theme,
                    "source": str(m.get("source") or "").strip(),
                }
            )

    # 滞后时 _theme_meta 只给家数不给龙头（它不肯把上一场的龙头挂到今天的题材
    # 上）。但早报的「市场载体」那一行最需要龙头，所以从当日成员里按连板高度补
    # 一个——那是今天的票，不是借来的。
    by_theme: Dict[str, List[Dict[str, Any]]] = {}
    for m in movers:
        by_theme.setdefault(m["theme"], []).append(m)

    def _boards(label: str) -> int:
        if label == "首板":
            return 1
        digits = re.sub(r"\D", "", label or "")
        return int(digits) if digits else 0

    leaders = []
    for name, info in meta.items():
        leader = str(info.get("leader") or "")
        board = ""
        if not leader:
            pool = [m for m in by_theme.get(name, []) if m.get("board")]
            if pool:
                best = max(pool, key=lambda m: _boards(m.get("board") or ""))
                leader = best.get("name") or ""
                board = best.get("board") or ""
        leaders.append(
            {
                "theme": name,
                "count": info.get("count"),
                "leader": leader,
                "board": board,
                "driver": drivers.get(name) or "",
            }
        )

    # 观察点与明日风险。它们一直只写在「趋势展望」的正文段落里，次日早报
    # 要逐条回检时读不到，等于没写。只收有条件的：判不了的不往下传。
    watch = []
    for item in read.get("watch") or []:
        if not isinstance(item, dict):
            continue
        cond = str(item.get("if") or "").strip()
        then = str(item.get("then") or "").strip()
        if not cond or not then:
            continue
        watch.append(
            {
                "kind": str(item.get("kind") or "观察点").strip(),
                "if": cond,
                "then": then,
                "metric": str(item.get("metric") or "其他").strip(),
            }
        )

    doc = {
        "version": 1,
        "date": str((payload.get("kpi") or {}).get("date") or ""),
        "buckets": buckets,
        "watch": watch,
        "leaders": leaders,
        "movers": movers,
        "blocked": [],
    }
    payload_json = json.dumps(doc, ensure_ascii=False).replace("</", "<\\/")
    return (
        f'<script type="application/json" id="next-day-brief">{payload_json}</script>\n'
    )


def _closed_html(payload: Dict[str, Any], page_url: str, closed: Dict[str, Any]) -> str:
    """休市日的一页：交代原因，只留外盘参考与今日人气榜。

    版式与交易日的页面同一套 CSS，读者从微信点进来不会觉得换了个站。诗句原来
    的位置留给休市那一句——那一天没有盘可复，写诗是硬凑，但那个位置不能空：
    读者翻到那里，要的正是「今天为什么没有盘」。

    盘面、今日催化、信号、四段研判、第三方复盘、资金、主线、龙虎榜、监管、
    明日关注、选股参考一律不印。它们每一块都以「今天交易过」为前提。
    """
    date = str(payload.get("date") or "")
    line = str(closed.get("line") or "国内股市今日休市")
    overseas = render_sections(payload).get("overseas") or ""
    renqi = _renqi_html(payload)
    desc = f"{date} {line}：盘面、题材与研判不出，外盘参考与今日人气榜照常。"
    cover_url = (
        page_url.split("/post-market/")[0] + "/assets/cover.png"
        if "/post-market/" in page_url
        else ""
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Kenny's Horizon {_esc(date)} 休市提示 | Kenny's Horizon</title>
<meta name="description" content="{_esc(desc)}">
<meta property="og:title" content="Horizon 休市提示：{_esc(date)}">
<meta property="og:description" content="{_esc(desc)}">
<meta property="og:url" content="{_esc(page_url)}">
<meta property="og:image" content="{_esc(cover_url)}">
<meta property="og:image:width" content="600">
<meta property="og:image:height" content="600">
<meta property="og:type" content="article">
<meta name="theme-color" content="#7a3b1e">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<style>{_PAGE_CSS}{EXTRA_CSS}{_THEME_OVERRIDE}
footer{{margin-top:34px;padding-top:16px;border-top:1px solid #eff0f1;
  font-size:12px;line-height:1.8;color:#98a2b3}}
</style></head><body>
<header class="page-header">
<h1 class="project-name">Kenny's Horizon {_esc(date)} 休市提示</h1>
</header>
<main>
<div class='read poem-block'><p class='poem'>「{_esc(line)}」</p></div>
<div class='read verdict-block'><p class='verdict'>今日没有盘面可复盘：盘面、题材、龙虎榜与研判均不出。下面只保留不受休市影响的两块。</p></div>
{overseas}
{renqi}
<footer>
本报告由 Kenny’s Horizon 智能体基于市场信息自动生成，不构成任何投资建议。
</footer>
</main></body></html>"""


def _mainline_keys(payload: Dict[str, Any]) -> List[str]:
    """当日真正有涨停的主线名。零涨停、也没前值的线不算。"""
    lines = (payload.get("matrix") or {}).get("lines") or []
    return [
        str(r.get("line") or "").strip()
        for r in lines
        if str(r.get("line") or "").strip() and (r.get("today") or r.get("prev"))
    ]


def _on_mainline(row: Dict[str, Any], idx_themes: List[str], keys: List[str]) -> bool:
    """这只票的题材能不能对上当日主线：sector 与索引题材任一对上即可。"""
    tags = [str(row.get("sector") or "").strip()] + [str(t).strip() for t in idx_themes]
    for tag in tags:
        if not tag:
            continue
        for key in keys:
            if key and (key in tag or tag in key):
                return True
    return False


def render_html(payload: Dict[str, Any], read: Any, page_url: str) -> str:
    """One self-contained page wearing the daily digest's clothes.

    The morning page is a Jekyll Cayman document: a blue-to-green banner, green
    section headings, one white column. The evening brief keeps that, and then
    pays for it on a phone — the matrix is a list rather than a seven-column
    table, because at 430pt a table either shrinks the type or scrolls sideways,
    and both lose the comparison it exists to make.
    """
    closed = payload.get("closed") or {}
    if closed:
        return _closed_html(payload, page_url, closed)
    kpi = payload.get("kpi") or {}
    matrix = payload.get("matrix") or {}
    day = matrix.get("day") or {}
    lines = matrix.get("lines") or []
    # 每日主线块常滞后一个交易日，而且 payload 里不一定带 stale 这个键：
    # 11-20 的 day 只有 date/phase/degree/leader/lines，`day.get("stale")` 取到
    # None 就直接落到 elif，把 11-19 的光刻机（胶）11 家印在当日标题下。这里按
    # 日期自己判一次，和 _theme_meta 用的是同一条规则。
    dates = matrix.get("dates") or []
    stale = day.get("stale")
    if stale is None:
        stale = bool(day.get("date") and dates and day.get("date") != dates[0])
    picks = payload.get("filter") or {}
    concepts = payload.get("concepts") or {}
    # 盘面重算必须排在 render_sections 之前：那一块直接读 payload 里的卡片数据。
    _panel_fix(payload)
    extra = render_sections(payload)
    # 卡片名是源站字段直出，换成读者看得懂的写法（值已带「家」）。
    extra["panel"] = extra.get("panel", "").replace(">新高/新低63日<", ">63日新高 / 新低<")
    catalyst_html = _catalyst_html(payload)
    date = kpi.get("date") or ""

    line_rows = []
    faded_rows = []
    for l in lines:
        # Two shapes matter after the close: lines that drew limit-ups today,
        # and lines that had them yesterday and lost them. A line dark for two
        # sessions is history, and the page is about tomorrow.
        if l["today"] == 0 and l["prev"] == 0:
            continue
        if l["today"] == 0:
            # 昨日有、今日归零：不是今天的主线，单独放「今天断档」一栏，
            # 不让 0 家涨停的行混进主线表被读成今日主线。
            # 标签只写「今日 0 涨停」是事实，读者看不出该干什么，所以标签
            # 和行尾都要给读法：接力断了，别按昨天强度追，等重新出现涨停再看。
            faded_rows.append(
                "<li class='line faded'>"
                f"<div class='line-h'><b>{_esc(l['line'])}</b>"
                "<span class='tag mute'>今日 0 家 · 断档</span></div>"
                f"<div class='line-n'>昨日 {l['prev']} 家 → 今日 <b>0</b> 家"
                f"{' · 显著降温' if l['prev'] >= 5 else ''} · "
                f"当日涨停数<span class='down'>{l['delta1']:+d}</span> · "
                f"较过去3天日均涨停数<span class='{_pct_class(str(l['delta3']))}'>{l['delta3']:+d}</span> · "
                f"今日断档</div>"
                f"<div class='line-n'>读法：今天这条线没有资金接力，"
                f"别按昨天的强度去追；等它重新出现涨停再回上面主线表看。</div></li>"
            )
            continue
        line_rows.append(
            "<li class='line'>"
            f"<div class='line-h'><b>{_esc(l['line'])}</b>"
            f"<span class='tag {_state_class(l['state'])}'>{_esc(l['state'])}</span></div>"
            f"<div class='line-n'>今日 <b>{l['today']}</b> 家涨停 · 昨日 {l['prev']} 家 · "
            f"当日涨停数<span class='{_pct_class(str(l['delta1']))}'>{l['delta1']:+d}</span> · "
            f"较过去3天日均涨停数<span class='{_pct_class(str(l['delta3']))}'>{l['delta3']:+d}</span> · "
            f"连续{l['streak']}天进入主线</div></li>"
        )

    stats = [
        (kpi.get("limit_up"), "涨停（封板）"),
        (kpi.get("limit_down"), "跌停"),
        (kpi.get("lianban"), "连板"),
        (kpi.get("max_board"), "最高板"),
        (f"{kpi.get('seal_rate_pct')}%", "封板率（封板/触及）"),
        (kpi.get("zhaban"), "炸板"),
        (kpi.get("adv"), "上涨"),
        (kpi.get("dec"), "下跌"),
    ]
    stat_html = "".join(
        f"<div class='stat'><b>{_esc(v)}</b><span>{_esc(k)}</span></div>" for v, k in stats
    )

    # 「主线强攻」是第三方模板名，装的是它自己口径下的强势股，不一定在当日主线上：
    # 2026-12-02 九阳股份（智能家居·净水概念）排在第 5，而当日 13 条主线里没有它，
    # 挂在「主线强攻」下面等于告诉读者这是今天资金聚集的方向。题材对不上就剔掉，
    # 剔完为空则整块不印，不拿别的票补。
    mainline_keys = _mainline_keys(payload)
    pick_blocks = []
    seen_pick: Dict[str, str] = {}
    for label in _pick_order(picks):
        block = picks.get(label) or {}
        body = []
        dropped = 0
        for r in block.get("rows", []):
            # 面板的 sector 是连板网口径，索引的 themes 是同花顺口径；两个都印，
            # 因为它们经常不是同一个名字（厨房小家电 / 家用电器），读者要的是覆盖面。
            idx = (concepts.get(r.get("code") or "") or {}).get("themes") or []
            idx_themes = [t for t in idx[:2] if t != (r.get("sector") or "")]
            if label == "主线强攻" and mainline_keys and not _on_mainline(r, idx_themes, mainline_keys):
                dropped += 1
                continue
            sub = " · ".join(
                x
                for x in [r.get("code") or "", r.get("sector") or "", "/".join(idx_themes)]
                if x
            )
            name_key = str(r.get("name") or "")
            if name_key and name_key in seen_pick:
                body.append(
                    "<tr>"
                    f"<td class='rk'>{_esc(str(len(body) + 1))}</td>"
                    f"<td class='nm'><b>{_esc(r['name'])}</b>"
                    f"<span class='sub'>{_esc(sub)}</span></td>"
                    f"<td class='num' colspan='2'>另见「{_esc(seen_pick[name_key])}」</td>"
                    "</tr>"
                )
                continue
            if name_key:
                seen_pick[name_key] = label
            body.append(
                "<tr>"
                f"<td class='rk'>{_esc(str(len(body) + 1))}</td>"
                f"<td class='nm'><b>{_esc(r['name'])}</b>"
                f"<span class='sub'>{_esc(sub)}</span></td>"
                f"<td class='num {_pct_class(r['gain60'])}'>{_esc(r['gain60'])}</td>"
                f"<td class='num {_pct_class(r['from_high60'])}'>{_esc(high_position(r['from_high60'], long=False))}</td>"
                "</tr>"
            )
        # 副标题只留筛选口径：总只数和「免费可见前 5」都是数据源的取数边界，
        # 不是读者要判断的东西，去掉之后标题下面直接接这一档怎么筛的。
        why = block.get("why") or ""
        if dropped:
            why = (why + " " if why else "") + f"已剔除 {dropped} 只题材不在当日主线的票。"
        if not body:
            continue
        pick_blocks.append(
            f"<h2>{_esc(label)}</h2>"
            + (f"<p class='hint'>{_esc(why)}</p>" if why else "")
            + "<table><colgroup><col style='width:26px'><col>"
            "<col style='width:82px'><col style='width:88px'></colgroup>"
            "<thead><tr><th>#</th><th>个股 / 题材</th><th>60日涨幅</th><th>60日高点</th></tr></thead>"
            "<tbody>" + "".join(body) + "</tbody></table>"
        )

    pick_section = (
        f"<h2>第三方信源选股参考</h2>{''.join(pick_blocks)}" if pick_blocks else ""
    )

    renqi_section = _renqi_html(payload, seen_pick)

    # 标题下面不印口径说明：读者要的是「这条线有多强」，不是「家数怎么归位的」。
    # 「较过去 3 天日均涨停数」自带参照物，口径在标签里就说完了；断档的线由下方
    # 那一栏的标题与读法交代，不必在这里再导一次航。
    lines_section = (
        f"<h2>主线追踪</h2>"
        f"<ul class=\"lines\">{''.join(line_rows)}</ul>"
        if line_rows
        else ""
    )

    if faded_rows:
        lines_section += (
            f"<h2>今日断档主线</h2>"
            f"<p class='note'>这几条线昨天还有涨停，今天一家都没有。"
            f"对读者的意思：资金今天没在这条线上接力，昨天那种强度不能照搬，"
            f"所以不算今日主线、也不进主线强度排序；但断一天不等于这条线结束，"
            f"等它重新出现涨停（哪怕只有 1 家）再回上面的主线表看。"
            f"连续两天以上为 0 的，暂时不用盯。</p>"
            f"<ul class='lines'>{''.join(faded_rows)}</ul>"
        )

    # The model returns verdicts, not prose blocks: a headline that states the
    # call, four sections that each defend one, three buckets of names to watch,
    # and an explicit dissent against the site's own review.
    if isinstance(read, str):
        read = {"headline": "", "sections": [{"h": "", "p": p} for p in read.split("\n") if p.strip()]}
    read = read or {}
    next_day = _next_day_block(payload, read)
    # 开篇诗句与定性各自成块，才能插到「盘面」之前：诗句字号与定性同级、只靠
    # 颜色区分；出处三行是小字同色，读者一眼看出是标注而不是第二句诗。
    poem_html = ""
    poem = _poem_text(read.get("poem"))
    if poem:
        src = _poem_from(read.get("poem_from"))
        ann = [
            f"——{src}" if src else "",
            _poem_year(read.get("poem_year")),
            _poem_by(read.get("poem_by")),
        ]
        ann = [x for x in ann if x]
        from_html = (
            "<p class='poem-from'>" + "<br>".join(_esc(x) for x in ann) + "</p>"
            if ann
            else ""
        )
        # 四句分两行，两句的旧格式仍是一行。
        rows = "<br>".join(_esc(x) for x in _poem_lines(poem))
        poem_html = (
            "<div class='read poem-block'>"
            f"<p class='poem'>「{rows}」</p>{from_html}</div>"
        )
    verdict_html = ""
    if read.get("headline"):
        verdict_html = (
            f"<div class='read verdict-block'><p class='verdict'>"
            f"{_esc(read['headline'])}</p></div>"
        )

    insight_html = ""
    dissent_html = ""
    focus_html = ""
    # 昨日观点回检排在盘后洞察之后：先看完今天的判断，再看昨天那句话兑现没有。
    recap_html = _recap_html(read)
    if read.get("sections"):
        parts = []
        sections = list(read["sections"])
        watch = read.get("watchlist") or []
        # 模型偶尔仍按老契约把「重点关注个股」写成第六段；有结构化名单时以名单为准
        if watch and sections and "个股" in (sections[-1].get("h") or ""):
            sections = sections[:-1]
        for sec in sections:
            # 2026-12-16 用户修订：隔夜外盘传导观察 → 开盘异动盘后对比 → 盘面变动归因。
            if "归因" in (sec.get("h") or ""):
                morning_blocks = _morning_blocks_html(payload)
                if morning_blocks:
                    parts.append(morning_blocks)
            if sec.get("h"):
                parts.append(f"<h3>{_esc(sec['h'])}</h3>")
            parts.append(f"<p>{_esc(sec['p'])}</p>")
        insight_html = f"<h2>盘后洞察</h2><div class='read'>{''.join(parts)}</div>"
        focus = read.get("focus") or {}
        if focus:
            focus_html = _focus_html(
                focus,
                _theme_meta(payload),
                _filter_pos(payload),
                _lhb_map(payload),
                _theme_members(payload),
            )
        elif watch:
            # Replies written before the three-bucket contract still render.
            focus_html = _watch_html(watch, _theme_meta(payload))
            if read.get("tomorrow_candidates"):
                focus_html += _tomorrow_html(
                    read["tomorrow_candidates"], _filter_pos(payload)
                )
        dis = _dissent_view(read.get("dissent"))
        if dis["checks"] or dis["summary"]:
            block = _dissent_html(dis)
            if block:
                # 对比块从盘后洞察里拆出来，紧跟「第三方复盘」之后单独成段。
                dissent_html = f"<div class='read'>{block}</div>"

    top = [l for l in lines if l.get("today", 0) > 0]
    if top:
        lede = (
            f"涨停 {kpi.get('limit_up')} 家、封板率 {kpi.get('seal_rate_pct')}%，"
            f"{kpi.get('emotion_phase') or ''}；最强的是{top[0]['line']}，{top[0]['today']} 家涨停。"
        )
    else:
        lede = (
            f"涨停 {kpi.get('limit_up')} 家、封板率 {kpi.get('seal_rate_pct')}%，"
            f"{kpi.get('emotion_phase') or ''}；今天没有产业线录得涨停。"
        )

    # The model's headline already states the call; printing the script's lede
    # above it would say the same thing twice in the first screenful.
    lede_html = "" if read.get("headline") else f'<p class="lede">{_esc(lede)}</p>'

    mood = kpi.get("emotion_phase") or ""
    degree = day.get("degree")
    mood_text = f"{mood} {degree}°" if degree is not None else mood

    # 微信转发卡片只展示描述的前一小段，所以把当天的定性放到最前面，
    # 后面接一句数据；没有 headline 时退回 lede，不留空描述。
    card_head = str((read or {}).get("headline") or "").strip() if isinstance(read, dict) else ""
    card_desc = "｜".join([x for x in (card_head, lede) if x]).strip()[:110]
    # 封面图放在站点公共的 assets/ 下，和早报封面同目录：post-market/ 这个
    # 目录是运行时才生成的，main 分支上并不存在，放那里要先手工建目录。
    cover_url = (
        page_url.split("/post-market/")[0] + "/assets/cover.png"
        if "/post-market/" in page_url
        else ""
    )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Kenny's Horizon {_esc(date)} 盘后洞察晚报 | Kenny's Horizon</title>
<meta name="description" content="{_esc(card_desc)}">
<meta property="og:title" content="Horizon 盘后洞察晚报：{_esc(date)}">
<meta property="og:description" content="{_esc(card_desc)}">
<meta property="og:url" content="{_esc(page_url)}">
<meta property="og:image" content="{_esc(cover_url)}">
<meta property="og:image:width" content="600">
<meta property="og:image:height" content="600">
<meta property="og:type" content="article">
<meta name="theme-color" content="#7a3b1e">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<style>{_PAGE_CSS}{EXTRA_CSS}{_THEME_OVERRIDE}
footer{{margin-top:34px;padding-top:16px;border-top:1px solid #eff0f1;
  font-size:12px;line-height:1.8;color:#98a2b3}}
</style></head><body>
<header class="page-header">
<h1 class="project-name">Kenny's Horizon {_esc(date)} 盘后洞察晚报</h1>
</header>
<main>
{poem_html}
{verdict_html}
{lede_html}
<h2>盘面</h2>
<div class="stats">{stat_html}</div>
{extra['panel']}
{catalyst_html}
{extra['overseas']}
{extra['signals']}
{insight_html}
{recap_html}
{_prior_result_html(payload)}
{extra['review']}
{dissent_html}
{extra['flows']}
{lines_section}
{extra['strength']}
{focus_html}
{_risk_html(payload)}
{pick_section}
{_resonance_html(payload)}
{_lhb_html(payload)}
{_regulatory_html(payload)}
{renqi_section}
<footer>
本报告由 Kenny’s Horizon 智能体基于市场信息自动生成，不构成任何投资建议。
</footer>
</main>
{next_day}</body></html>"""
