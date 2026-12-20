# -*- coding: utf-8 -*-
import json

from src.processing import focus_ledger as fl


def test_record_adds_code_and_float_mv(tmp_path, monkeypatch):
    monkeypatch.setattr(fl, '_DIR', tmp_path)
    monkeypatch.setattr(fl, '_fetch_float_mv', lambda codes, timeout=12.0: {'600519': 18956.74})
    payload = {
        'focus_pos': {'贵州茅台': {'gain60': '+5%', 'from_high': '-2%'}},
        'focus': {'主线': [{'theme': '白酒', 'signal': '测试',
                           'stocks': [{'name': '贵州茅台', 'role': '龙头'}]}]},
        'filter': {'主线强攻': {'rows': [{'name': '贵州茅台', 'code': '600519', 'sector': '白酒',
                                       'gain60': '+5%', 'from_high60': '-2%'}]}},
    }
    path = fl.record(payload, '2026-12-21', {'focus': payload['focus']})
    doc = json.loads(path.read_text(encoding='utf-8').splitlines()[0])
    st = doc['model']['主线'][0]['stocks'][0]
    assert st['code'] == '600519'
    assert st['float_mv'] == 18956.74
    assert doc['lianban']['主线强攻'][0]['float_mv'] == 18956.74
