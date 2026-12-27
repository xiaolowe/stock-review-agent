# -*- coding: utf-8 -*-
"""并行 Data + News 实验链路测试（不调用真实模型）。"""
from agent import parallel


def test_parallel_merges_and_sums_usage(monkeypatch):
    def fake_run(question, model=None, max_steps=4, chat_fn=None,
                 system_prompt=None, history=None, tools=None):
        role = 'data' if 'Data Agent' in (system_prompt or '') else 'news'
        tool = 'get_week_review' if role == 'data' else 'get_theme_news'
        return {
            'answer': f'{role} 草稿', 'steps': 1, 'trace_id': role,
            'trace': [{'tool': tool, 'ok': True, 'args': {},
                       'result': {'role': role}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 2,
                      'total_tokens': 12},
        }

    def chat_fn(messages, tools, model):
        assert tools is None
        return {'choices': [{'message': {'content': '合并回答'}}],
                'usage': {'prompt_tokens': 5, 'completion_tokens': 3,
                          'total_tokens': 8}}

    monkeypatch.setattr(parallel, 'run_single', fake_run)
    out = parallel.run('机器人这周怎么样，有什么消息？', model='fake',
                       chat_fn=chat_fn)
    assert out['answer'] == '合并回答'
    assert out['usage']['total_tokens'] == 32
    assert out['parallel']['data']['tools'] == ['get_week_review']
    assert out['parallel']['news']['tools'] == ['get_theme_news']
    assert {t['role'] for t in out['trace']} == {'data', 'news'}
    assert out['parallel']['role_steps'] == 3


def test_parallel_falls_back_when_role_fails(monkeypatch):
    def fake_run(question, **kwargs):
        if 'Data Agent' in (kwargs.get('system_prompt') or ''):
            raise RuntimeError('data down')
        return {'answer': 'news 草稿', 'steps': 1, 'trace_id': 'n',
                'trace': [{'tool': 'get_theme_news', 'ok': True,
                           'args': {}, 'result': {}}],
                'usage': {'total_tokens': 5}}

    def chat_fn(messages, tools, model):
        return {'choices': [{'message': {'content': '合并回答'}}],
                'usage': {'total_tokens': 3}}

    monkeypatch.setattr(parallel, 'run_single', fake_run)
    out = parallel.run('问题', model='fake', chat_fn=chat_fn)
    assert out['answer'] == '合并回答'
    assert out['parallel']['data']['error']
    assert out['parallel']['news']['answer'] == 'news 草稿'
