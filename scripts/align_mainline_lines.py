# -*- coding: utf-8 -*-
"""把 mainline_map 的线名对齐到 lianban 主线矩阵实际使用的行名。

背景（2026-12-06 当时实测）：那一天矩阵是 16 行 × 10 天的网格，16 个行名那 10 天里 10/10 都出现。
而 mainline_map 的 16 条线里有 7 条在矩阵里不存在（光伏、电源、通信、端侧AI、
商业航天、文化传媒、游戏），永远查不到；同时矩阵有 4 条常热行没有映射
（华为 7/10、化工 7/10、医药 5/10、数字经济 2/10 有涨停）。

**2026-12-08：本脚本已失效，不要再跑。** 矩阵不是固定行数——行名每天按热度重排，
12-07 是 17 行，`数字经济(量子科技)` 只在 12-04 和 12-07 有数，`酿酒`／`脑机接口`／
`烟草制品` 在 map 里一次都没出现过。按「补几条固定的线」修追不上：今天补上 `酿酒`，
明天矩阵里就没它了。实测 `--dry` 一条也加不了（它要加的华为、化工、医药、数字经济
全都在 map 里），map 22 行里 13 行在矩阵中不存在，题材覆盖只有 60/759 = 7.9%。
方向见 docs/PROGRESS.md「2026-12-08 主线映射只覆盖 7.9% 的题材」。

本脚本只做增量：保留原有全部线，新增与矩阵对齐的 4 条。不删原线，因为
7 条无效线下挂的 44 个题材仍是有意义的归类，且 lianban 未来若加行能自动生效。

用法：python scripts/align_mainline_lines.py [--dry]
"""

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.path.join(ROOT, 'data', 'mainline_map.json')
POOL = os.path.join(ROOT, 'data', 'theme_pool', 'pool.json')
SNAP = os.path.join(ROOT, 'data', 'mainline_snapshot.json')

# 新线：名字与 lianban 矩阵行名一致，题材按关键词从池里选
NEW_LINES = {
    '华为': ['华为', '鸿蒙', '欧拉', '鲲鹏', '昇腾', '海思', '星闪', '问界', '智界'],
    '化工': ['化工', '化学', '氟化', '磷化', '纯碱', '氯碱', '化肥', '农药', '涤纶', '氨纶',
             '树脂', '橡胶', '涂料', '染料', '钛白粉', '聚氨酯', '有机硅', 'MDI', '煤化工'],
    '医药': ['医药', '创新药', '中药', '疫苗', 'CXO', 'CRO', '医疗器械', '生物制药', '血液制品',
             '原料药', '抗生素', '维生素', '仿制药', '化学制药', '化学制剂'],
    '数字经济': ['数据要素', '数据确权', '东数西算', '信创', '数字经济', '数字孪生', '数字人民币',
                 '数据安全', '国资云', '数据资产'],
}

# 关键词命中但语义不属于该线的，逐个排除并记原因
EXCLUDE = {
    '化工': {
        '化学制药': '医药', '化学制剂': '医药',
        '电子化学品': '芯片', '电池化学品': '无对应行',
        '油气及炼化工程': '石油，无对应行',
    },
}


def main(argv):
    dry = '--dry' in argv
    m = json.load(io.open(MAP, encoding='utf-8'))
    pool = json.load(io.open(POOL, encoding='utf-8'))
    snap = json.load(io.open(SNAP, encoding='utf-8'))
    pool_names = set(pool['themes'].keys())
    snap_lines = set(snap['lines'].keys())
    lines = m['lines']

    taken = set()
    for items in lines.values():
        taken.update(items)

    added = {}
    for line, kws in NEW_LINES.items():
        if line in lines:
            print('skip %s: already present' % line)
            continue
        excl = EXCLUDE.get(line) or {}
        picked = []
        for name in sorted(pool_names):
            if name in taken or name in excl:
                continue
            if any(k in name for k in kws):
                picked.append(name)
        lines[line] = picked
        taken.update(picked)
        added[line] = picked

    print('lines: %d -> %d' % (len(lines) - len(added), len(lines)))
    for line, picked in added.items():
        print('  + %-8s %2d  %s' % (line, len(picked), ', '.join(picked)))

    dead = sorted(set(lines) - snap_lines)
    live = sorted(set(lines) & snap_lines)
    uniq_live = set()
    for k in live:
        uniq_live.update(lines[k])
    print('')
    print('lines aligned to matrix: %d  not in matrix: %d' % (len(live), len(dead)))
    print('not in matrix:', dead)
    print('themes on aligned lines: %d / %d = %.1f%%' % (
        len(uniq_live), len(pool_names), 100.0 * len(uniq_live) / len(pool_names)))

    if dry:
        print('dry run, not written')
        return

    note = m.get('note') or ''
    add = ('2026-12-06 按 lianban 矩阵实际行名新增华为、化工、医药、数字经济 4 条线'
           '（矩阵当时是 16 行，原 16 条里光伏、电源、通信、端侧AI、商业航天、文化传媒、'
           '游戏 7 条不在矩阵中，保留但查不到状态）。')
    if '按 lianban 矩阵实际行名' not in note:
        m['note'] = (note + '；' if note else '') + add
    io.open(MAP, 'w', encoding='utf-8', newline='').write(
        json.dumps(m, ensure_ascii=False, indent=2) + '\n')
    print('written:', MAP)


if __name__ == '__main__':
    main(sys.argv[1:])
