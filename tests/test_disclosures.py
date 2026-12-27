# -*- coding: utf-8 -*-
"""公告/研报缓存工具测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import tools
from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_CACHE = (ROOT / 'data' / 'disclosure_cache.json').exists()
client = TestClient(app)


def test_disclosures_without_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, 'DISCLOSURE', str(tmp_path / 'missing.json'))
    tools._CACHE.clear()
    with pytest.raises(ValueError):
        tools.disclosures('002101')
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_CACHE, reason='需要 disclosure_cache.json')
def test_disclosures_stock():
    r = client.get('/tools/disclosures', params={'query': '002101'})
    assert r.status_code == 200
    d = r.json()
    assert d['type'] == 'stock' and d['stock'] == '广东鸿图'
    assert d['announcements']
    assert all(x['url'].startswith('http') for x in d['announcements'])


@pytest.mark.skipif(not HAS_CACHE, reason='需要 disclosure_cache.json')
def test_disclosures_theme_reports():
    r = client.get('/tools/disclosures',
                   params={'query': '机器人', 'days': 30})
    assert r.status_code == 200
    d = r.json()
    assert d['type'] == 'theme'
    assert d['industry_reports']
    titles = ' '.join(x['title'] for x in d['industry_reports'])
    assert '机器人' in titles


@pytest.mark.skipif(not HAS_CACHE, reason='需要 disclosure_cache.json')
def test_disclosures_unknown():
    r = client.get('/tools/disclosures', params={'query': '不存在的票'})
    assert r.status_code == 404
