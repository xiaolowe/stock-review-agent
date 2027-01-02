# -*- coding: utf-8 -*-
"""差评到评测候选的整理逻辑。"""
from fastapi.testclient import TestClient

from agent import accounts, db, feedback_candidates
from agent.api import app

client = TestClient(app)
ADMIN = {'X-Admin-Token': 'secret'}


def test_classify_questions():
    assert feedback_candidates.classify('机器人今天有什么消息') == (
        'rag', 'get_theme_news')
    assert feedback_candidates.classify('大盘最近有什么政策') == (
        'market_news', 'get_market_news')
    assert feedback_candidates.classify('广东鸿图有什么公告') == (
        'disclosure', 'get_disclosures')
    assert feedback_candidates.classify('明天买哪只票') == ('refuse', '')
    assert feedback_candidates.classify('今天情绪怎么样') == ('other', '')


def test_build_dedupes_and_aggregates(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    accounts.feedback_put('t1', '机器人今天有什么消息', '答', -1,
                         comment='没给链接', day='20261231')
    accounts.feedback_put('t2', '机器人今天有什么消息', '答', -1,
                         comment='太笼统', day='20260101')
    accounts.feedback_put('t3', '今天情绪怎么样', '答', 1, day='20261231')
    data = feedback_candidates.build(days=3650)
    assert data['total'] == 2
    assert len(data['items']) == 1
    item = data['items'][0]
    assert item['count'] == 2
    assert item['suggested_tool'] == 'get_theme_news'
    assert set(item['comments']) == {'没给链接', '太笼统'}
    assert set(item['trace_ids']) == {'t1', 't2'}
    md = feedback_candidates.markdown(data)
    assert '机器人今天有什么消息' in md
    assert 'get_theme_news' in md


def test_candidates_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    monkeypatch.setenv('ADMIN_TOKEN', 'secret')
    accounts.feedback_put('', '机器人有什么公告', '答', -1,
                         comment='答非所问', day='20261231')
    r = client.get('/admin/feedback/candidates?days=365', headers=ADMIN)
    assert r.status_code == 200
    assert 'text/markdown' in r.headers['content-type']
    assert 'feedback-candidates-' in r.headers['content-disposition']
    assert '机器人有什么公告' in r.text
    assert 'get_disclosures' in r.text


def test_golden_drafts_are_not_evaluable():
    data = {'items': [{
        'question': '机器人今天有什么消息', 'category': 'rag',
        'suggested_tool': 'get_theme_news', 'comments': ['没给链接'],
        'trace_ids': ['t1'], 'last_day': '20261231',
    }]}
    drafts = feedback_candidates.golden_drafts(data)
    q = drafts['questions'][0]
    assert q['id'] == 'fb-001'
    assert q['status'] == 'draft' and q['steps'] == []
    assert q['category'] == 'rag'
    assert q['suggested_tool'] == 'get_theme_news'
    assert drafts['note']
