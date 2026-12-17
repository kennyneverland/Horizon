"""2026-12-17 手动重跑早报时可选跳过微信推送。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manual_dispatch_has_skip_push_switch():
    text = (ROOT / ".github/workflows/daily-summary.yml").read_text(encoding="utf-8")
    assert "skip_push:" in text
    assert "Disable WeChat push for manual run" in text
    assert "d.setdefault('webhook', {})['enabled'] = False" in text
    assert "inputs.skip_push != true" in text
