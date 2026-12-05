import json, time, urllib.request as u, urllib.parse as p
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'log/industry_em.json'
BASE = 'https://datacenter.eastmoney.com/api/data/v1/get'
HDR = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://data.eastmoney.com/'}
def page(n):
    qs = p.urlencode({'reportName': 'RPT_F10_BASIC_ORGINFO', 'columns': 'SECURITY_CODE,SECURITY_NAME_ABBR,INDUSTRYCSRC1,EM2016', 'pageSize': 500, 'pageNumber': n, 'source': 'WEB', 'client': 'WEB'})
    rq = u.Request(BASE + chr(63) + qs, headers=HDR)
    d = json.loads(u.urlopen(rq, timeout=20).read().decode('utf-8'))
    r = d.get('result') or {}
    return r.get('data') or []
out = {}
n = 1
while n - 61:
    try:
        rows = page(n)
    except Exception:
        break
    if not rows:
        break
    for r in rows:
        c = str(r.get('SECURITY_CODE') or '')
        if c:
            out[c] = {'em': r.get('EM2016') or '', 'csrc': r.get('INDUSTRYCSRC1') or ''}
    print(n, len(out))
    n = n + 1
    time.sleep(0.2)
if out:
    old = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    old.update(out)
    OUT.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
    print('ok', len(out), len(old))
else:
    print('FAIL no rows, file untouched')
