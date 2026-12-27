# -*- coding: utf-8 -*-
"""P4 实验链路测试（不调用真实模型）。"""
from agent import multi


def test_parse_json_with_fence():
    assert multi.parse_json('```json\n{"ok": true}\n```') == {'ok': True}
    assert multi.parse_json('not json') is None


def test_evidence_text_skips_errors_and_truncates():
    trace = [
        {'tool': 'a', 'ok': True, 'args': {}, 'result': {'x': 1}},
        {'tool': 'b', 'ok': False, 'args': {}, 'result': None},
    ]
    text = multi.evidence_text(trace)
    assert '[a]' in text and '[b]' not in text
    assert len(multi.evidence_text(trace, per_item=5, total=5)) <= 5


def _fake_run(*args, **kwargs):
    return {
        'answer': '原回答', 'steps': 1, 'trace_id': 't',
        'trace': [{'tool': 'get_sentiment', 'ok': True,
                   'args': {'date': '20261225'},
                   'result': {'score': 9.0}}],
        'usage': {'prompt_tokens': 10, 'completion_tokens': 5,
                  'total_tokens': 15},
    }


def test_run_multi_revises(monkeypatch):
    monkeypatch.setattr(multi, 'run_single', _fake_run)

    def chat_fn(messages, tools, model):
        assert tools is None
        system = messages[0]['content']
        if '规划器' in system:
            return {'choices': [{'message': {'content': '先查情绪'}}],
                    'usage': {'prompt_tokens': 2, 'completion_tokens': 1,
                              'total_tokens': 3}}
        return {'choices': [{'message': {'content':
                '{"ok": false, "issues": ["数字错误"], "answer": "修订回答"}'}}],
                'usage': {'prompt_tokens': 3, 'completion_tokens': 2,
                          'total_tokens': 5}}

    out = multi.run('今天情绪怎么样', model='fake', chat_fn=chat_fn)
    assert out['answer'] == '修订回答'
    assert out['usage']['total_tokens'] == 23
    assert out['multi']['verifier']['revised'] is True
    assert out['multi']['plan'] == '先查情绪'


def test_run_multi_falls_back_on_bad_verifier(monkeypatch):
    monkeypatch.setattr(multi, 'run_single', _fake_run)

    def chat_fn(messages, tools, model):
        if '规划器' in messages[0]['content']:
            return {'choices': [{'message': {'content': ''}}], 'usage': {}}
        return {'choices': [{'message': {'content': '不是 JSON'}}],
                'usage': {}}

    out = multi.run('今天情绪怎么样', model='fake', chat_fn=chat_fn)
    assert out['answer'] == '原回答'
    assert out['multi']['verifier']['revised'] is False
    assert out['multi']['verifier']['error']
