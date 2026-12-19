# -*- coding: utf-8 -*-
"""工具层契约测试：只验证接口形状、错误码和关键数字。

公开仓库不带数据，没有本地快照时整组跳过。
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
pytestmark = pytest.mark.skipif(not HAS_DATA, reason='需要本地 data/ 快照')
client = TestClient(app)


def test_health():
    r = client.get('/health')
    assert r.status_code == 200
    assert r.json()['status'] == 'ok'


def test_days_are_sorted_yyyymmdd():
    r = client.get('/days')
    assert r.status_code == 200
    days = r.json()['days']
    assert days and days == sorted(days)
    assert all(len(d) == 8 and d.isdigit() for d in days)


def test_sentiment_shape_and_value():
    r = client.get('/tools/sentiment', params={'date': '20261218'})
    assert r.status_code == 200
    d = r.json()
    assert d['date'] == '20261218'
    assert d['score'] == 49.3
    assert d['label'] == '温和'


def test_summary_contract():
    r = client.get('/tools/summary', params={'date': '20261218'})
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {'date', 'sentiment', 'ranking', 'ladder', 'breadth'}
    assert d['ranking']['date'] == '20261218'
    assert d['ranking']['total_limit_up'] == 50


def test_bad_date_format_422():
    r = client.get('/tools/sentiment', params={'date': '2026-12-18'})
    assert r.status_code == 422


def test_missing_day_404():
    r = client.get('/tools/sentiment', params={'date': '20261220'})
    assert r.status_code == 404
    assert '可用范围' in r.json()['detail']


def test_breadth_distinguishes_members_and_covered():
    r = client.get('/tools/breadth', params={'date': '20260908'})
    assert r.status_code == 200
    d = r.json()
    assert d['members'] == 458
    assert d['covered'] == 457


def test_unknown_theme_404():
    r = client.get('/tools/members',
                   params={'theme': '不存在的题材', 'date': '20261218'})
    assert r.status_code == 404


def test_members_normalizes_theme_spacing():
    r = client.get('/tools/members',
                   params={'theme': '半导体/芯片', 'date': '20261218'})
    assert r.status_code == 200
    d = r.json()
    assert d['theme'] == '半导体 / 芯片'
    assert d['members']


def test_openapi_exposes_tool_paths():
    spec = client.get('/openapi.json').json()
    paths = set(spec['paths'])
    for p in ('/tools/sentiment', '/tools/ranking', '/tools/breadth',
              '/tools/ladder', '/tools/members', '/tools/summary'):
        assert p in paths
