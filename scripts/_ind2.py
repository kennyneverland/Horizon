import json, urllib.request as u
Q = chr(38)
base = 'http://push2.eastmoney.com/api/qt/clist/get?pn=1' + Q + 'pz=6000' + Q + 'po=1' + Q + 'np=1' + Q + 'fltt=2' + Q + 'invt=2' + Q + 'fid=f3' + Q + 'fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048' + Q + 'fields=f12,f14,f100'
d = json.loads(u.urlopen(base, timeout=20).read().decode('utf-8'))
rows = (d.get('data') or {}).get('diff') or []
print(len(rows))
out = {str(r.get('f12')): (r.get('f100') or '') for r in rows}
print(len([v for v in out.values() if v]))
print(list(out.items())[:3])
json.dump(out, open('log/member_industry.json', 'w', encoding='utf-8'), ensure_ascii=False)
