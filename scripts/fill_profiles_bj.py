import json, urllib.request as u
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / 'data/theme_pool/pool.json'
PROF = ROOT / 'log/member_profiles_audit.json'
HDR = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://emweb.securities.eastmoney.com/'}

def pref(c):
    return 'BJ' if c.startswith('9') else ('SH' if c.startswith('6') else 'SZ')

def one(c):
    url = 'https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax?code=' + pref(c) + c
    try:
        d = json.loads(u.urlopen(u.Request(url, headers=HDR), timeout=15).read().decode('utf-8', 'ignore'))
        rows = d.get('zygcfx') or []
        rows = [r for r in rows if str(r.get('MAINOP_TYPE')) == '2']
        if not rows:
            return ''
        latest = max(str(r.get('REPORT_DATE')) for r in rows)
        rows = [r for r in rows if str(r.get('REPORT_DATE')) == latest]
        parts = []
        for r in rows[:6]:
            name = (r.get('ITEM_NAME') or '').strip()
            ratio = r.get('MBI_RATIO') or 0
            if name:
                parts.append(name + str(round(ratio * 100, 1)) + chr(37))
        return chr(12289).join(parts)
    except Exception:
        return ''

def main():
    pool = json.loads(POOL.read_text(encoding='utf-8'))['themes']
    codes = set()
    for t in pool.values():
        for m in t.get('members') or []:
            codes.add(str(m.get('code')))
    prof = json.loads(PROF.read_text(encoding='utf-8'))
    todo = [c for c in codes if not prof.get(c)]
    print('todo', len(todo))
    got = {}
    with ThreadPoolExecutor(max_workers=5) as ex:
        for c, v in zip(todo, ex.map(one, todo)):
            if v:
                got[c] = v
    if got:
        prof.update(got)
        PROF.write_text(json.dumps(prof, ensure_ascii=False), encoding='utf-8')
        print('ok', len(got), len(prof))
    else:
        print('FAIL none, file untouched')

main()
