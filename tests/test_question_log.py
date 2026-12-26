# -*- coding: utf-8 -*-
"""提问日志与「缺口反推」汇总的测试。"""
import pytest
from fastapi.testclient import TestClient

from agent import accounts, db
from agent.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    monkeypatch.setenv('ADMIN_TOKEN', 'test-admin')
    yield


def _seed():
    accounts.log_usage(None, '今天竞价强不强', 100, False, 12.0,
                       tools='get_ranking', status='ok')
    accounts.log_usage(None, '机器人明天能买吗', 120, False, 20.0,
                       tools='get_summary', status='ok')
    accounts.log_usage(None, '这个为什么涨', 0, False, 0,
                       status='error')
    accounts.log_usage(None, '重复问题', 0, True, 0, status='cached')


def test_log_records_tools_and_status():
    _seed()
    rows = accounts.recent_questions(limit=10)
    assert len(rows) == 4
    assert rows[-1]['question'] == '今天竞价强不强'
    assert rows[-1]['tools'] == 'get_ranking'
    assert {r['status'] for r in rows} == {'ok', 'error', 'cached'}


def test_admin_questions_requires_token():
    _seed()
    assert client.get('/admin/questions').status_code == 401
    r = client.get('/admin/questions', headers={'x-admin-token': 'test-admin'})
    assert r.status_code == 200
    assert len(r.json()['rows']) == 4
    only_err = client.get('/admin/questions', params={'status': 'error'},
                          headers={'x-admin-token': 'test-admin'})
    assert [x['question'] for x in only_err.json()['rows']] == ['这个为什么涨']


def test_question_summary_buckets():
    _seed()
    r = client.get('/admin/questions/summary',
                   headers={'x-admin-token': 'test-admin'})
    assert r.status_code == 200
    d = r.json()
    assert d['total'] == 4
    assert d['by_status'] == {'ok': 2, 'error': 1, 'cached': 1}
    names = {b['name']: b for b in d['gap_buckets']}
    assert names['竞价/盘口']['n'] == 1
    assert names['预测/买卖']['n'] == 1
    assert names['消息/新闻']['n'] == 1
    assert d['top_tools'][0][0] in ('get_ranking', 'get_summary')
