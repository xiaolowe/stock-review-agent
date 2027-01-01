# -*- coding: utf-8 -*-
"""单 Agent 循环测试：用假模型验证工具调度、错误处理和步数上限。"""
import json
from pathlib import Path

import pytest

from agent.agent import api_key, run
from agent.tool_specs import ToolError, dispatch

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
pytestmark = pytest.mark.skipif(not HAS_DATA, reason='需要本地 data/ 快照')


def _call(name, args):
    return {'id': 'call_1', 'type': 'function',
            'function': {'name': name,
                         'arguments': json.dumps(args, ensure_ascii=False)}}


def _resp(message, prompt=10, completion=5):
    return {'choices': [{'message': message}],
            'usage': {'prompt_tokens': prompt,
                      'completion_tokens': completion,
                      'total_tokens': prompt + completion}}


def test_loop_executes_tool_and_answers():
    score = dispatch('get_sentiment', {'date': '20261218'})['score']

    def fake(messages, tools, model):
        if any(m['role'] == 'tool' for m in messages):
            return _resp({'role': 'assistant',
                          'content': f'2026-12-18 情绪 {score}，温和。'})
        return _resp({'role': 'assistant', 'content': None,
                      'tool_calls': [_call('get_sentiment',
                                           {'date': '20261218'})]})

    out = run('2026-12-18 情绪多少？', chat_fn=fake)
    assert str(score) in out['answer']
    assert out['steps'] == 2
    assert out['usage']['total_tokens'] == 30
    assert len(out['trace']) == 1
    t = out['trace'][0]
    assert t['tool'] == 'get_sentiment' and t['ok']
    assert t['result']['score'] == score


def test_tool_error_is_returned_to_model():
    def fake(messages, tools, model):
        if any(m['role'] == 'tool' for m in messages):
            err = next(m['content'] for m in messages if m['role'] == 'tool')
            assert '没有' in err
            return _resp({'role': 'assistant', 'content': '该题材没有成员。'})
        return _resp({'role': 'assistant', 'content': None,
                      'tool_calls': [_call('get_members',
                                           {'theme': '不存在的题材',
                                            'date': '20261218'})]})

    out = run('不存在的题材有哪些成员？', chat_fn=fake)
    assert out['trace'][0]['ok'] is False
    assert '没有' in out['trace'][0]['error']
    assert '没有成员' in out['answer']


def test_bad_json_arguments_do_not_crash():
    def fake(messages, tools, model):
        if any(m['role'] == 'tool' for m in messages):
            return _resp({'role': 'assistant', 'content': '参数有误。'})
        return _resp({'role': 'assistant', 'content': None,
                      'tool_calls': [{'id': 'c', 'type': 'function',
                                      'function': {'name': 'get_sentiment',
                                                   'arguments': '{bad'}}]})

    out = run('坏参数', chat_fn=fake)
    assert out['trace'][0]['ok'] is False
    assert 'JSONDecodeError' in out['trace'][0]['error']


def test_max_steps_guard():
    def fake(messages, tools, model):
        if not tools:
            return _resp({'role': 'assistant',
                          'content': '基于已有结果无法回答。'})
        return _resp({'role': 'assistant', 'content': None,
                      'tool_calls': [_call('list_days', {})]})

    out = run('一直调工具', chat_fn=fake, max_steps=2)
    assert out['answer'] == '基于已有结果无法回答。'
    assert out['fallback'] is True
    assert out['steps'] == 3
    assert len(out['trace']) == 2


def test_max_steps_fallback_uses_tool_results():
    score = dispatch('get_sentiment', {'date': '20261218'})['score']

    def fake(messages, tools, model):
        if not tools:
            tool_text = [m['content'] for m in messages
                         if m['role'] == 'tool']
            assert any(str(score) in text for text in tool_text)
            return _resp({'role': 'assistant', 'content': f'{score}，温和。'})
        return _resp({'role': 'assistant', 'content': None,
                      'tool_calls': [_call('get_sentiment',
                                           {'date': '20261218'})]})

    out = run('情绪多少？', chat_fn=fake, max_steps=1)
    assert out['fallback'] is True
    assert str(score) in out['answer']
    assert out['steps'] == 2


def test_dispatch_validates_bounds():
    with pytest.raises(ToolError):
        dispatch('get_ladder', {'date': '20261218', 'top_n': 0})
    with pytest.raises(ToolError):
        dispatch('get_members', {'theme': '机器人', 'window': 99})
    with pytest.raises(ToolError):
        dispatch('no_such_tool', {})


def test_dispatch_accepts_dashed_date():
    out = dispatch('get_sentiment', {'date': '2026-12-18'})
    assert out['date'] == '20261218'
    assert 0 <= out['score'] <= 100


def test_dispatch_series_extremes_stats():
    s = dispatch('get_series', {'metric': 'sentiment',
                                'start': '2026-12-18', 'end': '2026-12-25'})
    assert s['metric'] == 'sentiment' and s['start'] == '20261218'
    e = dispatch('get_extremes', {'metric': 'limit_up_count', 'days': 20,
                                  'n': 2, 'order': 'top'})
    assert e['n'] == 2
    assert e['points'][0]['value'] >= e['points'][1]['value']
    t = dispatch('get_stats', {'metric': 'limit_up_count', 'days': 10})
    assert t['min'] <= t['mean'] <= t['max']
    with pytest.raises(ToolError):
        dispatch('get_series', {'start': '2026-12-25', 'end': '2026-12-18'})
    with pytest.raises(ToolError):
        dispatch('get_stats', {'metric': 'foo'})


def test_dispatch_theme_screen_diff_run_persistence():
    t = dispatch('get_theme_series', {'theme': '机器人', 'days': 10})
    assert t['theme'] == '机器人' and t['n'] == 10
    s = dispatch('get_screen', {'date': '20261225', 'boards_min': 2,
                                'seal_amount_min': 100000000})
    assert s['n'] >= 1
    d = dispatch('get_ranking_diff', {'days': 3})
    assert len(d['days']) == 3
    r = dispatch('get_run_length', {'metric': 'limit_up_count', 'op': '<',
                                    'value': 50, 'end': '20261230'})
    assert r['streak'] >= 1 and r['last_value'] < 50
    p = dispatch('get_persistence', {'days': 20, 'top': 5, 'streak': 2})
    assert p['min_streak'] == 2
    with pytest.raises(ToolError):
        dispatch('get_theme_series', {'theme': '不存在的题材', 'days': 5})


def test_api_key_missing_message(monkeypatch, tmp_path):
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.delenv('DEEPSEEK_KEY', raising=False)
    missing = tmp_path / 'no_key'
    monkeypatch.setenv('DEEPSEEK_KEY_FILE', str(missing))
    with pytest.raises(RuntimeError) as e:
        api_key()
    assert 'DEEPSEEK_API_KEY' in str(e.value)
