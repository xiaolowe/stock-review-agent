# -*- coding: utf-8 -*-
"""按流通市值分档的涨停结构测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_AUCTION = (ROOT / 'data' / 'auction_full').exists() and \
    any((ROOT / 'data' / 'auction_full').glob('*.csv'))
client = TestClient(app)


@pytest.mark.skipif(not HAS_AUCTION, reason='需要全市场竞价快照（含流通市值）')
def test_cap_breadth():
    r = client.get('/tools/cap_breadth')
    assert r.status_code == 200
    d = r.json()
    assert len(d['buckets']) == 3
    assert sum(b['n'] for b in d['buckets']) == d['covered']
    assert d['covered'] > 0


@pytest.mark.skipif(not HAS_AUCTION, reason='需要全市场竞价快照（含流通市值）')
def test_cap_breadth_missing_day():
    r = client.get('/tools/cap_breadth', params={'date': '20251111'})
    assert r.status_code == 404
    assert '没有竞价快照' in r.json()['detail']
