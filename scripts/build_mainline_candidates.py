# -*- coding: utf-8 -*-
"""用东财行业共现反推「题材 → 主线」候选，不直接改正式表。

输入：data/industry_theme_map.json（行业↔题材共现，含 hit/share/rev_share）
      data/theme_pool/pool.json（759 个题材，分母）
      data/mainline_map.json（现有 111 个，已在表里的不再出候选）
输出：log/mainline_map_candidates.json

逻辑：每条主线定义一组「代表行业」（东财三级全名子串）；题材的某行业
共现 share 达阈值且 hit 达阈值，就算该线一票，按 share 累加得分，取前 2 条。

为什么不用一级/二级行业：像「制造业」覆盖 12156 只股，几乎每个题材 share≈1.0，
会把所有题材吸进去。只认三级（名字含两个 -）或明确列出的专名。

阈值 0.10/0.15 的依据（2026-12-06 扫参）：0.20/0.30 只出 65 个，0.10/0.15 出 129 个，
0.05/0.10 出 156 个。全池只有 240 个题材能挂上任何一条线的三级行业，519 个没有，
所以再放宽也只能到 267/759；放宽到二级行业只多 6 个题材，不是层级问题。
"""

import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IND = os.path.join(ROOT, 'data', 'industry_theme_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
OUT = os.path.join(ROOT, 'log', 'mainline_map_candidates.json')

# 每条线的代表行业关键词，按子串匹配东财三级全名；长词优先
LINES = {
    '算力': ['云服务(含IDC', '专用计算机设备', '计算机硬件'],
    '家电': ['家电-'],
    '芯片': ['半导体-集成电路', '半导体-半导体分立器件', '半导体-半导体材料'],
    'PCB': ['电子元件-电子元件', '电子器件-其他电子器件'],
    '电源': ['电源设备-'],
    '通信': ['通信设备-'],
    '机器人': ['机器人'],
    '光伏': ['电源设备-太阳能'],
    'AI应用': ['计算机软件-'],
    '端侧AI': ['消费电子设备'],
    '商业航天': ['航空航天装备-航天装备'],
    '文化传媒': ['文化传媒-'],
    '光通信': ['光电子器件-', '通信传输设备'],
    '零售': ['商贸零售-零售', '商业物业经营'],
    '游戏': ['游戏娱乐'],
    '农业': ['农林牧渔-', '农、林、牧、渔业-'],
}

MIN_SHARE = 0.10
MIN_HIT = 3
MAX_LINES = 2
MIN_SCORE = 0.15


def line_of(concept):
    """返回 (line, kw_len)；长词优先，避免「电源」抢走「电源设备-太阳能」。"""
    best = None
    for line, kws in LINES.items():
        for kw in kws:
            if kw in concept:
                if best is None or len(kw) > best[1]:
                    best = (line, len(kw))
    return best


def main():
    ind = json.load(io.open(IND, encoding='utf-8'))
    pool = json.load(io.open(POOL, encoding='utf-8'))
    cur = json.load(io.open(MAP, encoding='utf-8'))
    themes = pool['themes']

    existing = set()
    for items in (cur.get('lines') or {}).values():
        existing.update(items)

    # theme -> {line: score}
    score = {}
    evidence = {}
    for p in ind.get('pairs') or []:
        theme = p.get('theme')
        concept = p.get('concept') or ''
        hit = p.get('hit') or 0
        share = p.get('share') or 0.0
        if theme not in themes:
            continue
        if concept.count('-') < 2:
            continue
        if hit < MIN_HIT or share < MIN_SHARE:
            continue
        got = line_of(concept)
        if not got:
            continue
        line = got[0]
        score.setdefault(theme, {})
        score[theme][line] = score[theme].get(line, 0.0) + share
        evidence.setdefault(theme, []).append({
            'line': line, 'industry': concept, 'hit': hit,
            'share': round(share, 3), 'rev_share': round(p.get('rev_share') or 0.0, 3),
        })

    cands = []
    for theme, sc in score.items():
        if theme in existing:
            continue
        ranked = sorted(sc.items(), key=lambda x: -x[1])[:MAX_LINES]
        ranked = [(l, s) for l, s in ranked if s >= MIN_SCORE]
        if not ranked:
            continue
        cands.append({
            'theme': theme,
            'lines': [l for l, _s in ranked],
            'scores': {l: round(s, 3) for l, s in ranked},
            'members': (themes.get(theme) or {}).get('total'),
            'evidence': sorted(
                [e for e in evidence[theme] if e['line'] in dict(ranked)],
                key=lambda e: -e['share'])[:4],
        })

    cands.sort(key=lambda c: -sum(c['scores'].values()))
    per_line = {}
    for c in cands:
        for l in c['lines']:
            per_line[l] = per_line.get(l, 0) + 1

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    payload = {
        'built_at': __import__('datetime').datetime.now().isoformat(timespec='seconds'),
        'params': {'min_share': MIN_SHARE, 'min_hit': MIN_HIT,
                   'max_lines': MAX_LINES, 'min_score': MIN_SCORE},
        'existing': len(existing),
        'pool_themes': len(themes),
        'candidates': len(cands),
        'projected_covered': len(existing) + len(cands),
        'projected_rate': round((len(existing) + len(cands)) / float(len(themes)), 4),
        'per_line': dict(sorted(per_line.items(), key=lambda x: -x[1])),
        'rows': cands,
    }
    io.open(OUT, 'w', encoding='utf-8', newline='').write(
        json.dumps(payload, ensure_ascii=False, indent=1) + '\n')

    print('existing: %d   candidates: %d   projected: %d/%d = %.1f%%' % (
        len(existing), len(cands), payload['projected_covered'],
        len(themes), payload['projected_rate'] * 100))
    print('per line:', payload['per_line'])
    print('written:', OUT)


if __name__ == '__main__':
    main()
