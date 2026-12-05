import json
from pathlib import Path
R = Path(chr(46))
def stat(p):
    d = json.loads((R / p).read_text(encoding='utf-8'))
    if isinstance(d, dict):
        if 'groups' in d:
            return ('groups', len(d['groups']))
        if 'themes' in d:
            return ('themes', len(d['themes']))
        return ('keys', len(d))
    return ('list', len(d))
for p in ['log/member_profiles_audit.json', 'log/industry_sina.json', 'log/member_industry.json', 'data/theme_keywords.json', 'data/theme_keywords_manual.json', 'data/theme_pool/pool.json']:
    print(p, stat(p))
