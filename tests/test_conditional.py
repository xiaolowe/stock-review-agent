# -*- coding: utf-8 -*-
"""历史同条件统计（get_conditional）测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists() and \
    (ROOT / 'data' / 'sentiment.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与情绪数据')
def test_conditional_sentiment_low():
    r = client.get('/tools/conditional', params={
        'metric': 'sentiment', 'op': '<', 'value': 20,
        'target': 'limit_up_count', 'end': '20261225'})
    assert r.status_code == 200
    d = r.json()
    assert d['n'] > 0
    assert 0 <= d['up_ratio'] <= 100
    assert d['next_min'] <= d['next_mean'] <= d['next_max']
    assert len(d['examples']) <= 5
    assert d['window']['end'] == '20261225'


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与情绪数据')
def test_conditional_no_match():
    r = client.get('/tools/conditional', params={
        'metric': 'sentiment', 'op': '<', 'value': -999,
        'end': '20261225'})
    assert r.status_code == 404
    assert '没有满足' in r.json()['detail']


def test_conditional_rejects_bad_op():
    r = client.get('/tools/conditional', params={'op': '='})
    assert r.status_code == 422


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照与情绪数据')
def test_conditional_tolerates_quoted_op():
    from agent.tool_specs import dispatch
    out = dispatch('get_conditional', {
        'metric': 'sentiment', 'op': '<="', 'value': 20,
        'target': 'limit_up_count', 'end': '20261225'})
    assert out['n'] > 0
