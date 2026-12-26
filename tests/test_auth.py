# -*- coding: utf-8 -*-
"""登录、兑换码、额度与缓存测试（不依赖本地行情数据和抖音网络）。"""
import pytest
from fastapi.testclient import TestClient

from agent import accounts, db
from agent import api as api_module
from agent.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def _login(monkeypatch, openid='openid-test'):
    monkeypatch.setattr(api_module, '_douyin_openid', lambda code: openid)
    r = client.post('/auth/douyin', json={'code': 'code-1'})
    assert r.status_code == 200
    return r.json()['token']


def _fake_agent(answer='测试回答', tokens=30):
    def fake(question, max_steps=4, history=None):
        fake.calls += 1
        return {
            'answer': answer,
            'steps': 2,
            'trace': [{'step': 1, 'tool': 'get_sentiment', 'ok': True,
                       'latency_ms': 5.0, 'result': {}}],
            'usage': {'total_tokens': tokens},
            'model': 'fake',
            'trace_id': 'trace-' + str(fake.calls),
        }
    fake.calls = 0
    return fake


def test_login_and_me(monkeypatch):
    token = _login(monkeypatch)
    r = client.get('/auth/me',
                   headers={'Authorization': f'Bearer {token}'})
    assert r.status_code == 200
    d = r.json()
    assert d['user']['openid'] == 'openid-test'
    assert d['user']['member'] is False
    assert d['quota']['limit'] == accounts.FREE_DAILY
    assert d['quota']['used'] == 0


def test_login_without_secret_503(monkeypatch):
    def boom(_code):
        raise RuntimeError('未配置抖音 AppSecret')
    monkeypatch.setattr(api_module, '_douyin_openid', boom)
    r = client.post('/auth/douyin', json={'code': 'code-1'})
    assert r.status_code == 503
    assert 'AppSecret' in r.json()['detail']


def test_redeem_membership(monkeypatch):
    token = _login(monkeypatch)
    code = accounts.create_codes(1, 30, 'test')[0]
    r = client.post('/auth/redeem', json={'code': code},
                    headers={'Authorization': f'Bearer {token}'})
    assert r.status_code == 200
    d = r.json()
    assert d['member'] is True
    assert d['membership_until'] > ''
    assert d['quota']['limit'] == accounts.MEMBER_DAILY
    again = client.post('/auth/redeem', json={'code': code},
                        headers={'Authorization': f'Bearer {token}'})
    assert again.status_code == 400
    assert '已被使用' in again.json()['detail']


def test_quota_and_cache(monkeypatch):
    monkeypatch.setattr(accounts, 'FREE_DAILY', 2)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    fake = _fake_agent()
    monkeypatch.setattr(api_module, 'agent_run', fake)
    token = _login(monkeypatch)
    headers = {'Authorization': f'Bearer {token}'}

    r1 = client.post('/chat', json={'message': '问题一'}, headers=headers)
    assert r1.status_code == 200 and r1.json()['cached'] is False
    assert r1.json()['quota']['used'] == 1

    r2 = client.post('/chat', json={'message': '问题二'}, headers=headers)
    assert r2.status_code == 200 and r2.json()['quota']['used'] == 2

    r3 = client.post('/chat', json={'message': '问题三'}, headers=headers)
    assert r3.status_code == 429

    repeat = client.post('/chat', json={'message': '问题一'}, headers=headers)
    assert repeat.status_code == 200
    assert repeat.json()['cached'] is True
    assert fake.calls == 2


def test_chat_requires_auth_when_enabled(monkeypatch):
    monkeypatch.setattr(api_module, 'REQUIRE_AUTH', True)
    r = client.post('/chat', json={'message': '今天情绪怎么样'})
    assert r.status_code == 401


def test_chat_anonymous_allowed_by_default(monkeypatch):
    monkeypatch.setattr(api_module, 'REQUIRE_AUTH', False)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test')
    monkeypatch.setattr(api_module, 'agent_run', _fake_agent())
    r = client.post('/chat', json={'message': '匿名问题'})
    assert r.status_code == 200
    assert r.json()['quota'] is None


def test_ip_quota_persists(monkeypatch):
    accounts.ip_take('20261226', '1.2.3.4', 2)
    accounts.ip_take('20261226', '1.2.3.4', 2)
    with pytest.raises(ValueError):
        accounts.ip_take('20261226', '1.2.3.4', 2)
    # 换一天重新计数
    accounts.ip_take('20261227', '1.2.3.4', 2)
