# -*- coding: utf-8 -*-
"""归类依据工具测试（需要本地快照）。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app
from agent.tool_specs import dispatch

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_classification_stock_fallback():
    r = client.get('/tools/classification',
                   params={'date': '20261231', 'query': '深中华A'})
    assert r.status_code == 200
    d = r.json()
    assert d['mode'] == 'stock' and d['count'] >= 1
    s = d['stocks'][0]
    assert s['theme'] == '有色金属'
    assert s['first_tag'] == '深圳本地股' and s['matched_tag'] == '黄金珠宝'
    assert s['fallback'] is True
    assert '黄金珠宝' in s['reason']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_classification_theme_and_summary():
    d = client.get('/tools/classification',
                   params={'date': '20261231', 'query': '机器人'}).json()
    assert d['mode'] == 'theme' and d['theme'] == '机器人' and d['count'] > 0
    assert all(s['theme'] == '机器人' for s in d['stocks'])

    d = client.get('/tools/classification',
                   params={'date': '20261231'}).json()
    assert d['mode'] == 'summary' and d['total_limit_up'] > 0
    assert d['themes']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_classification_unknown_and_dashed():
    r = client.get('/tools/classification',
                   params={'date': '20261231', 'query': '不存在的票'})
    assert r.status_code == 404
    out = dispatch('get_classification',
                   {'date': '2026-12-31', 'query': '机器人'})
    assert out['date'] == '20261231'
