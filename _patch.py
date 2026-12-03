import io, sys
p = 'scripts/build_theme_pool.py'
s = io.open(p, encoding='utf-8', newline='').read()

R = []
R.append((
'    return _NAME_PREFIX_RE.sub("", name).strip()\n\n\ndef fetch(',
'    return _NAME_PREFIX_RE.sub("", name).strip()\n\n\ndef _key(name: str) -> str:\n    """比对用的键：去掉所有空白与 XD/ST 前缀。\n\n    页面会把某些名字渲染成「远 望 谷」，而强度序那一段可能写「远望谷」，\n    不去空白就会当成两只股，强度序里的那只拿不到名次、掉到代码序里去。\n    """\n    return _strip_prefix(_WS_RE.sub("", str(name or "")))\n\n\ndef fetch('))

R.append((
'    code_of: Dict[str, str] = {}\n    for code, name in listed:\n        code_of.setdefault(name, code)\n        code_of.setdefault(_strip_prefix(name), code)\n',
'    code_of: Dict[str, str] = {}\n    name_of: Dict[str, str] = {}\n    for code, name in listed:\n        name_of.setdefault(code, name)\n        for key in (name, _strip_prefix(name), _key(name)):\n            if key:\n                code_of.setdefault(key, code)\n'))

R.append((
'        code = code_of.get(name) or code_of.get(_strip_prefix(name))\n',
'        code = code_of.get(name) or code_of.get(_strip_prefix(name)) or code_of.get(_key(name))\n'))

R.append((
'        members.append({"name": name, "code": code, "rank": rank})\n',
'        # 显示名用完整名单里的写法（页面上「远 望 谷」保持带空格），不用强度序那段的简写。\n        members.append({"name": name_of.get(code) or name, "code": code, "rank": rank})\n'))

R.append((
'        declared = found or len(members)\n',
'        declared = found or len(members)\n        # 强度序那一段是最容易静默丢掉的信息：抽不到就整份名单退化成代码序，\n        # 抽到了但名字对不上就会掉到后面。两种都得当晚就能在日志里看到。\n        hit_rank = sum(1 for m in members if m.get("rank"))\n        if not ranked:\n            print(\n                f"[{i}/{total}] {name}: 没定位到强度序那一段，总名单按代码序",\n                file=sys.stderr,\n            )\n        elif hit_rank < len(ranked):\n            print(\n                f"[{i}/{total}] {name}: 强度序 {len(ranked)} 只只对上 {hit_rank} 只，"\n                "未对上的掉到代码序",\n                file=sys.stderr,\n            )\n'))

for old, new in R:
    if s.count(old) != 1:
        sys.stderr.write('ANCHOR MISS x%d: %r\n' % (s.count(old), old[:40]))
        raise SystemExit(2)
    s = s.replace(old, new)

io.open(p, 'w', encoding='utf-8', newline='').write(s)
print('patched', len(s.encode('utf-8')))
