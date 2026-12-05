import json, time, urllib.request as u
from pathlib import Path
Q = chr(38)
UA = 'Mozilla/5.0'
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'log/member_industry.json'
old = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
out = {}
for pn in range(1, 70):
    url = ('http://push2.eastmoney.com/api/qt/clist/get?pn=' + str(pn) + Q + 'pz=100' + Q + 'po=1' + Q + 'np=1' + Q + 'fltt=2' + Q + 'invt=2' + Q + 'fid=f3' + Q + 'fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048' + Q + 'fields=f12,f14,f100')
    rows = []
    for k in range(5):
        try:
            rq = u.Request(url, headers={'User-Agent': UA})
            d = json.loads(u.urlopen(rq, timeout=20).read().decode('utf-8'))
            rows = (d.get('data') or {}).get('diff') or []
            break
        except Exception:
            time.sleep(2)
    if not rows:
        break
    for r in rows:
        out[str(r.get('f12'))] = r.get('f100') or ''
    time.sleep(0.5)
if not out:
    print('FAIL no rows, file untouched')
else:
    old.update(out)
    OUT.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
    print('ok', len(out), len(old))
