# -*- coding: utf-8 -*-
"""个股资讯工具测试。"""
import json

import pytest

from agent import tools


def test_stock_news_filters_window_and_specific(tmp_path, monkeypatch):
    path = tmp_path / 'stock_news_cache.json'
    path.write_text(json.dumps({
        'date': '20261231', 'stocks': {
            '000001': {'name': '测试股份', 'items': [
                {'date': '2026-12-31', 'title': '测试股份获大单',
                 'media': '测试媒体', 'url': 'https://example.com/a',
                 'digest': '公司公告', 'specific': True},
                {'date': '2026-12-20', 'title': '旧闻',
                 'media': '测试媒体', 'url': 'https://example.com/b',
                 'digest': '', 'specific': True},
            ]},
        },
    }, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(tools, 'STOCK_NEWS', str(path))
    monkeypatch.setattr(tools, 'resolve_stock', lambda q: ('000001', '测试股份'))
    tools._CACHE.clear()
    out = tools.stock_news('测试股份', '20261231', days=7, snippets=0)
    assert out['code'] == '000001'
    assert out['count'] == 1
    assert out['items'][0]['title'] == '测试股份获大单'
    tools._CACHE.clear()


def test_stock_news_without_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, 'STOCK_NEWS', str(tmp_path / 'missing.json'))
    monkeypatch.setattr(tools, 'resolve_stock', lambda q: ('000001', '测试股份'))
    tools._CACHE.clear()
    with pytest.raises(ValueError):
        tools.stock_news('测试股份')
    tools._CACHE.clear()
