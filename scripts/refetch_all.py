import json, sys, time, urllib.request as u
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / 'data/theme_pool/pool.json'
OUT = ROOT / 'log/profiles_emweb.json'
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
    pool = json.loads(POOL.read_text(encoding='utf-8'))['themes']
    cur = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    codes = [c for c in sorted({str(m.get('code')) for t in pool.values() for m in (t.get('members') or [])}) if not cur.get(c)][a:b]
    got = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for c, v in zip(codes, ex.map(one, codes)):
            got[c] = v
    old = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    for c, v in got.items():
        if v:
            old[c] = v
    OUT.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
    print('range', a, b, 'ok', len([v for v in got.values() if v]), 'fail', len([v for v in got.values() if v is None]), 'total', len(old))

main()
