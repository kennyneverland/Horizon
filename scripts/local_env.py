# -*- coding: utf-8 -*-
"""本机环境包装与探针（2026-12-31，防「本机无 key」误判复发）。

背景：本机用户级环境变量已配置 HITHINK_FINANCE_API_KEY（41 位）与 thsdk 凭证，
但每次本地 cmd 进程不继承用户级变量，os.environ 为空曾被三次误判为「本机无 key」。
本脚本做两件事：
  1) 注入：从 Windows 用户级环境变量（HKCU\\Environment）读出缺失的变量注入当前进程，
     再执行仓库 python 命令（默认 cwd=仓库根、PYTHONPATH 含 .venv site-packages）；
  2) 探针：`--probe` 打印 key 是否存在与长度（绝不打印值）、交易日窗口、thsdk 认证结果，
     凡涉及本机 key/凭证/接口可用性的结论，以本探针输出为准。

用法（在仓库根执行）：
    .venv\\Scripts\\python.exe -X utf8 scripts\\local_env.py --probe [--date YYYY-MM-DD]
    .venv\\Scripts\\python.exe -X utf8 scripts\\local_env.py -- -m pytest tests -q
    .venv\\Scripts\\python.exe -X utf8 scripts\\local_env.py -- scripts\\some_script.py [args]
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY_NAME = "HITHINK_FINANCE_API_KEY"
WATCH_NAMES = (KEY_NAME, "THS_USERNAME", "THS_PASSWORD", "DASHSCOPE_API_KEY")


def _query_user_env_windows(name: str):
    """读 Windows 用户级环境变量（HKCU\\Environment）；非 Windows 或缺失返回 None。"""
    try:
        import winreg  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            val, _ = winreg.QueryValueEx(k, name)
            return val
    except Exception:  # noqa: BLE001
        return None


def _iter_user_env_windows():
    try:
        import winreg  # type: ignore
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            i = 0
            while True:
                try:
                    n, v, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                i += 1
                if isinstance(n, str) and isinstance(v, str):
                    out[n] = v
    except Exception:  # noqa: BLE001
        return {}
    return out


def inject_user_env(environ=None, query=None) -> dict:
    """把用户级环境变量里缺失的项注入 environ；返回实际注入的 {名称: 长度}（不含值）。"""
    env = os.environ if environ is None else environ
    injected = {}
    if query is not None:
        for name in WATCH_NAMES:
            v = query(name)
            if isinstance(v, str) and v and not env.get(name):
                env[name] = v
                injected[name] = len(v)
        return injected
    for name, v in _iter_user_env_windows().items():
        if isinstance(v, str) and v and not env.get(name):
            env[name] = v
            injected[name] = len(v)
    return injected


def _repo_python() -> str:
    cand = ROOT / ".venv" / "Scripts" / "python.exe"
    if cand.is_file():
        return str(cand)
    return sys.executable


def _child_env() -> dict:
    env = dict(os.environ)
    site = ROOT / ".venv" / "Lib" / "site-packages"
    parts = [str(site), str(ROOT)]
    old = env.get("PYTHONPATH") or ""
    if old:
        parts.append(old)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def probe(date: str = "") -> int:
    injected = inject_user_env()
    print(f"injected: {sorted(injected)}")
    key = os.environ.get(KEY_NAME) or ""
    print(f"{KEY_NAME}: {'present' if key else 'MISSING'} len={len(key)}")
    for n in WATCH_NAMES[1:]:
        v = os.environ.get(n) or ""
        print(f"{n}: {'present' if v else 'absent'} len={len(v)}")
    sys.path.insert(0, str(ROOT))
    site = ROOT / ".venv" / "Lib" / "site-packages"
    if site.is_dir():
        sys.path.insert(0, str(site))
    ok = bool(key)
    try:
        from src.processing import ths_stock_metrics as sm
        win = sm._flow_trading_window(date or time.strftime("%Y-%m-%d"), "data")
        print("d5_window:", win)
        if not win:
            ok = False
    except Exception as exc:  # noqa: BLE001
        print("d5_window_error:", f"{type(exc).__name__}: {exc}")
        ok = False
    try:
        import thsdk
        t0 = time.time()
        r = thsdk.auth()
        print("thsdk_auth:", bool(r), f"{round(time.time() - t0, 2)}s")
        if not r:
            ok = False
    except Exception as exc:  # noqa: BLE001
        print("thsdk_auth_error:", f"{type(exc).__name__}: {exc}")
        ok = False
    print("PROBE_OK" if ok else "PROBE_FAIL")
    return 0 if ok else 1


def run(argv) -> int:
    inject_user_env()
    cmd = [_repo_python(), "-X", "utf8"] + list(argv)
    proc = subprocess.run(cmd, cwd=str(ROOT), env=_child_env())
    return proc.returncode


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or "--probe" in args:
        date = ""
        if "--date" in args:
            i = args.index("--date")
            if i + 1 < len(args):
                date = args[i + 1]
        return probe(date)
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        return probe("")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
