# -*- coding: utf-8 -*-
"""\u624b\u5de5\u8865\u7801\u8868\u3002

\u9898\u6750\u9875\u5b8c\u6574\u540d\u5355\u91cc\u6709\u540d\u5b57\u3001\u6ca1 /gu/ \u94fe\u63a5\uff0c\u6c60\u5b50\u5176\u4ed6\u9898\u6750\u4e5f\u6ca1\u6536\u5f55\u8fc7\u7684\u6210\u5458\uff0c\u53ea\u80fd\u4eba\u5de5\u6838\u7801\u3002
\u8865\u7801\u8868\u5fc5\u987b\u5728\u91cd\u5efa\u540e\u4ecd\u7136\u751f\u6548\uff0c\u5426\u5219\u4e0b\u4e00\u8f6e --incomplete \u4f1a\u628a\u5b83\u53c8\u4e22\u4e00\u6b21\u3002
"""
from pathlib import Path

from scripts.build_theme_pool import code_index, load_code_supplement


def test_reads_name_code_pairs(tmp_path: Path):
    f = tmp_path / "s.tsv"
    f.write_text("name\tcode\n\u5317\u4eac\u94f6\u884c\t601169\n", encoding="utf-8")
    assert load_code_supplement(f) == {"\u5317\u4eac\u94f6\u884c": "601169"}


# \u7f3a\u5931\u8865\u7801\u8868\u4e0d\u80fd\u8ba9\u6293\u53d6\u6574\u8f6e\u6302\u6389


def test_missing_file_is_empty(tmp_path: Path):
    assert load_code_supplement(tmp_path / "none.tsv") == {}


# \u8865\u7801\u8868\u4f18\u5148\u4e8e\u6c60\u5b50\u91cc\u7684\u65e7\u5f55


def test_supplement_wins_over_pool(tmp_path: Path):
    f = tmp_path / "s.tsv"
    f.write_text("name\tcode\n\u5317\u4eac\u94f6\u884c\t601169\n", encoding="utf-8")
    themes = {"\u67d0\u9898\u6750": {"members": [{"name": "\u5317\u4eac\u94f6\u884c", "code": "000000"}]}}
    import scripts.build_theme_pool as btp

    old = btp.CODE_SUPPLEMENT
    btp.CODE_SUPPLEMENT = f
    try:
        assert code_index(themes)["\u5317\u4eac\u94f6\u884c"] == "601169"
    finally:
        btp.CODE_SUPPLEMENT = old
