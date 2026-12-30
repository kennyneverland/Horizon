from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import backfill as bf  # noqa: E402
import notify_ci_failure as ncf  # noqa: E402
import three_state_lines as tsl  # noqa: E402
import verify_watchlist as vw  # noqa: E402


def test_notify_ci_failure_posts_form_to_all_endpoints(monkeypatch):
    import urllib.parse

    received = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(size).decode("utf-8")
            received.append((self.path, urllib.parse.parse_qs(raw)))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"code":0}')

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        monkeypatch.setenv("HORIZON_WEBHOOK_URL", f"{base}/send?a=1,{base}/send?a=2")
        monkeypatch.setenv("GITHUB_WORKFLOW", "CI")
        monkeypatch.setenv("GITHUB_RUN_ID", "12345")
        monkeypatch.setenv("GITHUB_REPOSITORY", "kennyneverland/Horizon")
        monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
        monkeypatch.setenv("GITHUB_REF_NAME", "main")
        monkeypatch.setenv("GITHUB_SHA", "abcdef123456")
        monkeypatch.setenv("CONTRACT_RESULT", "failure")
        monkeypatch.setenv("LOCALIZED_RESULT", "success")
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        assert ncf.main() == 0
    finally:
        server.shutdown()
        server.server_close()
    assert len(received) == 1, "只应发第 1 个端点，其余收件人额度留给早晚报"
    assert received[0][0] == "/send?a=1"
    form = received[0][1]
    assert "Horizon CI 失败" in form["title"][0]
    desp = form["desp"][0]
    assert "main" in desp
    assert "actions/runs/12345" in desp
    assert "【问题说明】" in desp and "【解决手段】" in desp
    assert "contract" in desp and "version_table.py" in desp


def test_notify_ci_failure_diagnoses_version_table_step(monkeypatch):
    import urllib.parse

    received = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(size).decode("utf-8")
            received.append(urllib.parse.parse_qs(raw))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"code":0}')

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("HORIZON_WEBHOOK_URL", f"http://127.0.0.1:{server.server_port}/send")
        monkeypatch.setenv("GITHUB_WORKFLOW", "localized-tests")
        monkeypatch.setenv("GITHUB_RUN_ID", "52751965454")
        monkeypatch.setenv("GITHUB_REPOSITORY", "kennyneverland/Horizon")
        monkeypatch.setenv("GITHUB_REF_NAME", "main")
        monkeypatch.setenv("GITHUB_SHA", "9ea2a723ffffff")
        monkeypatch.setattr(
            ncf,
            "_fetch_failed_steps",
            lambda repo, run_id, token: [{"job": "contract", "steps": ["Version table (blocking)"]}],
        )
        assert ncf.main() == 0
    finally:
        server.shutdown()
        server.server_close()
    desp = received[0]["desp"][0]
    assert "contract → Version table (blocking)" in desp
    assert "版本表与仓库实际文件不一致" in desp
    assert "python scripts/version_table.py --write" in desp


def test_notify_ci_failure_warns_but_exits_zero_on_http_error(monkeypatch, capsys):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("HORIZON_WEBHOOK_URL", f"http://127.0.0.1:{server.server_port}/send")
        assert ncf.main() == 0
    finally:
        server.shutdown()
        server.server_close()
    assert "::warning::CI 失败通知发送失败" in capsys.readouterr().out


def test_notify_ci_failure_skips_without_webhook(monkeypatch, capsys):
    monkeypatch.delenv("HORIZON_WEBHOOK_URL", raising=False)
    assert ncf.main() == 0
    assert "未配置" in capsys.readouterr().out


def test_backfill_trading_days_skip_weekend():
    assert bf._trading_days("2026-12-25", "2026-12-28") == ["2026-12-25", "2026-12-28"]


def test_backfill_collect_dedupes_sources(tmp_path, monkeypatch):
    (tmp_path / "data" / "verify").mkdir(parents=True)
    (tmp_path / "data" / "morning_history").mkdir(parents=True)
    (tmp_path / "log").mkdir(parents=True)
    (tmp_path / "data" / "verify" / "2026-12-24.json").write_text(
        json.dumps({"rows": [{"code": "000001", "name": "甲", "bucket": "主线"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "data" / "morning_history" / "2026-12-24.json").write_text(
        json.dumps({"items": [{"themes": [{"name": "贸易", "members": ["甲(000001)"]}]}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "log" / "gate_shadow.jsonl").write_text(
        json.dumps({"date": "2026-12-24", "code": "000001", "theme": "贸易", "tier": "carrier"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(bf, "ROOT", tmp_path)
    rows = bf._collect("2026-12-24", "2026-12-24")
    assert len(rows) == 3
    assert {r["source"] for r in rows} == {"晚报明日关注", "早报", "影子记录"}
    assert len({(r["date"], r["code"], r["source"], r["theme"]) for r in rows}) == 3


def test_backfill_main_writes_d1(tmp_path, monkeypatch):
    (tmp_path / "data" / "verify").mkdir(parents=True)
    (tmp_path / "data" / "verify" / "2026-12-24.json").write_text(
        json.dumps({"rows": [{"code": "000001", "name": "甲", "bucket": "主线"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(bf, "ROOT", tmp_path)
    monkeypatch.setattr(
        bf,
        "_kline",
        lambda code: [("2026-12-24", 10.0), ("2026-12-25", 11.0), ("2026-12-28", 12.0)],
    )
    out_dir = tmp_path / "out"
    monkeypatch.setattr(
        sys,
        "argv",
        ["backfill.py", "--start", "2026-12-24", "--end", "2026-12-24", "--out-dir", str(out_dir)],
    )
    assert bf.main() == 0
    doc = json.loads((out_dir / "2026-12-24.json").read_text(encoding="utf-8"))
    assert doc["rows"][0]["d1"] == 10.0
    assert doc["rows"][0]["d3"] is None


def test_verify_watchlist_bucket_and_evaluate(tmp_path, monkeypatch, capsys):
    assert vw.bucket({"net": "-100"}) == "net_sell"
    assert vw.bucket({"vol_ratio": 2.0}) == "vol2x"
    assert vw.bucket({"net_pct_fmcap": "2.5%"}) == "net_pct2"
    assert vw.bucket({}) == "other"

    path = tmp_path / "2026-12-24.json"
    path.write_text(
        json.dumps(
            {
                "rows": [
                    {"code": "000001", "name": "甲", "net": "-1"},
                    {"code": "000002", "name": "乙", "vol_ratio": 3},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(vw, "quote", lambda code: {"price": 10.0, "chg": 1.23 if code == "000001" else -0.5})
    assert vw.evaluate(str(path)) == 0
    out = capsys.readouterr().out
    assert "net_sell: n=1" in out
    assert "vol2x: n=1" in out


def test_three_state_lines_last_5d_is_latest_rolling(tmp_path, monkeypatch):
    tv = tmp_path / "data" / "theme_verify"
    tv.mkdir(parents=True)
    (tv / "2026-12-24.json").write_text(
        json.dumps({"distribution": {"new": 1, "none": 1, "adverse": 1}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (tv / "2026-12-25.json").write_text(
        json.dumps({"distribution": {"new": 2, "none": 1, "adverse": 0}}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(tsl, "ROOT", tmp_path)
    assert tsl.main() == 0
    doc = json.loads((tmp_path / "data" / "gate_metrics" / "three_state_lines.json").read_text(encoding="utf-8"))
    last = doc["rolling"][-1]
    assert doc["last_5d_mean_pct"] == {
        "new": last["new_mean_pct"],
        "none": last["none_mean_pct"],
        "adverse": last["adverse_mean_pct"],
    }
    assert doc["enabled"] is False
