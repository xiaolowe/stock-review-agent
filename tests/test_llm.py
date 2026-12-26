# -*- coding: utf-8 -*-
"""模型适配层测试：provider 配置与 OpenAI 兼容请求。"""
import pytest

from agent import llm


class _Resp:
    status_code = 200
    text = ''

    def json(self):
        return {'ok': True}


def test_default_deepseek_config(monkeypatch):
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'k')
    cfg = llm.config()
    assert cfg['provider'] == 'deepseek'
    assert cfg['model'] == 'deepseek-flash'
    assert cfg['base'].startswith('https://api.deepseek.com')


def test_doubao_config(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'doubao')
    monkeypatch.setenv('DOUBAO_BASE_URL', 'https://example.test/v1')
    monkeypatch.setenv('DOUBAO_API_KEY', 'k')
    cfg = llm.config()
    assert cfg['provider'] == 'doubao'
    assert cfg['model'] == 'doubao-lite-32k'
    assert cfg['base'] == 'https://example.test/v1'


def test_doubao_requires_base(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'doubao')
    monkeypatch.delenv('DOUBAO_BASE_URL', raising=False)
    monkeypatch.setenv('DOUBAO_API_KEY', 'k')
    with pytest.raises(RuntimeError) as e:
        llm.config()
    assert 'DOUBAO_BASE_URL' in str(e.value)


def test_model_name_without_key(monkeypatch):
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.delenv('DEEPSEEK_MODEL', raising=False)
    assert llm.model_name() == 'deepseek-flash'


def test_chat_builds_openai_payload(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'deepseek')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'k')
    captured = {}

    def fake_post(url, **kwargs):
        captured['url'] = url
        captured.update(kwargs)
        return _Resp()

    monkeypatch.setattr(llm.httpx, 'post', fake_post)
    out = llm.chat([{'role': 'user', 'content': 'hi'}],
                   [{'type': 'function'}], 'm1')
    assert out == {'ok': True}
    assert captured['url'].endswith('/chat/completions')
    assert captured['json']['model'] == 'm1'
    assert captured['json']['tools']
    assert captured['headers']['Authorization'] == 'Bearer k'
