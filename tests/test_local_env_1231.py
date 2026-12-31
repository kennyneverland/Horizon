# -*- coding: utf-8 -*-
"""2026-12-31：本机环境包装与探针（防「本机无 key」误判复发）。"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("local_env_mod", ROOT / "scripts" / "local_env.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_inject_user_env_sets_missing_keeps_existing():
    mod = _load()
    vals = {
        "HITHINK_FINANCE_API_KEY": "x" * 41,
        "THS_USERNAME": "user123",
        "THS_PASSWORD": "",
        "DASHSCOPE_API_KEY": "sk-abc",
    }
    env = {"THS_USERNAME": "already"}
    injected = mod.inject_user_env(environ=env, query=vals.get)
    assert env["HITHINK_FINANCE_API_KEY"] == "x" * 41
    assert env["THS_USERNAME"] == "already"  # 已有值不覆盖
    assert "THS_PASSWORD" not in env  # 空值不注入
    assert env["DASHSCOPE_API_KEY"] == "sk-abc"
    assert injected == {"HITHINK_FINANCE_API_KEY": 41, "DASHSCOPE_API_KEY": 6}
    assert all("x" * 41 not in k for k in injected)  # 只返回长度，不含值


def test_child_env_has_repo_on_pythonpath():
    mod = _load()
    env = mod._child_env()
    assert str(ROOT) in env["PYTHONPATH"].split(mod.os.pathsep)
    assert str(ROOT / ".venv" / "Lib" / "site-packages") in env["PYTHONPATH"].split(mod.os.pathsep)
