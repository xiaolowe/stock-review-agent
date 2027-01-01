# -*- coding: utf-8 -*-
"""保留期清理与健康检查的测试（不依赖行情数据）。"""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from agent import accounts, conversations, db, maintenance
from agent.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def _old_day(days=40):
    return (date.today() - timedelta(days=days)).strftime('%Y%m%d')


def test_prune_removes_old_rows():
    old = _old_day()
    conn = db.connect()
    db.execute(conn, 'INSERT INTO usage(user_id, day, question, tokens, cached, '
                     'latency_ms, created_at) VALUES(NULL, ?, ?, 0, 0, 0, ?)',
               (old, '旧问题', f'{old} 10:00:00'))
    db.execute(conn, 'INSERT INTO cache(`key`, day, answer, created_at) '
                     'VALUES(?, ?, ?, ?)', ('k1', old, '旧回答', 'x'))
    conn.commit()
    conn.close()

    accounts.log_usage(None, '新问题')
    old_cid = conversations.create()
    conversations.append(old_cid, 'user', '旧会话')
    new_cid = conversations.create()
    conversations.append(new_cid, 'user', '新会话')
    conn = db.connect()
    db.execute(conn, 'UPDATE conversations SET updated_at=? WHERE id=?',
               (f'{old[:4]}-{old[4:6]}-{old[6:]} 00:00:00', old_cid))
    conn.commit()
    conn.close()

    out = maintenance.prune(days=30)
    assert out['usage'] == 1 and out['cache'] == 1
    assert out['conversations'] == 1
    assert conversations.exists(old_cid) is False
    assert conversations.exists(new_cid) is True
    assert [m['content'] for m in conversations.list_messages(new_cid)] == ['新会话']


def test_prune_dry_run_keeps_rows():
    old = _old_day()
    accounts.log_usage(None, 'x')
    conn = db.connect()
    db.execute(conn, 'UPDATE usage SET day=?', (old,))
    conn.commit()
    conn.close()
    out = maintenance.prune(days=30, dry_run=True)
    assert out['usage'] == 1
    assert len(accounts.recent_questions(day=old)) == 1


def test_health_reports_freshness(monkeypatch):
    from agent import tools
    monkeypatch.setattr(tools, 'data_health', lambda: {
        'latest_day': '20261225', 'lag_days': 1,
        'files': {'snapshots': True, 'sentiment': True}})
    r = client.get('/health')
    assert r.status_code == 200
    d = r.json()
    assert d['status'] == 'ok' and d['latest_day'] == '20261225'

    monkeypatch.setattr(tools, 'data_health', lambda: {
        'latest_day': '20261201', 'lag_days': 20, 'files': {}})
    assert client.get('/health').json()['status'] == 'stale'

    monkeypatch.setattr(tools, 'data_health', lambda: {
        'latest_day': '', 'lag_days': None, 'files': {}})
    assert client.get('/health').json()['status'] == 'no_data'


def test_prune_trace_files(tmp_path):
    old = _old_day(40)
    new = _old_day(2)
    f_old = tmp_path / f'spans-{old}.jsonl'
    f_new = tmp_path / f'spans-{new}.jsonl'
    f_old.write_text('0123456789', encoding='utf-8')
    f_new.write_text('new', encoding='utf-8')

    out = maintenance.prune(days=30, trace_days=30, trace_dir=tmp_path)
    assert out['traces'] == {'files': 1, 'bytes': 10}
    assert f_old.exists() is False
    assert f_new.exists() is True

    f_old.write_text('old', encoding='utf-8')
    out = maintenance.prune(days=30, trace_days=30, dry_run=True,
                            trace_dir=tmp_path)
    assert out['traces']['files'] == 1
    assert f_old.exists() is True
