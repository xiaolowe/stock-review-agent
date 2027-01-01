# -*- coding: utf-8 -*-
"""聊天页与 /chat 端点的测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import accounts, db
from agent import api as api_module
from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def test_root_serves_chat_page():
    r = client.get('/')
    assert r.status_code == 200
    assert 'text/html' in r.headers['content-type']
    assert 'A股复盘助手' in r.text
    assert '/static/app.js' in r.text


def test_chat_rejects_empty_message():
    r = client.post('/chat', json={'message': ''})
    assert r.status_code == 422


def test_chat_requires_api_key(monkeypatch, tmp_path):
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.delenv('DEEPSEEK_KEY', raising=False)
    monkeypatch.setenv('DEEPSEEK_KEY_FILE', str(tmp_path / 'none'))
    r = client.post('/chat', json={'message': '今天情绪怎么样'})
    assert r.status_code == 503
    assert 'DeepSeek' in r.json()['detail']


def test_chat_with_fake_agent(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')

    def fake(question, max_steps=4, history=None):
        assert question == '今天情绪怎么样'
        return {
            'answer': '测试回答',
            'steps': 2,
            'trace': [{'step': 1, 'tool': 'get_sentiment', 'ok': True,
                       'latency_ms': 12.3, 'result': {'score': 1}}],
            'usage': {'prompt_tokens': 20, 'completion_tokens': 10,
                      'total_tokens': 30},
            'model': 'fake',
            'trace_id': 'trace123',
        }

    monkeypatch.setattr(api_module, 'agent_run', fake)
    r = client.post('/chat', json={'message': '今天情绪怎么样'})
    assert r.status_code == 200
    d = r.json()
    assert d['answer'] == '测试回答'
    assert d['steps'] == [{'step': 1, 'tool': 'get_sentiment', 'ok': True,
                           'latency_ms': 12.3, 'error': None}]
    assert d['usage']['total_tokens'] == 30
    assert d['trace_id'] == 'trace123'
    assert d['fallback'] is False


@pytest.mark.skipif(not HAS_DATA, reason='需要本地 data/ 快照')
def test_chat_suggestions():
    r = client.get('/chat/suggestions')
    assert r.status_code == 200
    d = r.json()
    assert len(d['latest_day']) == 8
    assert 3 <= len(d['questions']) <= 6
    assert all(isinstance(q, str) and q for q in d['questions'])


def test_anonymous_ip_quota(monkeypatch):
    monkeypatch.setattr(api_module, 'IP_DAILY', 1)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-key')
    monkeypatch.setattr(api_module, 'agent_run', lambda *a, **k: {
        'answer': 'ok', 'trace': [], 'usage': {}, 'fallback': False})

    assert client.post('/chat', json={'message': '今天情绪怎么样'}).status_code == 200
    r = client.post('/chat', json={'message': '今天涨停多少家'})
    assert r.status_code == 429


def test_chat_followup_passes_history(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    seen = {}

    def fake(question, max_steps=4, history=None):
        seen['question'] = question
        seen['history'] = history
        return {'answer': '追问回答', 'steps': 1, 'trace': [], 'usage': {},
                'model': 'fake', 'trace_id': 't'}

    monkeypatch.setattr(api_module, 'agent_run', fake)
    history = [{'role': 'user', 'content': '机器人今天几个涨停'},
               {'role': 'assistant', 'content': '机器人 2 家'}]
    r = client.post('/chat', json={'message': '那它昨天呢', 'history': history})
    assert r.status_code == 200
    assert seen['question'] == '那它昨天呢'
    assert seen['history'] == history


def test_cache_key_separates_history():
    plain = accounts.cache_key('那它呢', '20261225')
    follow = accounts.cache_key('那它呢', '20261225',
                                [{'role': 'user', 'content': '机器人'}])
    assert plain != follow


def test_chat_rejects_bad_history_role():
    r = client.post('/chat', json={'message': '追问',
                                   'history': [{'role': 'system', 'content': 'x'}]})
    assert r.status_code == 422


def test_chat_returns_chart_for_series(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')

    def fake(question, max_steps=4, history=None):
        return {'answer': '走势见上图', 'steps': 1,
                'trace': [{'step': 1, 'tool': 'get_series', 'ok': True,
                           'latency_ms': 3.0,
                           'result': {'name': '情绪温度', 'unit': '分',
                                      'points': [{'date': '20261224', 'value': 56.6},
                                                 {'date': '20261225', 'value': 9.0}]}}],
                'usage': {}, 'model': 'fake', 'trace_id': 't'}

    monkeypatch.setattr(api_module, 'agent_run', fake)
    r = client.post('/chat', json={'message': '情绪走势图'})
    assert r.status_code == 200
    chart = r.json()['chart']
    assert chart['type'] == 'line'
    assert chart['labels'] == ['12-24', '12-25']


def test_chat_accepts_long_history(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    monkeypatch.setattr(api_module, 'agent_run', lambda *a, **k: {
        'answer': 'ok', 'steps': 1, 'trace': [], 'usage': {},
        'model': 'fake', 'trace_id': 't'})

    long_answer = '情绪温度走势：' + '很长的回答' * 500  # 约 2500 字
    r = client.post('/chat', json={
        'message': '那它呢',
        'history': [{'role': 'user', 'content': '前面问题'},
                    {'role': 'assistant', 'content': long_answer}]})
    assert r.status_code == 200


def test_chat_rejects_oversized_turn():
    r = client.post('/chat', json={
        'message': '问题',
        'history': [{'role': 'assistant', 'content': 'x' * 9000}]})
    assert r.status_code == 422


def test_standalone_question_ignores_history(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    monkeypatch.setattr(api_module, 'agent_run', lambda *a, **k: {
        'answer': '题材排名', 'steps': 1, 'trace': [], 'usage': {},
        'model': 'fake', 'trace_id': 't'})

    h1 = [{'role': 'user', 'content': '前面问过别的'},
          {'role': 'assistant', 'content': '别的回答'}]
    h2 = [{'role': 'user', 'content': '又一次不同的上下文'},
          {'role': 'assistant', 'content': '另一个回答'}]
    q = '2026-12-25 涨停最多的题材是哪个？'
    r1 = client.post('/chat', json={'message': q, 'history': h1})
    r2 = client.post('/chat', json={'message': q, 'history': h2})
    assert r1.status_code == 200 and r1.json()['cached'] is False
    assert r2.status_code == 200 and r2.json()['cached'] is True


def test_followup_keeps_history_in_cache_key():
    from agent import accounts
    history = [{'role': 'user', 'content': '机器人今天几个涨停'}]
    assert accounts.cache_history('那它呢', history) == history
    assert accounts.cache_history('2026-12-25 涨停最多的题材是哪个？', history) == []


def test_short_standalone_question_is_cacheable():
    from agent import accounts
    history = [{'role': 'user', 'content': '机器人今天几个涨停'}]
    assert accounts.cache_history('你是谁', history) == []
    assert accounts.cache_history('涨停几家', history) == []
    assert accounts.cache_history('那它呢', history) == history
    assert accounts.cache_history('还有呢', history) == history


def test_ip_allowlist_skips_quota(monkeypatch):
    monkeypatch.setattr(api_module, 'IP_DAILY', 1)
    monkeypatch.setattr(api_module, 'IP_ALLOW', {'testclient'})
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    monkeypatch.setattr(api_module, 'agent_run', lambda *a, **k: {
        'answer': 'ok', 'steps': 1, 'trace': [], 'usage': {},
        'model': 'fake', 'trace_id': 't'})
    for _ in range(3):
        r = client.post('/chat', json={'message': '白名单问题' + str(_)})
        assert r.status_code == 200


def test_history_drawer_wired():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / 'agent' / 'static'
    html = (root / 'index.html').read_text(encoding='utf-8')
    js = (root / 'app.js').read_text(encoding='utf-8')
    assert 'historyBtn' in html and 'historyMask' in html
    assert 'historyList' in html
    assert 'review_history_v1' in js and 'openConversation' in js
    assert 'rememberConversation' in js
    css = (root / 'style.css').read_text(encoding='utf-8')
    assert '.history-mask[hidden]' in css


def test_feature_guide_wired():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / 'agent' / 'static'
    html = (root / 'index.html').read_text(encoding='utf-8')
    js = (root / 'app.js').read_text(encoding='utf-8')
    css = (root / 'style.css').read_text(encoding='utf-8')
    assert 'featuresBtn' in html and 'featureMask' in html
    assert '这个 Agent 能做什么' in html
    assert 'data-feature-q=' in html
    assert 'openFeatures' in js and 'data-feature-q' in js
    assert '.feature-grid' in css and '.feature-mask[hidden]' in css


def test_mobile_layout_css():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / 'agent' / 'static'
    css = (root / 'style.css').read_text(encoding='utf-8')
    html = (root / 'index.html').read_text(encoding='utf-8')
    assert '@media (max-width: 640px)' in css
    assert 'flex-wrap: nowrap' in css
    assert '.top-actions { width: 100%' in css
    assert html.index('latestDay') < html.index('top-actions')
    assert 'Enter 发送' not in html
