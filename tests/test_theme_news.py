# -*- coding: utf-8 -*-
"""题材资讯缓存工具测试。"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import tools
from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_NEWS = (ROOT / 'data' / 'news_cache.json').exists()
client = TestClient(app)


@pytest.fixture
def fake_news(tmp_path, monkeypatch):
    path = tmp_path / 'news_cache.json'
    path.write_text(json.dumps({
        '20261224|机器人': [
            {'date': '2026-12-24 10:00:00', 'title': '机器人产业大会召开',
             'content': '大会发布了新品。', 'mediaName': '测试媒体',
             'url': 'https://example.com/a'},
            {'date': '2026-12-24 09:00:00', 'title': '机器人产业大会召开',
             'content': '重复条目', 'mediaName': '另一家',
             'url': 'https://example.com/dup'},
            {'date': '2026-12-24 11:00:00', 'title': '机器人板块拉升',
             'content': '行情播报模板稿', 'mediaName': '测试媒体',
             'url': 'https://example.com/noise'},
            {'date': '2026-12-23 10:00:00', 'title': '昨天的机器人新闻',
             'content': '窗口外', 'mediaName': '测试媒体',
             'url': 'https://example.com/old'},
            {'date': '2026-12-24 12:00:00', 'title': '没有链接的条目',
             'content': '', 'mediaName': '测试媒体', 'url': ''},
        ],
        '20261224|半导体': [
            {'date': '2026-12-24 08:00:00', 'title': '半导体设备招标',
             'content': '', 'mediaName': '测试媒体',
             'url': 'https://example.com/chip'},
        ],
    }, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(tools, 'NEWS', str(path))
    tools._CACHE.clear()
    yield
    tools._CACHE.clear()


def test_news_filters_window_noise_and_duplicates(fake_news):
    out = tools.theme_news('机器人', '20261224', days=1, limit=10)
    assert out['keyword'] == '机器人'
    assert out['window'] == {'start': '20261224', 'end': '20261224'}
    assert out['count'] == 1
    assert out['items'][0]['title'] == '机器人产业大会召开'
    assert out['items'][0]['url'] == 'https://example.com/a'
    assert '半导体' in out['available']


def test_news_snippets_use_article_text(fake_news, tmp_path, monkeypatch):
    path = tmp_path / 'news_text.json'
    path.write_text(json.dumps({'items': {
        'https://example.com/a': {
            'kind': 'theme', 'date': '2026-12-24',
            'title': '机器人产业大会召开',
            'media': '测试媒体', 'url': 'https://example.com/a',
            'text': '机器人产业大会召开\n'
                    '大会发布了新一代人形机器人，并宣布明年量产。\n'
                    '多家零部件厂商参加。',
        },
    }}, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(tools, 'NEWS_TEXT', str(path))
    tools._CACHE.clear()
    out = tools.theme_news('机器人', '20261224', days=1, snippets=2)
    assert out['snippet_count'] >= 1
    assert '新一代人形机器人' in out['snippets'][0]['text']
    assert out['snippets'][0]['url'] == 'https://example.com/a'
    tools._CACHE.clear()


def test_news_unknown_theme_returns_available(fake_news):
    out = tools.theme_news('不存在', '20261224', days=1)
    assert out['theme'] == '' and out['keyword'] == ''
    assert out['count'] == 0
    assert out['available'] == ['半导体', '机器人']


def test_news_no_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, 'NEWS', str(tmp_path / 'missing.json'))
    tools._CACHE.clear()
    with pytest.raises(ValueError):
        tools.theme_news('机器人')
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_NEWS, reason='需要 news_cache.json')
def test_theme_news_endpoint():
    r = client.get('/tools/theme_news',
                   params={'theme': '机器人', 'date': '20261225', 'days': 3})
    assert r.status_code == 200
    d = r.json()
    assert d['items']
    assert d['count'] >= len(d['items'])
    dates = [x['date'] for x in d['items']]
    assert dates == sorted(dates, reverse=True)
    assert all(x['url'].startswith('http') for x in d['items'])


@pytest.mark.skipif(not HAS_NEWS, reason='需要 news_cache.json')
def test_theme_news_unknown_day():
    r = client.get('/tools/theme_news',
                   params={'theme': '机器人', 'date': '20240101'})
    assert r.status_code == 404
