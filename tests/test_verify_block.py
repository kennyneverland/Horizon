"""「昨日主线今日核验」整块已下线，不再对读者输出。

``render_verify_block`` 保留空实现，只为旧调用方不抛 AttributeError。
这个文件过去钉的是四列表格与「· —」占位，那套渲染已经不存在了；
留着旧断言只会让 CI 恒红，让人分不清哪条红是真回归。
现在只钉一件事：它不再输出任何内容。
"""

from __future__ import annotations

from src.processing import next_day


def test_block_renders_nothing():
    assert next_day.render_verify_block({"rows": [{"bucket": "主线", "theme": "x"}]}) == ""


def test_empty_rows_render_nothing():
    assert next_day.render_verify_block({"rows": []}) == ""
    assert next_day.render_verify_block({}) == ""
