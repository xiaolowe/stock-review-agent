# -*- coding: utf-8 -*-
"""部署 profile 的测试：工具裁剪、提示词补充、trace 与缓存默认值。"""
import pytest

from agent import profile, prompts, tool_specs
from agent.tool_specs import ToolError, dispatch


def test_default_profile_is_self(monkeypatch):
    monkeypatch.delenv('PROFILE', raising=False)
    assert profile.current_name() == 'self'
    assert profile.current().is_self is True


def test_unknown_profile_fails_closed(monkeypatch):
    monkeypatch.setenv('PROFILE', 'usr')
    with pytest.raises(ValueError):
        profile.current_name()


def test_user_profile_drops_live_tools(monkeypatch):
    monkeypatch.setattr(profile, 'LIVE_TOOLS', {'get_knowledge'})
    self_names = {t['function']['name']
                  for t in tool_specs.tools_for('self')}
    user_names = {t['function']['name']
                  for t in tool_specs.tools_for('user')}
    assert 'get_knowledge' in self_names
    assert 'get_knowledge' not in user_names
    assert user_names == self_names - {'get_knowledge'}


def test_dispatch_blocks_live_tool_for_user(monkeypatch):
    monkeypatch.setattr(profile, 'LIVE_TOOLS', {'get_knowledge'})
    monkeypatch.setenv('PROFILE', 'user')
    with pytest.raises(ToolError):
        dispatch('get_knowledge', {'query': '情绪'})
    monkeypatch.setenv('PROFILE', 'self')
    out = dispatch('get_knowledge', {'query': '情绪'})
    assert out['hits']


def test_prompt_has_profile_suffix():
    base = prompts.SYSTEM_PROMPT
    self_prompt = prompts.system_prompt('self')
    user_prompt = prompts.system_prompt('user')
    assert self_prompt.startswith(base) and user_prompt.startswith(base)
    assert '自用版补充' in self_prompt
    assert '用户版补充' in user_prompt
    assert '不预测涨跌' in user_prompt
    assert 'AI 生成' in user_prompt
    assert '用户版补充' not in self_prompt


def test_trace_default_by_profile(monkeypatch):
    monkeypatch.delenv('SHOW_TRACE', raising=False)
    assert profile.trace_visible('self') is True
    assert profile.trace_visible('user') is False
    monkeypatch.setenv('SHOW_TRACE', '0')
    assert profile.trace_visible('self') is False
    monkeypatch.setenv('SHOW_TRACE', '1')
    assert profile.trace_visible('user') is True


def test_cache_ttl_default_and_override(monkeypatch):
    monkeypatch.delenv('TOOLS_CACHE_TTL', raising=False)
    assert profile.tools_cache_ttl('self') == 300
    assert profile.tools_cache_ttl('user') == 3600
    monkeypatch.setenv('TOOLS_CACHE_TTL', '42')
    assert profile.tools_cache_ttl('self') == 42


def test_answer_cache_key_carries_profile():
    from agent import accounts
    assert accounts.CACHE_VERSION.endswith(profile.current_name())


def test_policy_gate_flag(monkeypatch):
    monkeypatch.delenv('POLICY_GATE', raising=False)
    assert profile.policy_gate_enabled() is False
    monkeypatch.setenv('POLICY_GATE', '1')
    assert profile.policy_gate_enabled() is True
