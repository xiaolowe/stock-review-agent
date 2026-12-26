# -*- coding: utf-8 -*-
"""涨停原因词频与题材对比工具测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_reasons_default():
    r = client.get('/tools/reasons')
    assert r.status_code == 200
    d = r.json()
    assert d['n'] > 0 and d['tags']
    counts = [t['count'] for t in d['tags']]
    assert counts == sorted(counts, reverse=True)
    assert d['tags'][0]['stocks']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_theme_compare():
    r = client.get('/tools/theme_compare', params={
        'theme_a': '机器人', 'theme_b': '储能 / 新能源', 'days': 5})
    assert r.status_code == 200
    d = r.json()
    assert len(d['themes']) == 2
    assert d['days'] == 5
    assert all(len(t['counts']) == 5 for t in d['themes'])
    assert d['themes'][0]['total'] > 0


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照数据')
def test_theme_compare_unknown_theme():
    r = client.get('/tools/theme_compare', params={
        'theme_a': '机器人', 'theme_b': '不存在的题材'})
    assert r.status_code == 404
