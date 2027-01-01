# -*- coding: utf-8 -*-
"""工具层契约测试：只验证接口形状、错误码和关键数字。

公开仓库不带数据，没有本地快照时整组跳过。
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app
from agent import tools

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
    expected = tools.sentiment('20261218')
    assert d['date'] == '20261218'
    assert d['score'] == expected['score']
    assert d['label'] == expected['label']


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
    assert d['members'] == 457
    assert d['covered'] == 456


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
              '/tools/ladder', '/tools/members', '/tools/summary',
              '/tools/series', '/tools/extremes', '/tools/stats',
              '/tools/theme_series', '/tools/screen', '/tools/ranking_diff',
              '/tools/run_length', '/tools/persistence', '/tools/theme_news',
              '/tools/market_news', '/tools/market_review',
              '/tools/week_review', '/tools/disclosures'):
        assert p in paths


def test_series_contract():
    r = client.get('/tools/series', params={'metric': 'sentiment', 'days': 5})
    assert r.status_code == 200
    d = r.json()
    assert d['metric'] == 'sentiment'
    assert d['n'] == 5 and len(d['points']) == 5
    assert d['points'][-1]['date'] == tools.available_days()[-1]
    assert set(d['stats']) == {'mean', 'median', 'min', 'max', 'change'}


def test_extremes_contract():
    r = client.get('/tools/extremes',
                   params={'metric': 'limit_up_count', 'n': 3, 'order': 'top'})
    assert r.status_code == 200
    d = r.json()
    vals = [p['value'] for p in d['points']]
    assert d['n'] == 3
    assert vals == sorted(vals, reverse=True)


def test_stats_range_contract():
    r = client.get('/tools/stats',
                   params={'metric': 'sentiment',
                           'start': '20261218', 'end': '20261225'})
    assert r.status_code == 200
    d = r.json()
    assert d['start'] == '20261218' and d['end'] == '20261225'
    assert d['n'] >= 4
    assert d['min'] <= d['mean'] <= d['max']


def test_series_unknown_metric_422():
    r = client.get('/tools/series', params={'metric': 'foo'})
    assert r.status_code == 422


def test_series_empty_range_404():
    r = client.get('/tools/stats',
                   params={'start': '20990101', 'end': '20990131'})
    assert r.status_code == 404


def test_theme_series_contract():
    r = client.get('/tools/theme_series',
                   params={'theme': '机器人', 'days': 20})
    assert r.status_code == 200
    d = r.json()
    assert d['theme'] == '机器人'
    assert d['n'] == 20 and len(d['points']) == 20
    assert d['top_days']


def test_screen_contract():
    r = client.get('/tools/screen',
                   params={'date': '20261225', 'boards_min': 2,
                           'seal_amount_min': 100000000})
    assert r.status_code == 200
    d = r.json()
    assert d['n'] >= 1
    assert all(s['boards'] >= 2 for s in d['stocks'])
    assert all(s['seal_amount'] >= 100000000 for s in d['stocks'])


def test_ranking_diff_contract():
    r = client.get('/tools/ranking_diff', params={'days': 3})
    assert r.status_code == 200
    d = r.json()
    assert len(d['days']) == 3
    assert d['movers']
    changes = [abs(m['change']) for m in d['movers']]
    assert changes == sorted(changes, reverse=True)


def test_run_length_contract():
    r = client.get('/tools/run_length',
                   params={'metric': 'limit_up_count', 'op': '<',
                           'value': 50, 'end': '20261230'})
    assert r.status_code == 200
    d = r.json()
    assert d['streak'] >= 1
    assert d['last_value'] < 50


def test_run_length_bad_op_422():
    r = client.get('/tools/run_length', params={'op': 'gt', 'value': 50})
    assert r.status_code == 422


def test_persistence_contract():
    r = client.get('/tools/persistence',
                   params={'days': 20, 'top': 5, 'streak': 2})
    assert r.status_code == 200
    d = r.json()
    assert d['top'] == 5 and d['min_streak'] == 2
    assert all(s['days'] >= 2 for s in d['streaks'])
