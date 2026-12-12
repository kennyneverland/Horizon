# -*- coding: utf-8 -*-
"""给 test_theme_next_day 补两条用例：题材名即概念、map 仍优先。"""
import io, sys
sys.path.insert(0, ".")

P = "tests/test_theme_next_day.py"
src = io.open(P, encoding="utf-8", newline="").read()

OLD = '''    def test_no_substring_matching(self):'''

NEW = '''    def test_theme_name_is_concept_itself(self):
        # 题材名直接就是成员表里的概念（人形机器人、DeepSeek应用、华为昇腾）：
        # 不经过 map 也要能取到成员，否则「题材在动、回验取空」。
        r = tnd.resolve_members("量子科技", **_resolved())
        assert r["source"] == "ths"
        assert r["concept"] == "量子科技"
        assert r["board_members"] == 4
        assert "题材名即成员表概念" in r["note"]

    def test_map_wins_over_self_name(self):
        # 名字本身在成员表，但 map 把它指向另一个概念时，仍以 map 为准
        concepts = {
            "甲概念": _members(["600100"]),
            "乙概念": _members(["600200", "600201"]),
        }
        r = tnd.resolve_members(
            "甲概念",
            concepts=concepts,
            theme_map={"甲概念": "乙概念"},
            alias={},
            pool={},
        )
        assert r["source"] == "ths"
        assert r["concept"] == "乙概念"
        assert r["board_members"] == 2

    def test_no_substring_matching(self):'''

if NEW in src:
    print("已存在，跳过")
elif OLD not in src:
    print("锚点未命中")
    raise SystemExit(1)
else:
    src = src.replace(OLD, NEW, 1)
    io.open(P, "w", encoding="utf-8", newline="").write(src)
    print("已写入 %s" % P)

b = io.open(P, "rb").read()
print("行尾 CRLF=%d 纯LF=%d" % (b.count(b"\r\n"), b.count(b"\n") - b.count(b"\r\n")))
