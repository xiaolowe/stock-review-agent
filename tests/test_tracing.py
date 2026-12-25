# -*- coding: utf-8 -*-
"""Trace 用例：验证 span 树、字段和落盘开关。"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.agent import run
from agent.api import app
from agent.tracing import JsonlSpanExporter, init_tracing, reset_tracing

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
pytestmark = pytest.mark.skipif(not HAS_DATA, reason='需要本地 data/ 快照')


def _call(name, args):
    return {'id': 'call_1', 'type': 'function',
            'function': {'name': name,
                         'arguments': json.dumps(args, ensure_ascii=False)}}


def _resp(message, prompt=10, completion=5):
    return {'choices': [{'message': message,
                         'finish_reason': 'tool_calls' if message.get(
                             'tool_calls') else 'stop'}],
            'usage': {'prompt_tokens': prompt,
                      'completion_tokens': completion,
                      'total_tokens': prompt + completion}}


def fake_chat(messages, tools, model):
    if any(m['role'] == 'tool' for m in messages):
        return _resp({'role': 'assistant',
                      'content': '2026-12-18 情绪 49.3，温和。'})
    return _resp({'role': 'assistant', 'content': None,
                  'tool_calls': [_call('get_sentiment',
                                       {'date': '20261218'})]})


def _read(tmp_path):
    rows = []
    for path in tmp_path.glob('spans-*.jsonl'):
        rows += [json.loads(line) for line in path.read_text(
            encoding='utf-8').splitlines() if line]
    return rows


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv('TRACE_ENABLED', '1')
    monkeypatch.delenv('OTEL_EXPORTER_OTLP_ENDPOINT', raising=False)
    reset_tracing()
    init_tracing(exporter=JsonlSpanExporter(tmp_path), force=True)


def test_agent_writes_span_tree(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    try:
        out = run('2026-12-18 情绪多少？', chat_fn=fake_chat)
    finally:
        reset_tracing()

    rows = _read(tmp_path)
    by_name = {}
    for row in rows:
        by_name.setdefault(row['name'], []).append(row)

    assert {'agent.run', 'agent.step', 'llm.chat',
            'tool.get_sentiment'} <= set(by_name)
    root = by_name['agent.run'][0]
    step = by_name['agent.step'][0]
    assert root['trace_id'] == out['trace_id']
    assert root['status'] == 'OK'
    assert root['attributes']['agent.steps'] == 2
    assert root['attributes']['agent.total_tokens'] == 30
    assert root['attributes']['agent.answer'] == out['answer']
    assert step['parent_span_id'] == root['span_id']
    for name in ('llm.chat', 'tool.get_sentiment'):
        assert by_name[name][0]['parent_span_id'] == step['span_id']
    assert all(row['trace_id'] == root['trace_id'] for row in rows)
    tool = by_name['tool.get_sentiment'][0]
    assert tool['status'] == 'OK'
    assert tool['attributes']['tool.ok'] is True
    assert tool['attributes']['tool.result_bytes'] > 0
    assert tool['duration_ms'] >= 0


def test_trace_disabled_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv('TRACE_ENABLED', '0')
    monkeypatch.setenv('TRACE_DIR', str(tmp_path))
    reset_tracing()
    out = run('2026-12-18 情绪多少？', chat_fn=fake_chat)
    reset_tracing()
    assert out['trace_id'] == ''
    assert _read(tmp_path) == []


def test_tool_error_marks_span_error(tmp_path, monkeypatch):
    def failing_chat(messages, tools, model):
        if any(m['role'] == 'tool' for m in messages):
            return _resp({'role': 'assistant', 'content': '该题材没有成员。'})
        return _resp({'role': 'assistant', 'content': None,
                      'tool_calls': [_call('get_members',
                                           {'theme': '不存在的题材',
                                            'date': '20261218'})]})

    _setup(tmp_path, monkeypatch)
    try:
        run('不存在的题材有哪些成员？', chat_fn=failing_chat)
    finally:
        reset_tracing()

    tool = next(r for r in _read(tmp_path)
                if r['name'] == 'tool.get_members')
    assert tool['status'] == 'ERROR'
    assert tool['attributes']['tool.ok'] is False
    assert '没有' in tool['attributes']['tool.error']


def test_api_returns_trace_header(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    try:
        response = TestClient(app).get('/health')
    finally:
        reset_tracing()
    assert response.status_code == 200
    tid = response.headers.get('X-Trace-Id')
    assert tid and len(tid) == 32
    spans = _read(tmp_path)
    assert any(s['name'] == 'http.request' and s['trace_id'] == tid
               for s in spans)
