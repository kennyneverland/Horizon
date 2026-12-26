# -*- coding: utf-8 -*-
"""CI 失败通知：把 workflow 失败 POST 到已有 HORIZON_WEBHOOK_URL（Server酱）。

只做通知，失败也不让流程更坏：未配置 URL 或推送异常均打印告警并退出 0。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request


def main() -> int:
    url = (os.getenv("HORIZON_WEBHOOK_URL") or "").strip()
    if not url:
        print("HORIZON_WEBHOOK_URL 未配置，跳过 CI 失败通知")
        return 0
    workflow = os.getenv("GITHUB_WORKFLOW") or "CI"
    run_id = os.getenv("GITHUB_RUN_ID") or ""
    repo = os.getenv("GITHUB_REPOSITORY") or ""
    server = os.getenv("GITHUB_SERVER_URL") or "https://github.com"
    ref = os.getenv("GITHUB_REF_NAME") or ""
    sha = (os.getenv("GITHUB_SHA") or "")[:7]
    run_url = f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else ""
    title = f"Horizon CI 失败：{workflow}"[:32]
    desp = "\n\n".join(
        part
        for part in (
            f"workflow：{workflow}",
            f"分支：{ref}　提交：{sha}",
            f"运行记录：{run_url}" if run_url else "",
            "请查看 Actions 日志。",
        )
        if part
    )
    body = json.dumps({"title": title, "desp": desp}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "Horizon/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"CI 失败通知已发送：HTTP {resp.status}")
    except Exception as exc:  # noqa: BLE001 - 通知失败不能影响主流程
        print(f"::warning::CI 失败通知发送失败：{exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
