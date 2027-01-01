# -*- coding: utf-8 -*-
"""市场级资讯缓存测试。"""
import json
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


def test_market_news_snippets(tmp_path, monkeypatch):
    cache = tmp_path / 'market_news_cache.json'
    cache.write_text(json.dumps({
        'generated_at': '20270101', 'days': 2, 'items': [{
            'date': '2027-01-01', 'title': 'A股年度榜单出炉',
            'media': '测试媒体', 'url': 'https://example.com/m',
            'digest': '摘要',
        }],
    }, ensure_ascii=False), encoding='utf-8')
    text = tmp_path / 'news_text.json'
    text.write_text(json.dumps({'items': {
        'https://example.com/m': {
            'kind': 'market', 'date': '2027-01-01',
            'title': 'A股年度榜单出炉', 'media': '测试媒体',
            'url': 'https://example.com/m',
            'text': 'A股年度榜单出炉\n'
                    '上证指数全年上涨 10%，创业板指上涨 15%。\n'
                    '成交额创历史新高。',
        },
    }}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(tools, 'MARKET_NEWS', str(cache))
    monkeypatch.setattr(tools, 'NEWS_TEXT', str(text))
    tools._CACHE.clear()
    out = tools.market_news(end='20270101', days=2, snippets=2)
    assert out['snippet_count'] >= 1
    assert '上证指数' in out['snippets'][0]['text']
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
