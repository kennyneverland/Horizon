import io, py_compile, base64

p = 'scripts/post_market.py'
s = io.open(p, encoding='utf-8', newline='').read()
nl = '\r\n' if '\r\n' in s else '\n'

F = '''def _unify_from_high(payload: Dict[str, Any]) -> None:
    """面板票的 from_high 一律改用本地 60 日收盘口径。

    第三方模板那一列口径不明（很可能含当日最高价），与本地收盘口径并列时，
    同一只票会出现两个数（2026-12-04 拓维信息 −0.4% 与 −4.4%）。这里统一按
    本地收盘序列重算；取不到日线的写 None，不回填源站值。
    """
    rows = []
    for block in (payload.get("filter") or {}).values():
        rows.extend(r for r in (block.get("rows") or []) if isinstance(r, dict))
    if not rows:
        return
    ok = 0
    for row in rows:
        code = str(row.get("code") or "").strip()
        hit = None
        if len(code) == 6:
            hit, _reason = _kline_60_with_retry(code)
        val = (hit or {}).get("from_high")
        row["from_high60"] = val
        row["from_high"] = val
        name = str(row.get("name") or "").replace(" ", "")
        pos = (payload.get("focus_pos") or {}).get(name)
        if isinstance(pos, dict):
            pos["from_high"] = val
        ok += 1 if val else 0
    print(f"from_high: 面板 {ok}/{len(rows)} 只用本地收盘口径，其余留空", file=sys.stderr)


def _sort_lhb_by_ratio(payload: Dict[str, Any]) -> None:
    """龙虎榜按净买/流通市值排序，绝对净额只作展示。

    绝对净额奖励的是市值，不是资金强度：华胜天成净买/市值 0.86% 被写成
    「介入深」，荣联 3.57% 反而排在后面。这里把排序键换成比例，拿不到比例
    的票排在末尾，不猜。
    """
    items = (payload.get("lhb") or {}).get("items") or []
    if not items:
        return

    def key(x: Any) -> float:
        try:
            return -float(str(x.get("net_pct_fmcap") or "").rstrip("%"))
        except ValueError:
            return 1e9

    items.sort(key=key)


'''
S = F.replace('\n', nl)

a = 'def _fill_focus_position('
assert s.count(a) == 1, 'anchor fill'
s = s.replace(a, S + a, 1)

c1 = '    _attach_lhb_strength(payload)'
assert s.count(c1) == 1, 'call attach'
s = s.replace(c1, c1 + nl + '    _sort_lhb_by_ratio(payload)', 1)

c2 = '    _fill_focus_position(payload, summary)'
assert s.count(c2) == 1, 'call fill'
s = s.replace(c2, c2 + nl + '    _unify_from_high(payload)', 1)

OLD = '- lhb 是龙虎榜净买额前 15，net 是买入前五合计减卖出前五合计'
NEW = ('- lhb 是龙虎榜净买额前 15，已按 net_pct_fmcap（净买/流通市值）从高到低排序。'
       '比较「资金介入深浅」只能用这个比例，绝对净额只作辅助，不许拿净额大小当深浅证据；'
       'net 是买入前五合计减卖出前五合计')
if s.count(OLD) == 1:
    s = s.replace(OLD, NEW, 1)
    print('prompt: ok')
else:
    print('prompt: miss', s.count(OLD))

io.open(p, 'w', encoding='utf-8', newline='').write(s)
py_compile.compile(p, doraise=True)
print('compiled ok')
