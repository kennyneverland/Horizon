# -*- coding: utf-8 -*-
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
p = "scripts/lianban_extra.py"
s = open(p, encoding="utf-8").read()

# 1) \u52a0\u53ef\u6d4b\u7684\u7a97\u53e3\u5206\u4f4d\u51fd\u6570
old_fn = '''def _pct_rank(values: List[float], x: float) -> Optional[float]:'''
assert old_fn in s
new_fn = '''def _rank_window(values: List[float], x: float, limit: int = 250) -> Dict[str, Any]:
    """\u5206\u4f4d + \u5b9e\u9645\u53d6\u5230\u7684\u7a97\u53e3\u957f\u5ea6\u3002\u9875\u9762\u884c\u6570\u4e0d\u591f\u65f6\uff0c\u5206\u4f4d\u7167\u5b9e\u6709\u884c\u7b97\uff0c\u5e76\u628a\u5b9e\u9645\u7a97\u53e3\u4e00\u8d77\u4ea4\u4ee3\uff0c\u4e0d\u628a 200 \u5929\u5199\u6210 250 \u5929\u3002

    \u62bd\u51fa\u6765\u662f\u4e3a\u4e86\u80fd\u5355\u72ec\u6d4b\uff1a\u5f53\u65e5\u5206\u4f4d\u9ad8\u4f4e\u76f4\u63a5\u5f71\u54cd\u300c\u653e\u91cf\u8fd8\u662f\u7f29\u91cf\u300d\u7684\u7ed3\u8bba\uff0c\u7b97\u9519\u4e00\u4e2a\u7a97\u53e3\u5c31\u628a\u6574\u6bb5\u5f52\u56e0\u5e26\u504f\u3002
    """
    vals = [v for v in values if isinstance(v, (int, float))]
    window = vals[-limit:] if limit else vals
    return {"pct": _pct_rank(window, x), "window": len(window)}


def _pct_rank(values: List[float], x: float) -> Optional[float]:'''
s = s.replace(old_fn, new_fn, 1)

# 2) \u7528\u51fd\u6570\u66ff\u6389\u5185\u8054\u5207\u7247
old_blk = '''        "pct_rank_250d": {
            "turnover": _pct_rank(series("amt")[-250:], amt),
            "turnover_ma20": _pct_rank(series("amt_ma20")[-250:], amt20),
            "window": min(250, len(rows)),
        },'''
assert old_blk in s, "block"
new_blk = '''        "pct_rank_250d": {
            "turnover": r250_amt["pct"],
            "turnover_ma20": r250_ma20["pct"],
            "window": r250_amt["window"],
        },'''
s = s.replace(old_blk, new_blk, 1)

# 3) \u5728 return \u524d\u7b97\u4e24\u4e2a\u7a97\u53e3
old_ret = '''    return {
        "window_sessions": len(rows),'''
assert old_ret in s
new_ret = '''    r250_amt = _rank_window(series("amt"), amt)
    r250_ma20 = _rank_window(series("amt_ma20"), amt20)
    return {
        "window_sessions": len(rows),'''
s = s.replace(old_ret, new_ret, 1)
open(p, "w", encoding="utf-8", newline="").write(s)
print("ok refactor")
