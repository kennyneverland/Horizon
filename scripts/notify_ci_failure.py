# -*- coding: utf-8 -*-
"""CI 失败通知：把 workflow 失败 POST 到已有 HORIZON_WEBHOOK_URL（Server酱）。

2026-12-30 真实触发（run 52751965454）暴露两处与主推送链路不一致：
1. HORIZON_WEBHOOK_URL 是逗号/换行分隔的多收件人列表，直接当单个 URL POST 会拼出坏地址（HTTP 404）；
2. Server酱 按表单解析 body，JSON 会导致 title 缺失。
改为与 scripts/post_market.py::push_webhook 同一口径：拆分端点、逐条表单 POST、按 JSON code 判成败；
只做通知，失败也不让流程更坏：未配置 URL 或推送异常均打印告警并退出 0。
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request


def _endpoints(raw: str):
    return [u.strip() for u in re.split(r"[,\n]+", raw or "") if u.strip()]


def _post(url: str, title: str, desp: str, timeout: float = 15.0):
    body = urllib.parse.urlencode({"title": title, "desp": desp}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Horizon/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001 - 响应体只是补充信息
            pass
        return False, f"HTTP {exc.code} {detail}".strip()
    except (urllib.error.URLError, OSError) as exc:
        return False, str(exc)
    try:
        doc = json.loads(raw)
    except ValueError:
        return False, f"non-JSON response: {raw[:120]}"
    code = doc.get("code", doc.get("errno", 0))
    if code in (0, "0", None):
        return True, f"HTTP {status}"
    return False, f"code={code} {raw[:200]}"


def main() -> int:
    raw = (os.getenv("HORIZON_WEBHOOK_URL") or "").strip()
    all_targets = _endpoints(raw)
    if not all_targets:
        print("HORIZON_WEBHOOK_URL 未配置，跳过 CI 失败通知")
        return 0
    # 2026-12-30 用户说明：第 1 个端点是本人（Server酱会员，可多条）；另两位读者
    # 每天只有 5 条额度，早报+晚报文字/卡片+长图已占 4 条，CI 失败通知只发第 1 个端点。
    targets = all_targets[:1]
    if len(all_targets) > 1:
        print(f"CI 失败通知只发第 1 个端点（共 {len(all_targets)} 个收件人，其余留给早晚报额度）")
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
    ok_count = 0
    for i, url in enumerate(targets, 1):
        ok, detail = _post(url, title, desp)
        print(f"CI 失败通知[{i}/{len(targets)}]: {'ok ' + detail if ok else 'failed: ' + detail}")
        if ok:
            ok_count += 1
    if ok_count == len(targets):
        print(f"CI 失败通知已发送：{ok_count}/{len(targets)}")
    else:
        print(f"::warning::CI 失败通知发送失败：{ok_count}/{len(targets)} 条送达")
    return 0


if __name__ == "__main__":
    sys.exit(main())
