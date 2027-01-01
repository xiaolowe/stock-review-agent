# -*- coding: utf-8 -*-
"""涨停次日表现（get_premium）的测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app
from agent import tools

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists() and \
    (ROOT / 'data' / 'money_flow').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与资金流数据')
def test_premium_default_day():
    r = client.get('/tools/premium')
    assert r.status_code == 200
    d = r.json()
    assert d['date'] < d['next_date']
    assert d['n'] > 0 and d['covered'] > 0
    assert -25 <= d['avg_change'] <= 25
    assert 0 <= d['up_ratio'] <= 100
    assert 0 <= d['again_ratio'] <= 100
    assert len(d['best']) <= 3


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与资金流数据')
def test_premium_theme_filter():
    r = client.get('/tools/premium', params={'date': '20261224', 'theme': '机器人'})
    assert r.status_code == 200
    d = r.json()
    assert d['theme'] == '机器人'
    assert d['n'] > 0
    assert all(s['theme'] == '机器人' for s in d['best'] + d['worst'])


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与资金流数据')
def test_premium_latest_day_without_next_day():
    day = tools.available_days()[-1]
    r = client.get('/tools/premium', params={'date': day})
    assert r.status_code == 404
    assert '下一交易日' in r.json()['detail']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与资金流数据')
def test_premium_unknown_theme():
    r = client.get('/tools/premium', params={'date': '20261224', 'theme': '不存在的题材'})
    assert r.status_code == 404
    assert '没有题材' in r.json()['detail']
