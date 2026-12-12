# -*- coding: utf-8 -*-
"""在 theme_next_day.resolve_members 里补「题材名本身即成员表概念」一层。"""
import io, sys
sys.path.insert(0, ".")

P = "src/processing/theme_next_day.py"
src = io.open(P, encoding="utf-8", newline="").read()

OLD = '''        out["note"] = f"概念「{concept}」在成员表里但没有代码"

    if key in ptable:
'''

NEW = '''        out["note"] = f"概念「{concept}」在成员表里但没有代码"

    # 题材名本身就是成员表里的概念（人形机器人、DeepSeek应用、华为昇腾）：
    # 回验的题材名可能直接来自新闻侧或成员表，不经过 map。缺这一层会取空，
    # 表现就是「题材明明在动，次日回验却取不到成员」。
    # 放在 map 之后：已有映射的名字仍以映射为准，不改变既有结果。
    if name != concept and name in members:
        codes = _codes(members.get(name))
        if codes:
            out.update(source=SOURCE_THS, concept=name, codes=codes,
                       board_members=len(codes))
            if key in ptable:
                lb = len(_codes(ptable.get(key)))
                out["pool_key"] = key
                out["lianban_members"] = lb
                if lb:
                    out["ratio"] = round(len(codes) / lb, 2)
            out["note"] = f"题材名即成员表概念「{name}」，未经过映射"
            return out

    if key in ptable:
'''

if NEW in src:
    print("已存在，跳过")
elif OLD not in src:
    print("锚点未命中，未修改")
    raise SystemExit(1)
else:
    src = src.replace(OLD, NEW, 1)
    io.open(P, "w", encoding="utf-8", newline="").write(src)
    print("已写入 %s" % P)

b = io.open(P, "rb").read()
print("行尾 CRLF=%d 纯LF=%d" % (b.count(b"\r\n"), b.count(b"\n") - b.count(b"\r\n")))
