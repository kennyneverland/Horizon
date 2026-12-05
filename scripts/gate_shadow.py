"""主营闸门影子模式的命令行入口（薄封装，不含实现）。

实现只有一份，在 ``src/ai/gate_shadow.py``；早报流程也直接调那一份的
``record()``。这里只做一件事：直接跑脚本时 ``sys.path[0]`` 是 ``scripts/``，
导入不到 ``src`` 包，所以先把仓库根插进 ``sys.path``，再原样转出实现。

用法：
    python scripts/gate_shadow.py [YYYY-MM-DD]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ai.gate_shadow import *  # noqa: E402,F401,F403
from src.ai.gate_shadow import main  # noqa: E402,F401

if __name__ == "__main__":
    main()
