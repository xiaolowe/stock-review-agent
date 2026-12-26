# -*- coding: utf-8 -*-
"""服务端会话的测试：不需要行情数据。"""
import pytest
from fastapi.testclient import TestClient

from agent import accounts, conversations, db
from agent.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def _fake(answer='回答'):
    def fake(question, max_steps=4, history=None):
        fake.seen.append(history)
        return {'answer': answer, 'steps': 1, 'trace': [], 'usage': {},
                'model': 'fake', 'trace_id': 't'}
    fake.seen = []
    return fake


def test_conversation_created_and_returned(monkeypatch):
    from agent import api as api_module
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    fake = _fake()
    monkeypatch.setattr(api_module, 'agent_run', fake)

    r = client.post('/chat', json={'message': '今天情绪怎么样'})
    assert r.status_code == 200
    cid = r.json()['conversation_id']
    assert len(cid) == 32
    msgs = conversations.list_messages(cid)
    assert [m['role'] for m in msgs] == ['user', 'assistant']
    assert fake.seen[0] == []


def test_second_turn_uses_server_history(monkeypatch):
    from agent import api as api_module
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    fake = _fake()
    monkeypatch.setattr(api_module, 'agent_run', fake)

    first = client.post('/chat', json={'message': '机器人今天几个涨停'}).json()
    cid = first['conversation_id']
    second = client.post('/chat', json={'message': '那它呢', 'conversation_id': cid})
    assert second.status_code == 200
    history = fake.seen[-1]
    assert history and history[0]['content'] == '机器人今天几个涨停'
    assert len(conversations.list_messages(cid)) == 4


def test_get_and_delete_conversation(monkeypatch):
    from agent import api as api_module
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    monkeypatch.setattr(api_module, 'agent_run', _fake())
    cid = client.post('/chat', json={'message': '你好'}).json()['conversation_id']

    r = client.get(f'/conversations/{cid}')
    assert r.status_code == 200 and len(r.json()['messages']) == 2

    assert client.delete(f'/conversations/{cid}').status_code == 200
    assert client.get(f'/conversations/{cid}').status_code == 404


def test_unknown_conversation_gets_new_one(monkeypatch):
    from agent import api as api_module
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    monkeypatch.setattr(api_module, 'agent_run', _fake())
    r = client.post('/chat', json={'message': '你好', 'conversation_id': 'f' * 32})
    assert r.status_code == 200
    assert r.json()['conversation_id'] != 'f' * 32
