# -*- coding: utf-8 -*-
"""单 Agent 内同一 step 多工具并发执行的测试。"""
import threading
import time

from agent import agent as agent_mod


def _fake_chat(messages, tools, model):
    # 第一次返回两个工具调用，第二次返回最终答案
    if not any(m.get('role') == 'tool' for m in messages):
        return {
            'choices': [{'message': {
                'content': None,
                'tool_calls': [
                    {'id': 'a', 'function': {'name': 'get_sentiment',
                                             'arguments': '{}'}},
                    {'id': 'b', 'function': {'name': 'get_ranking',
                                             'arguments': '{}'}},
                ],
            }, 'finish_reason': 'tool_calls'}],
            'usage': {'total_tokens': 10},
        }
    return {'choices': [{'message': {'content': '完成'}}],
            'usage': {'total_tokens': 5}}


def test_tool_calls_in_one_step_run_concurrently(monkeypatch):
    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_dispatch(name, args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.15)
        with lock:
            active -= 1
        return {'name': name}

    monkeypatch.setattr(agent_mod, 'dispatch', fake_dispatch)
    monkeypatch.setattr(agent_mod, 'TOOL_CONCURRENCY', 4)
    out = agent_mod.run('测试并发', chat_fn=_fake_chat, model='fake')
    assert out['answer'] == '完成'
    assert [t['tool'] for t in out['trace']] == ['get_sentiment', 'get_ranking']
    assert peak == 2


def test_tool_concurrency_can_be_disabled(monkeypatch):
    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_dispatch(name, args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return {'name': name}

    monkeypatch.setattr(agent_mod, 'dispatch', fake_dispatch)
    monkeypatch.setattr(agent_mod, 'TOOL_CONCURRENCY', 1)
    agent_mod.run('测试串行', chat_fn=_fake_chat, model='fake')
    assert peak == 1
