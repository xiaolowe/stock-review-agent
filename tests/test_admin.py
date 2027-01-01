# -*- coding: utf-8 -*-
"""管理接口测试：兑换码批量生成、列表与用量汇总。"""
import pytest
from fastapi.testclient import TestClient

from agent import accounts, db
from agent.api import app

client = TestClient(app)
ADMIN = {'X-Admin-Token': 'secret'}


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


@pytest.fixture
def admin(monkeypatch):
    monkeypatch.setenv('ADMIN_TOKEN', 'secret')
    yield


def test_admin_token_required(monkeypatch):
    monkeypatch.delenv('ADMIN_TOKEN', raising=False)
    assert client.get('/admin/codes').status_code == 503
    monkeypatch.setenv('ADMIN_TOKEN', 'secret')
    assert client.get('/admin/codes').status_code == 401
    assert client.get('/admin/codes',
                      headers={'X-Admin-Token': 'wrong'}).status_code == 401


def test_admin_create_and_list_codes(admin):
    r = client.post('/admin/codes',
                    json={'count': 3, 'days': 30, 'note': 'batch'},
                    headers=ADMIN)
    assert r.status_code == 200
    codes = r.json()['codes']
    assert len(codes) == 3

    listing = client.get('/admin/codes', headers=ADMIN).json()
    assert len(listing['codes']) == 3
    assert all(c['used_by'] is None for c in listing['codes'])
    assert {c['code'] for c in listing['codes']} == set(codes)


def test_admin_usage_summary(admin):
    accounts.log_usage(1, 'q1', tokens=100, cached=False)
    accounts.log_usage(1, 'q2', tokens=0, cached=True)
    r = client.get('/admin/usage', headers=ADMIN)
    assert r.status_code == 200
    d = r.json()
    assert d['total_requests'] == 2
    assert d['total_tokens'] == 100
    assert d['cache_hits'] == 1
    assert d['rows'][0]['user_id'] == 1


def test_admin_feedback_ui_page():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / 'agent' / 'static' /
            'admin.html').read_text(encoding='utf-8')
    assert '/admin/feedback/summary' in html
    assert '/admin/feedback' in html
    assert 'X-Admin-Token' in html
    assert 'feedbackRows' in html


def test_admin_feedback_export(admin):
    accounts.feedback_put('t1', '20261231 机器人怎么样？', '回答',
                          -1, '答非所问', 'web', '20270101')
    r = client.get('/admin/feedback/export', headers=ADMIN)
    assert r.status_code == 200
    assert r.headers['content-type'].startswith('text/markdown')
    assert 'attachment' in r.headers['content-disposition']
    assert '20261231 机器人怎么样？' in r.text
    assert '答非所问' in r.text


def test_admin_usage_range_summary(admin):
    conn = db.connect()
    rows = [
        (accounts.today(), 'q1', 100, 0, 100.0, 'get_sentiment', 'ok'),
        (accounts.today(), 'q2', 300, 1, 300.0,
         'get_sentiment,get_ranking', 'fallback'),
    ]
    for day, q, tokens, cached, latency, tools, status in rows:
        db.execute(
            conn,
            'INSERT INTO usage(user_id, day, question, tokens, cached, '
            'latency_ms, created_at, tools, status, source) '
            'VALUES(NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (day, q, tokens, cached, latency, 'x', tools, status, 'web'))
    conn.commit()
    conn.close()

    r = client.get('/admin/usage/summary?days=7', headers=ADMIN)
    assert r.status_code == 200
    d = r.json()
    assert d['requests'] == 2 and d['tokens'] == 400
    assert d['cached'] == 1 and d['cache_hit'] == 50.0
    assert d['avg_tokens'] == 200.0 and d['p95_latency_ms'] == 300.0
    assert d['top_tools'][0] == {'tool': 'get_sentiment', 'n': 2}
    assert d['statuses'] == {'ok': 1, 'fallback': 1}
