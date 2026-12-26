# -*- coding: utf-8 -*-
"""流式 Agent 与 /chat/stream 的测试。"""
import json

import pytest
from fastapi.testclient import TestClient

from agent import agent as agent_module
from agent import api as api_module
from agent import db
from agent.agent import run_stream
from agent.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def _chunks(contents):
    return [{'choices': [{'delta': {'content': c}}]} for c in contents]


def test_run_stream_content_only():
    def fake(messages, tools, model):
        yield from _chunks(['情绪温度', ' 9.0', ' 分'])

    events = list(run_stream('今天情绪怎么样', stream_fn=fake))
    assert [e['text'] for e in events if e['type'] == 'delta'] == ['情绪温度', ' 9.0', ' 分']
    done = events[-1]
    assert done['type'] == 'done'
    assert done['answer'] == '情绪温度 9.0 分'
    assert done['fallback'] is False


def test_run_stream_tool_then_answer(monkeypatch):
    monkeypatch.setattr(agent_module, 'dispatch',
                        lambda name, args: {'score': 9.0})
    calls = {'n': 0}

    def fake(messages, tools, model):
        calls['n'] += 1
        if calls['n'] == 1:
            yield {'choices': [{'delta': {'tool_calls': [{
                'index': 0, 'id': 'c1',
                'function': {'name': 'get_sentiment',
                             'arguments': '{"date": "20261225"}'}}]}}]}
        else:
            yield from _chunks(['9.0', ' 分'])

    events = list(run_stream('今天情绪', max_steps=2, stream_fn=fake))
    steps = [e for e in events if e['type'] == 'step']
    assert steps and steps[0]['tool'] == 'get_sentiment' and steps[0]['ok']
    done = events[-1]
    assert done['answer'] == '9.0 分'
    assert [t['tool'] for t in done['trace']] == ['get_sentiment']


def _sse_events(text):
    return [json.loads(line[6:]) for line in text.splitlines()
            if line.startswith('data: ')]


def test_chat_stream_endpoint(monkeypatch):
    monkeypatch.setattr(api_module, 'REQUIRE_AUTH', False)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')

    def fake_stream(question, max_steps=4, history=None):
        yield {'type': 'delta', 'text': '你好'}
        yield {'type': 'step', 'step': 1, 'tool': 'get_series', 'ok': True,
               'latency_ms': 1.0, 'error': None}
        yield {'type': 'done', 'answer': '你好', 'trace': [{
            'tool': 'get_series', 'result': {'name': '情绪温度', 'unit': '分',
                                             'points': [
                                                 {'date': '20261224', 'value': 56.6},
                                                 {'date': '20261225', 'value': 9.0}]}}],
            'usage': {'total_tokens': 12}, 'steps': 1, 'model': 'fake',
            'trace_id': 't1', 'fallback': False}

    monkeypatch.setattr(api_module, 'agent_run_stream', fake_stream)
    r = client.post('/chat/stream', json={'message': '流式测试问题'})
    assert r.status_code == 200
    assert r.headers['content-type'].startswith('text/event-stream')
    events = _sse_events(r.text)
    assert events[0] == {'type': 'delta', 'text': '你好'}
    assert events[-1]['type'] == 'done'
    assert events[-1]['chart']['labels'] == ['12-24', '12-25']
    assert events[-1]['usage']['total_tokens'] == 12


def test_chat_stream_reports_quota_exhausted(monkeypatch):
    monkeypatch.setattr(api_module, 'REQUIRE_AUTH', False)
    monkeypatch.setattr(api_module, '_ip_quota',
                        lambda request: (_ for _ in ()).throw(
                            api_module.HTTPException(status_code=429,
                                                     detail='今日提问次数已达上限')))
    r = client.post('/chat/stream', json={'message': '流式额度测试'})
    events = _sse_events(r.text)
    assert events[0]['type'] == 'error'
    assert '上限' in events[0]['detail']
