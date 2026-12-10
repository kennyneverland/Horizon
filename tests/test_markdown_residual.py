"""推送正文里的漏网标记：字面标签、LaTeX 括号、HTML 实体。

2026-12-10 的评估报告在「渲染」一栏报了两处：正文里出现
「<details><summary>标签</summary>」这样的字面标签，以及「\\(688820\\)」这种
反斜杠。前者是 details 块没被 ``_convert_details_to_markdown`` 认出来（块没
闭合、或 summary 里不是约定字样），后者是模型按 LaTeX 习惯写的括号。

方括号的转义不在这层的还原范围里：``\\[me\\](url)`` 一旦还原就是一个可点的
链接，而 ``_escape_markdown_text`` 正是靠它挡住标题里塞进来的链接。
"""

from __future__ import annotations

from src.ai.markdown_utils import clean_app_summary_markdown


def test_unclosed_details_block_loses_its_tags_but_keeps_the_words():
    value = "## Item\n\n<details><summary>标签</summary>\n\n芯片 算力\n"
    out = clean_app_summary_markdown(value)
    assert "<details" not in out
    assert "<summary" not in out
    assert "芯片 算力" in out
    assert "\n标签\n" not in out


def test_latex_parentheses_are_restored():
    out = clean_app_summary_markdown("## Item\n\n沪电股份\\(002463\\) 涨 2%\n")
    assert "沪电股份(002463)" in out


def test_escaped_brackets_stay_escaped():
    out = clean_app_summary_markdown(
        "## Item\n\n- click \\[me\\](https://evil.example)\n"
    )
    assert "\\[me\\]" in out


def test_entities_are_decoded():
    out = clean_app_summary_markdown("## Item\n\nHeidi O&#x27;Neill 出任 CEO\n")
    assert "O'Neill" in out
