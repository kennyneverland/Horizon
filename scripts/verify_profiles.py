import json, sys, time, urllib.request as u
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parent.parent
PROF = ROOT / 'log/member_profiles_audit.json'
OUT = ROOT / 'log/verify_profiles.json'
HDR = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://emweb.securities.eastmoney.com/'}

def pref(c):
    return 'BJ' if c.startswith('9') else ('SH' if c.startswith('6') else 'SZ')

def one(c):
    url = 'https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code=' + pref(c) + c
    for _ in range(3):
        try:
            d = json.loads(u.urlopen(u.Request(url, headers=HDR), timeout=15).read().decode('utf-8', 'ignore'))
            rows = [r for r in (d.get('zygcfx') or []) if str(r.get('MAINOP_TYPE')) == '2']
            if not rows:
                return ''
            latest = max(str(r.get('REPORT_DATE')) for r in rows)
            rows = [r for r in rows if str(r.get('REPORT_DATE')) == latest]
            parts = []
            for r in rows[:6]:
                name = (r.get('ITEM_NAME') or '').strip()
                if name:
                    parts.append(name + str(round((r.get('MBI_RATIO') or 0) * 100, 1)) + chr(37))
            return chr(12289).join(parts)
        except Exception:
            time.sleep(1.0)
    return None

def main():
    a = int(sys.argv[1])
    b = int(sys.argv[2])
    prof = json.loads(PROF.read_text(encoding='utf-8'))
    codes = [c for c, v in prof.items() if v][a:b]
    got = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for c, v in zip(codes, ex.map(one, codes)):
            got[c] = v
    old = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    old.update(got)
    OUT.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
    ok = sum(1 for c, v in got.items() if v is not None and v == prof[c])
    diff = [c for c, v in got.items() if v is not None and v != prof[c]]
    fail = [c for c, v in got.items() if v is None]
    print('range', a, b, 'n', len(codes), 'same', ok, 'diff', len(diff), 'fail', len(fail))
    for c in diff[:8]:
        print('D', c, prof[c][:36], chr(124), (got[c] or '')[:36])

main()
