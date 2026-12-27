# -*- coding: utf-8 -*-
"""回答反馈接口测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import accounts, db
from agent.api import app

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]
ADMIN = {'X-Admin-Token': 'secret'}


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


@pytest.fixture
def admin(monkeypatch):
    monkeypatch.setenv('ADMIN_TOKEN', 'secret')
    yield


def test_feedback_accepts_up_and_down(admin):
    r = client.post('/feedback', json={
        'rating': 1, 'question': '今天情绪怎么样', 'answer': '情绪 9.0',
        'trace_id': 'abc', 'source': 'web'})
    assert r.status_code == 200 and r.json()['ok'] is True
    r = client.post('/feedback', json={
        'rating': -1, 'question': '明天买什么', 'answer': '我不能推荐',
        'comment': '答非所问'})
    assert r.status_code == 200

    listing = client.get('/admin/feedback', headers=ADMIN).json()['items']
    assert len(listing) == 2
    assert listing[0]['rating'] == -1
    assert listing[0]['comment'] == '答非所问'

    summary = client.get('/admin/feedback/summary', headers=ADMIN).json()
    assert summary['total'] == 2
    assert summary['up'] == 1 and summary['down'] == 1
    assert summary['recent_bad'][0]['question'] == '明天买什么'


def test_feedback_rejects_zero(admin):
    assert client.post('/feedback',
                       json={'rating': 0}).status_code == 422


def test_feedback_admin_requires_token(monkeypatch):
    monkeypatch.delenv('ADMIN_TOKEN', raising=False)
    assert client.get('/admin/feedback').status_code == 503
    monkeypatch.setenv('ADMIN_TOKEN', 'secret')
    assert client.get('/admin/feedback').status_code == 401


def test_feedback_summary_days_filter():
    fid = accounts.feedback_put('', 'q', 'a', 1, day='20200101')
    assert fid > 0
    assert accounts.feedback_summary(7)['total'] == 0
    assert accounts.feedback_list(7) == []


def test_frontend_has_feedback_buttons():
    js = (ROOT / 'agent' / 'static' / 'app.js').read_text(encoding='utf-8')
    assert "fetch('/feedback'" in js
    assert '有帮助' in js and '没帮助' in js
