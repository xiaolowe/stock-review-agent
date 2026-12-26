# -*- coding: utf-8 -*-
"""预生成脚本测试：不调用真实模型，只验证缓存写入与幂等。"""
import pytest

from agent import accounts, db
from agent import precompute as pc


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def test_precompute_caches_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(pc, 'api_key', lambda: 'test')
    monkeypatch.setattr(pc.suggestions, 'build', lambda day='': {
        'latest_day': '20261225', 'questions': ['Q1', 'Q2']})
    calls = []

    def fake(question):
        calls.append(question)
        return {'answer': 'A ' + question, 'steps': 1,
                'trace': [{'step': 1, 'tool': 'get_sentiment', 'ok': True,
                           'latency_ms': 1.0}],
                'usage': {'total_tokens': 10}, 'model': 'fake'}

    monkeypatch.setattr(pc, 'run', fake)
    first = pc.precompute()
    assert first['created'] == ['Q1', 'Q2']
    assert first['tokens'] == 20
    assert accounts.cache_get('Q1', '20261225')['answer'] == 'A Q1'

    second = pc.precompute()
    assert second['created'] == []
    assert second['cached'] == ['Q1', 'Q2']
    assert len(calls) == 2


def test_precompute_requires_key(monkeypatch):
    def boom():
        raise RuntimeError('no key')
    monkeypatch.setattr(pc, 'api_key', boom)
    with pytest.raises(RuntimeError):
        pc.precompute()
