# -*- coding: utf-8 -*-
"""trace 查询接口的测试。"""
import json

import pytest
from fastapi.testclient import TestClient

from agent.api import app

client = TestClient(app)


def _row(trace_id, span_id, parent, name, status='OK', start=1):
    return json.dumps({'trace_id': trace_id, 'span_id': span_id,
                       'parent_span_id': parent, 'name': name,
                       'duration_ms': 12.5, 'status': status,
                       'start_unix_nano': start,
                       'attributes': {'tool.error': 'boom'}}) + '\n'


def test_trace_lookup(monkeypatch, tmp_path):
    tid = 'a' * 32
    (tmp_path / 'spans-20261226.jsonl').write_text(
        _row(tid, 'root', '', 'agent.run', start=1)
        + _row(tid, 'tool1', 'root', 'tool.get_x', status='ERROR', start=2))
    monkeypatch.setenv('TRACE_DIR', str(tmp_path))

    r = client.get(f'/trace/{tid}')
    assert r.status_code == 200
    d = r.json()
    assert [s['name'] for s in d['spans']] == ['agent.run', 'tool.get_x']
    assert d['spans'][1]['status'] == 'ERROR'
    assert d['spans'][1]['attributes']['tool.error'] == 'boom'


def test_trace_bad_id(monkeypatch, tmp_path):
    monkeypatch.setenv('TRACE_DIR', str(tmp_path))
    assert client.get('/trace/nothex').status_code == 400
    assert client.get('/trace/' + 'b' * 32).status_code == 404


def test_trace_hidden_when_disabled(monkeypatch, tmp_path):
    from agent import api as api_module
    monkeypatch.setenv('TRACE_DIR', str(tmp_path))
    monkeypatch.setattr(api_module, 'SHOW_TRACE', False)
    assert client.get('/trace/' + 'a' * 32).status_code == 404
