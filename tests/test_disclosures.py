# -*- coding: utf-8 -*-
"""公告/研报缓存工具测试。"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import tools
from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_CACHE = (ROOT / 'data' / 'disclosure_cache.json').exists()
client = TestClient(app)


def _write_text_cache(path, items):
    path.write_text(json.dumps({'items': items}, ensure_ascii=False),
                    encoding='utf-8')


def test_disclosures_without_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, 'DISCLOSURE', str(tmp_path / 'missing.json'))
    tools._CACHE.clear()
    with pytest.raises(ValueError):
        tools.disclosures('002101')
    tools._CACHE.clear()


def test_snippets_without_text_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, 'DISCLOSURE_TEXT',
                        str(tmp_path / 'missing.json'))
    tools._CACHE.clear()
    assert tools._disclosure_snippets({'002101'}, '机器人', '机器人',
                                      '2026-12-01', '2026-12-31', 3) == []
    tools._CACHE.clear()


def test_snippets_prefer_theme_paragraph(monkeypatch, tmp_path):
    path = tmp_path / 'disclosure_text.json'
    _write_text_cache(path, {
        'u1': {
            'kind': 'announcement', 'url': 'https://example.com/u1',
            'date': '2026-12-31', 'title': '某公司关于机器人关节模组项目的公告',
            'stock_code': '000001', 'stock_name': '某公司',
            'text': '证券代码：000001 证券简称：某公司 公告编号：2026-01\n'
                    '公司机器人关节模组项目正式投产，预计年产能 10 万套。\n'
                    '本次股东大会表决结果及出席会议情况详见附件。',
        },
    })
    monkeypatch.setattr(tools, 'DISCLOSURE_TEXT', str(path))
    tools._CACHE.clear()
    out = tools._disclosure_snippets({'000001'}, '机器人', '机器人',
                                     '2026-12-01', '2026-12-31', 3)
    assert out and '机器人关节模组' in out[0]['text']
    assert out[0]['url'] == 'https://example.com/u1'
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_CACHE, reason='需要 disclosure_cache.json')
def test_disclosures_stock():
    r = client.get('/tools/disclosures', params={'query': '002101'})
    assert r.status_code == 200
    d = r.json()
    assert d['type'] == 'stock' and d['stock'] == '广东鸿图'
    assert d['announcements']
    assert all(x['url'].startswith('http') for x in d['announcements'])
    assert isinstance(d['snippets'], list)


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


def test_announcement_kind_mapping():
    assert tools._announcement_kind(
        {'type': '调研活动', 'title': ''}) == '调研'
    assert tools._announcement_kind(
        {'type': '回复问询函公告', 'title': ''}) == '问询'
    assert tools._announcement_kind(
        {'type': '股东/实际控制人股份增持', 'title': ''}) == '增减持'
    assert tools._announcement_kind(
        {'type': '回购报告书', 'title': ''}) == '回购'
    assert tools._announcement_kind(
        {'type': '其他', 'title': '关于股东大会的通知'}) == '其他'
