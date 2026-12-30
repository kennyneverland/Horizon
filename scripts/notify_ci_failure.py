# -*- coding: utf-8 -*-
"""CI 失败通知：把 workflow 失败 POST 到已有 HORIZON_WEBHOOK_URL（Server酱）。

2026-12-30 真实触发（run 52751965454）暴露两处与主推送链路不一致：
1. HORIZON_WEBHOOK_URL 是逗号/换行分隔的多收件人列表，直接当单个 URL POST 会拼出坏地址（HTTP 404）；
2. Server酱 按表单解析 body，JSON 会导致 title 缺失。
改为与 scripts/post_market.py::push_webhook 同一口径：拆分端点、逐条表单 POST、按 JSON code 判成败。
2026-12-30 用户要求：通知里加详细失败问题说明与解决手段；有 GITHUB_TOKEN 时拉本次 run 的
失败 job/步骤做针对性诊断，拿不到时按 needs 结果给通用诊断。只发第 1 个端点（用户本人，
Server酱会员可多条）；另两位读者每天 5 条额度留给早晚报。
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


def _fetch_failed_steps(repo: str, run_id: str, token: str, timeout: float = 10.0):
    """拉本次 run 的 jobs，返回 [{job, steps:[失败步骤名]}]；失败返回 []（不阻断通知）。"""
    if not (repo and run_id and token):
        return []
    api = (os.getenv("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    url = f"{api}/repos/{repo}/actions/runs/{run_id}/jobs"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "Horizon/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 - 拿不到就退回按 needs 结果诊断
        return []
    out = []
    for job in doc.get("jobs") or []:
        if job.get("conclusion") != "failure":
            continue
        steps = [
            str(s.get("name") or "")
            for s in job.get("steps") or []
            if s.get("conclusion") == "failure" and s.get("name")
        ]
        out.append({"job": str(job.get("name") or ""), "steps": steps})
    return out


def _diagnose(failed_jobs, contract_result: str = "", localized_result: str = ""):
    """把失败 job/步骤翻译成问题说明与解决手段，返回 (problems, fixes, failed_desc)。"""
    problems, fixes, desc = [], [], []
    steps_all = []
    for item in failed_jobs or []:
        job = item.get("job") or ""
        steps = item.get("steps") or []
        steps_all.extend(steps)
        label = f"{job} → {'、'.join(steps)}" if steps else job
        if job:
            desc.append(label)
    for step in steps_all:
        low = step.lower()
        if "version table" in low:
            problems.append("版本表与仓库实际文件不一致：受锁文件被改过但 docs/version-table.md 未同步重生成。")
            fixes.append("本地运行 `python scripts/version_table.py --write` 重生成版本表并提交 docs/version-table.md（不要手改表格）。")
            fixes.append("若本次改动本就涉及受锁文件属预期；未改受锁文件仍报错时，先看 Actions 日志点名的是哪几行。")
        elif "workflow contract" in low:
            problems.append("workflow 结构契约不一致：job 清单、关键步骤或 cron 被改动。")
            fixes.append("本地运行 `python scripts/workflow_contract.py --check` 看具体不符项，恢复被改动的 job/步骤或同步更新契约与测试后再提交。")
        elif "localized guards" in low:
            problems.append("12 个本地化守卫测试有失败（不碰网络、不调真实模型，红了即代码或断言真坏了）。")
            fixes.append("打开运行记录看 pytest 报错用例与断言行，本地运行同一组 12 个测试文件复现并修复。")
            fixes.append("不要删测试或缩短 required 数组来变绿；确属口径变更时改测试并写明理由。")
        elif "install" in low:
            problems.append("依赖安装失败（pip 报错，多为依赖版本或网络问题）。")
            fixes.append("看日志中 pip 报错行，确认 pyproject 依赖可解析后重跑。")
        else:
            problems.append(f"步骤「{step}」失败。")
            fixes.append("打开运行记录查看该步骤的 Actions 日志定位失败行。")
    if not problems:
        if contract_result == "failure":
            problems.append("contract job 失败（版本表或 workflow 契约检查未通过；未能拉到具体步骤）。")
            fixes.append("本地运行 `python scripts/version_table.py --check` 与 `python scripts/workflow_contract.py --check`，按报错项修复后提交。")
            desc.append("contract")
        if localized_result == "failure":
            problems.append("localized job 失败（12 个本地化守卫测试有失败；未能拉到具体步骤）。")
            fixes.append("打开运行记录看 pytest 报错用例，本地运行同一组 12 个测试文件复现并修复。")
            desc.append("localized")
    if not problems:
        problems.append("CI 检查未通过（未取到具体失败步骤，请查看运行记录日志）。")
        fixes.append("打开运行记录查看失败 job 的日志定位并修复。")
    return problems, fixes, desc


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
    contract_result = (os.getenv("CONTRACT_RESULT") or "").strip().lower()
    localized_result = (os.getenv("LOCALIZED_RESULT") or "").strip().lower()
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    run_url = f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else ""
    failed_jobs = _fetch_failed_steps(repo, run_id, token)
    problems, fixes, failed_desc = _diagnose(failed_jobs, contract_result, localized_result)
    title = f"Horizon CI 失败：{workflow}"[:32]
    lines = [
        f"workflow：{workflow}",
        f"分支：{ref}　提交：{sha}",
        f"失败环节：{'；'.join(failed_desc)}" if failed_desc else "",
        f"运行记录：{run_url}" if run_url else "",
        "",
        "【问题说明】",
        *[f"- {p}" for p in problems],
        "",
        "【解决手段】",
        *[f"{i}. {f}" for i, f in enumerate(fixes, 1)],
    ]
    desp = "\n".join(line for line in lines if line is not None)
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
