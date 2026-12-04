# -*- coding: utf-8 -*-
import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
p = "scripts/lianban_extra.py"
s = open(p, encoding="utf-8").read()

old = '''            "turnover_ma20_yi": amt20,
            "turnover_vs_ma20_pct": round((amt / amt20 - 1) * 100, 1) if amt and amt20 else None,'''
assert old in s, "today anchor"
new = '''            "turnover_ma20_yi": amt20,
            "turnover_vs_ma20_pct": round((amt / amt20 - 1) * 100, 1) if amt and amt20 else None,
            # \u500d\u6570\uff1a\u6a21\u578b\u5224\u300c\u653e\u91cf\u300d\u8981\u62ff 1 \u505a\u5206\u754c\uff0c\u767e\u5206\u6bd4\u5bb9\u6613\u88ab\u5f53\u6210\u500d\u6570\u8bfb\u9519\u3002
            "turnover_vs_ma20_x": round(amt / amt20, 2) if amt and amt20 else None,'''
s = s.replace(old, new, 1)

old2 = '''        "pct_rank_60d": {
            "up_ratio": _pct_rank(series("up_ratio"), today.get("up_ratio")),
            "turnover": _pct_rank(series("amt"), amt),
            "above_ma20": _pct_rank(series("above_ma20"), today.get("above_ma20")),
            "new_low_63": _pct_rank(series("nl"), today.get("nl")),
            "stage4": _pct_rank(series("stage4"), today.get("stage4")),
        },'''
assert old2 in s, "pct anchor"
new2 = '''        "pct_rank_60d": {
            "up_ratio": _pct_rank(series("up_ratio"), today.get("up_ratio")),
            "turnover": _pct_rank(series("amt"), amt),
            "above_ma20": _pct_rank(series("above_ma20"), today.get("above_ma20")),
            "new_low_63": _pct_rank(series("nl"), today.get("nl")),
            "stage4": _pct_rank(series("stage4"), today.get("stage4")),
        },
        # \u6210\u4ea4\u989d\u957f\u7a97\u53e3\u5206\u4f4d\u300260 \u65e5\u5206\u4f4d\u53ea\u80fd\u8bf4\u300c\u8fd1\u4e24\u4e2a\u6708\u504f\u51b7\u300d\uff0c\u8bf4\u4e0d\u4e86\u300c\u8fd1\u4e00\u5e74\u6700\u51b7\u300d\u3002
        # \u9875\u9762\u884c\u6570\u4e0d\u591f 250 \u65f6\u53ea\u7528\u5b9e\u6709\u884c\u6570\uff0c\u5e76\u5728 window \u91cc\u5199\u660e\u5b9e\u9645\u7a97\u53e3\uff0c\u4e0d\u628a 200 \u5929\u5199\u6210 250 \u5929\u3002
        "pct_rank_250d": {
            "turnover": _pct_rank(series("amt")[-250:], amt),
            "turnover_ma20": _pct_rank(series("amt_ma20")[-250:], amt20),
            "window": min(250, len(rows)),
        },'''
s = s.replace(old2, new2, 1)
open(p, "w", encoding="utf-8", newline="").write(s)
print("ok lianban_extra")
