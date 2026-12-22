# -*- coding: utf-8 -*-
p = 'scripts/post_market.py'
s = open(p, encoding='utf-8').read()

# 1) 提示词规则（放在成交额变化照拄那条之后）
anchor = '    成交额变化一律照拄 breadth.turnover_change（如「较前日 -48亿」，四舍五入到亿），不得自己相减、不得截断成 -47 亿；写成交额就写「1.35 万亿（-48 亿）」，与页头同一写法。'
assert s.count(anchor) == 1
add = anchor + '\n    成交额方向词只能用符号定（2026-12-22 审计 P1-3）：breadth.turnover_change 为正只能写「放量」、为负只能写「缩量」、为 0 写「持平」；不得凭涨跌家数、涨停数或「资金退潮」的感觉写方向词，盘面总结、重点信号、昨日回检三段同此规则。反例：12-22 成交额 1.43 万亿、较前日 +741 亿（放量），昨日回检却写「缩量分化」。'
s = s.replace(anchor, add)

# 2) 校验函数（只报不改），放在 _check_focus_contract 之前
anchor2 = 'def _check_focus_contract(read: Any) -> None:'
assert s.count(anchor2) == 1
helper = '''def _check_turnover_wording(payload: Dict[str, Any], read: Any) -> None:
    """2026-12-22 审计 P1-3：成交额方向词必须与量差同号。

    只当哨兵：breadth.turnover_change 为正（放量）时正文出现「缩量」，或为负时
    出现「放量」，记一条 WARNING 供复盘，不改正文（措辞由提示词约束）。
    """
    if not isinstance(read, dict):
        return
    try:
        sub_text = str(((build_model_input(payload).get("breadth") or {}).get("turnover_change") or ""))
    except Exception:  # noqa: BLE001 - 取不到量差就不检查
        return
    hit = re.search(r"([+-]?\d[\d,]*)\s*亿", sub_text)
    if not hit:
        return
    try:
        change = float(hit.group(1).replace(",", ""))
    except ValueError:
        return
    wrong = "缩量" if change > 0 else ("放量" if change < 0 else None)
    if not wrong:
        return

    texts: List[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, str):
            texts.append(node)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(read)
    for text in texts:
        if wrong in text:
            print(
                f"turnover: 成交额较前日 {change:+.0f}亿，正文却写「{wrong}」：{text[:80]}",
                file=sys.stderr,
            )


'''
s = s.replace(anchor2, helper + anchor2)

# 3) 调用点
anchor3 = '    _check_focus_contract(summary)\n    _sanitize_focus_notes(payload, summary)\n'
assert s.count(anchor3) == 1
s = s.replace(anchor3, anchor3 + '    _check_turnover_wording(payload, summary)\n')

open(p, 'w', encoding='utf-8', newline='').write(s)
print('OK')
