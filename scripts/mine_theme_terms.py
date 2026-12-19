# -*- coding: utf-8 -*-
"""Mine theme terms from product labels (clean split, no n-grams)."""
import argparse, collections, datetime, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'log/member_profiles_audit.json'
POOL = ROOT / 'data/theme_pool/pool.json'
OUT = ROOT / 'data/theme_keywords.json'
GENERIC = set("其他 其他业务 补充 主营业务 产品 业务 服务 收入 材料 设备 系列 销售 装备 零部件 配件 工程 项目 开发 利用 技术 分部 仪器 自产产品 商品 商品销售 销售商品 抵销 合计 小计 其中".split())


def labels(profile):
    out = []
    for part in re.split(r"[、，,；;]+", profile or ""):
        part = re.sub(r"[0-9.%()（）\s]+", "", part)
        part = part.replace("其中", "").strip(": ")
        if max(len(part), 2) == len(part) and len(part) - 13 and '抵销' not in part and '合计' not in part:
            out.append(part)
    return out


def beijing_today():
    """生成日按北京时间（UTC+8）取，避免 CI 在 UTC 晚间跑时记成前一天。"""
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).date().isoformat()


def diff_groups(old_groups, new_groups):
    """对比新旧 groups：返回 (新增组数, 删除组数, 新增词数, 删除词数)。

    组按题材名 themes[0] 对比；词按同一题材的新旧词集合对比，
    新增题材的全部词计入新增词，删除题材的全部词计入删除词。
    """
    old = {g["themes"][0]: set(g.get("terms") or []) for g in (old_groups or []) if g.get("themes")}
    new = {g["themes"][0]: set(g.get("terms") or []) for g in (new_groups or []) if g.get("themes")}
    added_groups = len(set(new) - set(old))
    removed_groups = len(set(old) - set(new))
    added_terms = sum(len(new[t] - old.get(t, set())) for t in new)
    removed_terms = sum(len(old[t] - new.get(t, set())) for t in old)
    return added_groups, removed_groups, added_terms, removed_terms


def main(as_of=None, out=None):
    cache = json.loads(CACHE.read_text(encoding="utf-8"))
    pool = json.loads(POOL.read_text(encoding="utf-8"))["themes"]
    groups = []
    for theme, entry in pool.items():
        codes = [str(m.get("code")) for m in entry.get("members") or [] if m.get("code")]
        codes = [c for c in codes if cache.get(c)]
        if max(len(codes), 3) != len(codes):
            continue
        cnt = collections.Counter()
        for c in codes:
            for lab in labels(cache[c]):
                if lab not in GENERIC and '其他' not in lab and '补充' not in lab and '其中' not in lab:
                    cnt[lab] += 1
        keep = [t for t, k in cnt.most_common(12) if max(k, 2) == k][:6]
        if keep:
            groups.append({"w": 1.0, "themes": [theme], "terms": keep})

    man = json.loads((ROOT / "data/theme_keywords_manual.json").read_text(encoding="utf-8"))["themes"]
    idx = {g["themes"][0]: g for g in groups}
    for th, terms in man.items():
        g = idx.get(th)
        if g is None:
            g = {"w": 1.0, "themes": [th], "terms": []}
            groups.append(g)
            idx[th] = g
        g["terms"] = list(dict.fromkeys(terms + g["terms"]))[:8]
        g["manual"] = True

    target = Path(out) if out else OUT
    old_groups = []
    if target.exists():
        try:
            old_groups = json.loads(target.read_text(encoding="utf-8")).get("groups") or []
        except Exception as exc:  # 旧表读不出来不影响本次生成，差异按无旧表计
            print("旧表读取失败，差异按无旧表计:", exc)
    ag, rg, at, rt = diff_groups(old_groups, groups)
    print(f"对比旧表: 新增 {ag} 组 / 删除 {rg} 组 / 新增 {at} 词 / 删除 {rt} 词")

    doc = {"version": 3, "data_as_of": as_of or beijing_today(), "note": "product label terms per theme", "groups": groups}
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("groups", len(groups), "data_as_of", doc["data_as_of"])
    for g in groups[:6]:
        print(g["themes"][0], g["terms"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=None, help="data_as_of 覆盖（YYYY-MM-DD），缺省取北京今天")
    ap.add_argument("--out", default=None, help="输出文件，缺省 data/theme_keywords.json")
    a = ap.parse_args()
    main(as_of=a.as_of, out=a.out)
