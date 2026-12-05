# -*- coding: utf-8 -*-
"""把 pool.json 里「有名字没代码」的条目按名字反查补回（可重复跑）。

只补代码，不动 fetched_at：轮转队列不受影响，下次到点还会重抓一遍名单。
"""
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    spec = importlib.util.spec_from_file_location("btp", ROOT / "scripts" / "build_theme_pool.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = ROOT / "data" / "theme_pool" / "pool.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    themes = doc.get("themes") or {}
    filled = 0
    for name, entry in themes.items():
        missing = [str(n).strip() for n in (entry.get("unresolved") or []) if str(n).strip()]
        if not missing:
            continue
        got = mod.resolve_codes(missing)
        if not got:
            continue
        known = {m.get("code") for m in (entry.get("members") or [])}
        for hit in got.values():
            if hit["code"] in known:
                continue
            entry.setdefault("members", []).append({"name": hit["name"], "code": hit["code"], "rank": None})
            known.add(hit["code"])
        entry["unresolved"] = [n for n in missing if n not in got]
        filled += len(got)
        print(f"{name}: 补回 {len(got)} 只，剩 {len(entry['unresolved'])} 条")
    doc["unresolved_total"] = sum(len(e.get("unresolved") or []) for e in themes.values())
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(doc, ensure_ascii=False, indent=1))
    print(f"合计补回 {filled} 只，剩余未解析 {doc['unresolved_total']} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
