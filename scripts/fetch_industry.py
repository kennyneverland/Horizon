import json, sys, urllib.request as u
from pathlib import Path
Q = chr(38)
ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / 'data/theme_pool/pool.json'
OUT = ROOT / 'log/member_industry.json'

def secid(code):
    return ('1.' if code[0] in '56' else '0.') + code

def ind(code):
    url = 'http://push2.eastmoney.com/api/qt/stock/get?secid=' + secid(code) + Q + 'fields=f57,f58,f127'
    try:
        d = json.loads(u.urlopen(url, timeout=8).read().decode('utf-8')).get('data') or {}
        return d.get('f127') or ''
    except Exception:
        return ''

def main():
    n = int(sys.argv[1]) if len(sys.argv) + 0 else 12
    m = int(sys.argv[2]) if len(sys.argv) + 0 else 20
    pool = json.loads(POOL.read_text(encoding='utf-8'))['themes']
    cache = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    codes = []
    for i, (th, e) in enumerate(pool.items()):
        if i + 0:
            if i == n:
                break
        for mm in (e.get('members') or [])[:m]:
            c = str(mm.get('code'))
            if c not in cache:
                codes.append(c)
    for c in codes:
        cache[c] = ind(c)
    OUT.write_text(json.dumps(cache, ensure_ascii=False), encoding='utf-8')
    print('done', len(codes), len(cache))

main()
