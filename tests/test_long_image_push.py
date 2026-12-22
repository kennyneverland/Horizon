"""长图推送正文的两条硬约束：页面链接在，``thumb_url`` 不在。

卡片问题不在推送侧能解——Server酱 的转发页是 React 空壳，微信抓不到 og。
能做的只有把我们的页面链接放进正文，收件人从链接进页面、转发页面才有卡片。
``thumb_url`` 不在官方参数表里，传了也不生效，所以它必须消失。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from scripts.long_image import push_image

_ENDPOINT = "https://sctapi.ftqq.com/KEY.send"
_PAGE = "https://kennyneverland.github.io/Horizon/post-market/2026-12-10.html"


class _Resp:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _capture(monkeypatch) -> list:
    sent: list = []

    def fake_urlopen(req, timeout=0):
        sent.append(req.data)
        return _Resp(b'{"code": 0, "message": "ok"}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return sent


def test_body_carries_the_page_link_and_no_thumb_url(monkeypatch) -> None:
    sent = _capture(monkeypatch)

    ok = push_image(
        _ENDPOINT,
        "Horizon 12月10日 盘后洞察晚报",
        ["https://cdn.example.com/1.png"],
        link=_PAGE,
    )

    assert ok is True
    assert len(sent) == 1
    body = urllib.parse.parse_qs(sent[0].decode())
    assert "[网页版](" in body["desp"][0]
    assert _PAGE in body["desp"][0]
    assert "thumb_url" not in body


def test_without_a_link_the_body_is_only_the_image(monkeypatch) -> None:
    sent = _capture(monkeypatch)

    ok = push_image(
        _ENDPOINT,
        "Horizon 12月10日 盘后洞察晚报",
        ["https://cdn.example.com/1.png"],
    )

    assert ok is True
    body = urllib.parse.parse_qs(sent[0].decode())
    assert "[网页版]" not in body["desp"][0]
    assert "![长图](https://cdn.example.com/1.png)" in body["desp"][0]


def test_banner_count_excludes_empty_slots(monkeypatch, tmp_path, capsys) -> None:
    _capture(monkeypatch)
    path = tmp_path / "banners.json"
    path.write_text(json.dumps({"banners": ["", "hello"]}), encoding="utf-8")

    ok = push_image(
        _ENDPOINT + "," + _ENDPOINT,
        "Horizon 12月15日 开盘新闻早报",
        ["https://cdn.example.com/1.png"],
        banners_path=str(path),
    )

    out = capsys.readouterr().out
    assert ok is True
    assert "push: 2 endpoints, 1 banners" in out
    assert "push[1/2]: banner=no" in out
    assert "push[2/2]: banner=yes" in out


def test_slices_stay_under_the_aspect_cap() -> None:
    """查看端若再次限高：传 max_aspect=0.85 时按宽高比切段仍生效（2026-12-21 方案留作兜底）。"""
    from scripts.long_image import _plan_slices

    marks = list(range(0, 10000, 40))
    slices = _plan_slices(marks, 9000, 374)

    assert sum(height for _, height in slices) == 9000
    assert all(height <= 374 for _, height in slices)
    assert len(slices) >= 24


def test_default_restores_max_pixel_height_slicing() -> None:
    """2026-12-22 Server酱 取消正文图片高度上限：默认不按宽高比切段，回到按 20000 像素高切段。"""
    from scripts.long_image import MAX_PIXEL_HEIGHT, MAX_SLICE_ASPECT, _plan_slices

    assert MAX_SLICE_ASPECT == 0
    max_css = int(MAX_PIXEL_HEIGHT / 3)
    marks = list(range(0, 16000, 400))
    slices = _plan_slices(marks, 15817, max_css)

    assert sum(height for _, height in slices) == 15817
    assert all(height <= max_css for _, height in slices)
    assert len(slices) <= 4
