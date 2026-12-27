# -*- coding: utf-8 -*-
"""资金流工具测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_FLOW = (ROOT / 'data' / 'money_flow').exists() and \
    any((ROOT / 'data' / 'money_flow').glob('*.csv'))
client = TestClient(app)


@pytest.mark.skipif(not HAS_FLOW, reason='需要资金流数据')
def test_money_flow_default():
    r = client.get('/tools/money_flow')
    assert r.status_code == 200
    d = r.json()
    assert d['covered'] > 0
    assert d['themes'] and d['best']
    nets = [t['net'] for t in d['themes']]
    assert nets == sorted(nets, reverse=True)


@pytest.mark.skipif(not HAS_FLOW, reason='需要资金流数据')
def test_money_flow_theme_filter():
    r = client.get('/tools/money_flow', params={'date': '20261225', 'theme': '机器人'})
    assert r.status_code == 200
    d = r.json()
    assert d['theme'] == '机器人'
    assert all(s['theme'] == '机器人' for s in d['best'])


@pytest.mark.skipif(not HAS_FLOW, reason='需要资金流数据')
def test_money_flow_unknown_day():
    r = client.get('/tools/money_flow', params={'date': '20240101'})
    assert r.status_code == 404
