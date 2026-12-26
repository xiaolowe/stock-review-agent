# -*- coding: utf-8 -*-
"""炸板池与集合竞价工具测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_BREAK = (ROOT / 'data' / 'limit_break_snapshots.csv').exists()
HAS_AUCTION = (ROOT / 'data' / 'auction_full').exists() and \
    any((ROOT / 'data' / 'auction_full').glob('*.csv'))
client = TestClient(app)


@pytest.mark.skipif(not HAS_BREAK, reason='需要炸板快照')
def test_breaks_default():
    r = client.get('/tools/breaks')
    assert r.status_code == 200
    d = r.json()
    assert d['n'] > 0
    assert 0 <= d['break_ratio'] <= 100
    opens = [s['opens'] for s in d['stocks']]
    assert opens == sorted(opens, reverse=True)


@pytest.mark.skipif(not HAS_BREAK, reason='需要炸板快照')
def test_breaks_theme_filter():
    r = client.get('/tools/breaks', params={'theme': '机器人'})
    assert r.status_code == 200
    d = r.json()
    assert d['theme'] == '机器人'
    assert all(s['theme'] == '机器人' for s in d['stocks'])


@pytest.mark.skipif(not HAS_BREAK, reason='需要炸板快照')
def test_breaks_unknown_theme():
    r = client.get('/tools/breaks', params={'theme': '不存在的题材'})
    assert r.status_code == 404


@pytest.mark.skipif(not HAS_AUCTION, reason='需要全市场竞价快照')
def test_auction_default():
    r = client.get('/tools/auction')
    assert r.status_code == 200
    d = r.json()
    assert d['n'] > 1000
    assert d['up'] + d['down'] <= d['n']
    assert 0 <= d['up_ratio'] <= 100
    assert len(d['top_amount']) <= 5


@pytest.mark.skipif(not HAS_AUCTION, reason='需要全市场竞价快照')
def test_auction_missing_day():
    r = client.get('/tools/auction', params={'date': '20251111'})
    assert r.status_code == 404
    assert '没有竞价快照' in r.json()['detail']
