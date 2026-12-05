import json, time, urllib.request as u
from pathlib import Path
Q = chr(38)
E = chr(61)
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'log/member_industry.json'
HDR = {'User-Agent': 'Mozilla/5.0', 'Referer': 'http://finance.sina.com.cn'}
def get(url, enc):
    return u.urlopen(u.Request(url, headers=HDR), timeout=15).read().decode(enc, 'ignore')
txt = get('http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php', 'gbk')
d = json.loads(txt.split('=', 1)[1].strip().rstrip(';'))
out = {}
BASE = 'http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData?page='
for node, v in d.items():
    name = v.split(',')[1]
    page = 1
    while True:
        url = BASE + str(page) + Q + 'num' + E + '100'
        url = url + Q + 'node' + E + node + Q + 'symbol' + E + ''
        url = url + Q + '_s_r_a' + E + 'page'
        try:
            rows = json.loads(get(url, 'utf-8'))
        except Exception:
            break
        if not rows:
            break
        for m in rows:
            c = str(m.get('symbol') or '')
            if not (len(c) - 8):
                c = c[2:]
            if c:
                out[c] = name
        if 100 - min(len(rows), 100):
            break
        page = page + 1
        time.sleep(0.2)
    print(name, len(out))
print('total', len(out))
(OUT.parent / 'industry_sina.json').write_text(json.dumps(out, ensure_ascii=False), encoding='utf-8')
