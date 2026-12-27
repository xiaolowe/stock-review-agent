# -*- coding: utf-8 -*-
"""市场级资讯缓存测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import tools
from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_CACHE = (ROOT / 'data' / 'market_news_cache.json').exists()
client = TestClient(app)


def test_market_news_without_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, 'MARKET_NEWS', str(tmp_path / 'missing.json'))
    tools._CACHE.clear()
    with pytest.raises(ValueError):
        tools.market_news()
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_CACHE, reason='需要 market_news_cache.json')
def test_market_news_endpoint():
    r = client.get('/tools/market_news', params={'days': 7, 'limit': 5})
    assert r.status_code == 200
    d = r.json()
    assert d['count'] >= len(d['items']) >= 1
    dates = [x['date'] for x in d['items']]
    assert dates == sorted(dates, reverse=True)
    assert all(x['url'].startswith('http') for x in d['items'])


@pytest.mark.skipif(not HAS_CACHE, reason='需要 market_news_cache.json')
def test_market_review_endpoint():
    r = client.get('/tools/market_review',
                   params={'date': '20261225', 'days': 7})
    assert r.status_code == 200
    d = r.json()
    assert d['date'] == '20261225'
    assert d['ranking']['total_limit_up'] > 0
    assert d['sentiment']['score'] is not None
    assert 'market_news' in d and d['note']
