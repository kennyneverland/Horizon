"""业绩快照：营收同比、净利同比、销售毛利率。

数据源：东财 datacenter RPT_LICO_FN_CPD（2026-12-05 实测，全市场 5843 只，
11 页×500 条，2.6 秒）。字段：YSTZ 营收同比、SJLTZ 净利同比、XSMLL 销售毛利率，
均为百分数数值。

用法：
  python scripts/fundamentals.py --refresh        # 强制重拉并落盘
  python scripts/fundamentals.py --show 002261    # 看单只

口径：
  · 一次拉全市场，不逐只请求；
  · 缓存按报告期落盘（data/fundamentals/2026-09-30.json）；
  · 缓存有效期 1 天：财报季每天都有人披露，7 天会把新亏损藏起来；
  · 每次调用先探测当前报告期（1 次请求），报告期变了立即重拉，不等过期；
  · 取不到就是 null，不填 0、不用上一期顶替；
  · 任何异常都 fail-open，不让财报拖垮晚报。
"""
import glob
import json
import os
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
CACHE_DIR = os.path.join("data", "fundamentals")
MAX_AGE_DAYS = 1
FIELDS = (
    "SECURITY_CODE,SECURITY_NAME_ABBR,REPORTDATE,YSTZ,SJLTZ,XSMLL,NOTICE_DATE"
)


def _get(params):
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
    return json.loads(raw)


def latest_report_date():
    """最近的报告期：从当年往前试四个季末，第一个有量的就用。"""
    today = time.strftime("%Y-%m-%d")
    year = int(today[:4])
    cands = []
    for y in (year, year - 1):
        for md in ("12-31", "09-30", "06-30", "03-31"):
            cands.append(f"{y}-{md}")
    cands = [c for c in cands if c <= today]
    for date in cands:
        try:
            d = _get(
                {
                    "reportName": "RPT_LICO_FN_CPD",
                    "columns": "SECURITY_CODE",
                    "pageNumber": 1,
                    "pageSize": 1,
                    "filter": f"(REPORTDATE='{date}')",
                }
            )
        except Exception:  # noqa: BLE001
            continue
        if ((d.get("result") or {}).get("count") or 0) > 1000:
            return date
    return ""


def fetch_all(date="", page_size=500):
    """拉全市场一期的三项指标，返回 {code: {...}}。"""
    date = date or latest_report_date()
    if not date:
        return {}, ""
    out = {}
    for page in range(1, 40):
        d = _get(
            {
                "reportName": "RPT_LICO_FN_CPD",
                "columns": FIELDS,
                "pageNumber": page,
                "pageSize": page_size,
                "sortColumns": "SECURITY_CODE",
                "sortTypes": "1",
                "filter": f"(REPORTDATE='{date}')",
            }
        )
        rows = (d.get("result") or {}).get("data") or []
        if not rows:
            break
        for r in rows:
            code = str(r.get("SECURITY_CODE") or "").strip()
            if len(code) != 6:
                continue
            out[code] = {
                "name": (r.get("SECURITY_NAME_ABBR") or "").strip(),
                "report": date,
                "ystz": r.get("YSTZ"),
                "sjltz": r.get("SJLTZ"),
                "xsmll": r.get("XSMLL"),
            }
    return out, date


def save(rows, date):
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"{date}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"report": date, "rows": rows}, fh, ensure_ascii=False)
    print(f"fundamentals: {len(rows)} 只 -> {path}")
    return path


def _newest_cache():
    files = sorted(glob.glob(os.path.join(CACHE_DIR, "*.json")))
    return files[-1] if files else ""


def _read_cache(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data.get("rows") or {}, str(data.get("report") or "")
    except Exception:  # noqa: BLE001
        return {}, ""


def load_or_fetch(max_age_days=MAX_AGE_DAYS):
    """缓存优先，但报告期一变立即重拉；任何异常都返回空字典。"""
    path = _newest_cache()
    cached, cached_report = _read_cache(path) if path else ({}, "")
    fresh = bool(path) and (time.time() - os.path.getmtime(path)) / 86400 <= max_age_days

    # 报告期探测：一次请求，专门盯新季报。探测失败就当没变，不重拉。
    current = ""
    try:
        current = latest_report_date()
    except Exception:  # noqa: BLE001
        current = ""

    if cached and fresh and (not current or current == cached_report):
        return cached

    try:
        rows, date = fetch_all(current)
        if rows:
            save(rows, date)
            return rows
    except Exception as exc:  # noqa: BLE001
        print(f"fundamentals: 拉取失败 {exc}", file=sys.stderr)
    return cached


def note_for(row):
    """只把变差的写成一句风险提示；变好的不写，不抢推荐理由的位置。"""
    if not isinstance(row, dict):
        return ""
    bits = []
    sj = row.get("sjltz")
    ys = row.get("ystz")
    if isinstance(sj, (int, float)) and sj < 0:
        bits.append(f"净利同比 {sj:+.1f}%")
    if isinstance(ys, (int, float)) and ys < 0:
        bits.append(f"营收同比 {ys:+.1f}%")
    if not bits:
        return ""
    return "近一期" + "、".join(bits)


def main(argv):
    if "--refresh" in argv:
        rows, date = fetch_all()
        if not rows:
            print("fundamentals: 未取到数据", file=sys.stderr)
            return 1
        save(rows, date)
        return 0
    if "--show" in argv:
        code = argv[argv.index("--show") + 1]
        rows = load_or_fetch()
        row = rows.get(code)
        print(json.dumps(row, ensure_ascii=False))
        print("note:", note_for(row))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
