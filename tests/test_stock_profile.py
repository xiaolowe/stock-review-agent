# -*- coding: utf-8 -*-
"""个股涨停档案（get_stock_profile）的测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_profile_by_code():
    r = client.get('/tools/stock_profile', params={'query': '002101'})
    assert r.status_code == 200
    d = r.json()
    assert d['name'] == '广东鸿图'
    assert d['limit_up_count'] >= 1
    assert d['max_boards'] >= 1
    assert d['recent'][0]['date'] == d['last_date']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_profile_by_name():
    r = client.get('/tools/stock_profile', params={'query': '广东鸿图'})
    assert r.status_code == 200
    assert r.json()['code'] == '002101'


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_profile_unknown_code():
    r = client.get('/tools/stock_profile', params={'query': '999999'})
    assert r.status_code == 404
    assert '没有代码' in r.json()['detail']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_profile_ambiguous_name():
    r = client.get('/tools/stock_profile', params={'query': '科技'})
    assert r.status_code == 404
    assert '代码' in r.json()['detail']
