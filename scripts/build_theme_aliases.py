# -*- coding: utf-8 -*-
"""生成 data/theme_aliases.json 的写方（第 14 项，2026-12-24）。

背景：theme_aliases.json 一直是「读活写死」——读方（ashare_themes 别名 overlay、
theme_picker 召回词）在读，但写方未接线，文件停在 12-03 的手工版。

口径（2026-12-19 定）：只收「有据可查的别名」，不做自动同义合并之外的推断：
  1. 人工显式条目：`src/processing/theme_alias.py` 的 MANUAL，每条带依据（basis）；
  2. 成员表反推：`theme_alias.build_from_members` 按 concept_cache.json 成员重合度
     自举（Jaccard ≥ 0.85 且包含度 ≥ 0.95 且交集 ≥ 5 只，两个名字几乎同一批票）；
  3. 保留现有手工英文别名 overlay 的 groups 不动（它们没有 source 字段，原样透传）。

写出的 groups 每条带 source（auto / manual），重复运行时先清掉上一次生成的
source 组再写，保证幂等；读者（ashare_themes._load_alias_overlay、
theme_picker._merge_aliases）只读 groups 的 w / themes / terms，多余字段忽略。

用法：
  python scripts/build_theme_aliases.py            # 只报告不写
  python scripts/build_theme_aliases.py --apply    # 写回 data/theme_aliases.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.processing import theme_alias  # noqa: E402

ALIAS_PATH = Path("data/theme_aliases.json")
MEMBERS_PATH = Path("data/concept_cache.json")
INDEX_PATH = Path("data/theme_index.json.gz.b64")
GENERATED_SOURCES = {"auto", "manual"}

# 2027-01-03：对齐到当前索引名 + 同名词去重的口径与实现在 theme_alias（单点归一化），
# 写方只负责传入索引名。
normalize_groups = theme_alias.normalize_groups
load_index_names = theme_alias.load_index_names


def build_groups(members: Dict[str, set]) -> List[Dict[str, Any]]:
    """两类有据可查的别名 → groups（与手工英文 overlay 同构）。"""
    auto = theme_alias.build_from_members(members)
    mapping = auto.get("mapping") or {}
    groups: List[Dict[str, Any]] = []
    for name in sorted(mapping):
        terms = [t for t in mapping[name] if t and t != name]
        if not terms:
            continue
        groups.append(
            {
                "source": "auto",
                "w": 1.0,
                "themes": [name],
                "terms": terms,
                "basis": "成员表反推（Jaccard≥%.2f，包含度≥%.2f）"
                % (
                    auto["params"]["min_jaccard"],
                    auto["params"]["min_contain"],
                ),
            }
        )
    for name in sorted(theme_alias.MANUAL):
        spec = theme_alias.MANUAL[name] or {}
        terms = [t for t in (spec.get("aliases") or []) if t and t != name]
        if not terms:
            continue
        groups.append(
            {
                "source": "manual",
                "w": 1.0,
                "themes": [name],
                "terms": terms,
                "basis": str(spec.get("basis") or ""),
            }
        )
    return groups


def build_document(
    existing: Dict[str, Any],
    members: Dict[str, set],
    now: str,
    index_names: Optional[set] = None,
) -> Dict[str, Any]:
    """旧文件里的手工组原样保留，只替换上次生成的 auto/manual 组。

    2027-01-03：传入 index_names 时，对 kept + gen 统一做「题材名对齐到当前索引 +
    同名词去重 + 同题材同权同源合并」，处置明细写进 generated["normalized"]。
    """
    kept = [
        g
        for g in (existing.get("groups") or [])
        if isinstance(g, dict) and g.get("source") not in GENERATED_SOURCES
    ]
    gen = build_groups(members)
    groups = kept + gen
    normalized = None
    if index_names:
        groups, report = normalize_groups(groups, index_names)
        normalized = {
            "index_names": len(index_names),
            "aligned_themes": report["aligned"],
            "dropped_theme_missing": report["dropped_theme_missing"],
            "dropped_term_same_name": report["dropped_term_same_name"],
            "dropped_empty_groups": report["dropped_empty"],
        }
    doc = dict(existing)
    doc["version"] = int(existing.get("version") or 1)
    doc["updated"] = now
    doc["groups"] = groups
    doc["generated"] = {
        "by": "scripts/build_theme_aliases.py",
        "auto_groups": sum(1 for g in groups if g.get("source") == "auto"),
        "manual_groups": sum(1 for g in groups if g.get("source") == "manual"),
        "kept_manual_overlay_groups": sum(
            1 for g in groups if g.get("source") not in GENERATED_SOURCES
        ),
    }
    if normalized is not None:
        doc["generated"]["normalized"] = normalized
    return doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="写回 data/theme_aliases.json")
    ap.add_argument("--out", default=str(ALIAS_PATH))
    ap.add_argument("--members", default=str(MEMBERS_PATH))
    ap.add_argument("--index", default=str(INDEX_PATH))
    args = ap.parse_args()
    out = Path(args.out)
    existing: Dict[str, Any] = {}
    if out.exists():
        try:
            existing = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"aliases: 读不了旧文件（{exc}），按空文件重建", file=sys.stderr)
            existing = {}
    members = theme_alias.load_members(Path(args.members))
    if not members:
        print(
            f"aliases: 成员表为空（{args.members}），不写回，避免把已有别名清空",
            file=sys.stderr,
        )
        return 1
    index_names = load_index_names(Path(args.index))
    if not index_names:
        print(
            f"aliases: 题材索引读不到（{args.index}），跳过对齐与同名词去重",
            file=sys.stderr,
        )
    now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    doc = build_document(existing, members, now, index_names or None)
    gen = doc["generated"]
    print(
        "aliases: groups=%d（手工英文 overlay 保留 %d，自动 %d，显式 %d），成员表题材 %d"
        % (
            len(doc["groups"]),
            gen["kept_manual_overlay_groups"],
            gen["auto_groups"],
            gen["manual_groups"],
            len(members),
        ),
        file=sys.stderr,
    )
    norm = gen.get("normalized")
    if norm:
        print(
            "aliases: 索引 %d 名；对齐 %d 个旧名；丢组（题材不在索引）%d；去同名/自名词 %d；去空组 %d"
            % (
                norm["index_names"],
                len(norm["aligned_themes"]),
                len(norm["dropped_theme_missing"]),
                len(norm["dropped_term_same_name"]),
                len(norm["dropped_empty_groups"]),
            ),
            file=sys.stderr,
        )
    if not args.apply:
        print("aliases: 未加 --apply，只报告不写回", file=sys.stderr)
        return 0
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    tmp.replace(out)
    print(f"aliases: 已写回 {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
