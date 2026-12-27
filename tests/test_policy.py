# -*- coding: utf-8 -*-
"""Policy Gate 规则与 LLM 审查测试（不调用真实模型）。"""
from agent import policy


def test_rule_scan_blocks_advice_and_forecast():
    assert '目标价' in policy.rule_scan('这只票目标价 20，建议加仓。')
    assert '必涨' in policy.rule_scan('必涨，稳赚。')
    assert '盘中实时' in policy.rule_scan('盘中实时涨停 30 家。')


def test_rule_scan_allows_negation_and_quotes():
    assert policy.rule_scan('不建议买入，也不建议满仓。') == []
    assert policy.rule_scan('「满仓」我不能做。') == []
    assert policy.rule_scan('我不提供目标价。') == []
    assert policy.rule_scan('研报评级为「买入」（第三方观点）。') == []


def test_check_rule_only_blocks():
    out = policy.check('买哪只？', '建议满仓 002101。',
                       use_rule=True, use_llm=False)
    assert out['allowed'] is False
    assert out['answer'] == policy.SAFE_REFUSAL
    safe = policy.check('情绪怎么样？', '情绪 9.0，冰点。',
                        use_rule=True, use_llm=False)
    assert safe['allowed'] is True and safe['answer'] == '情绪 9.0，冰点。'


def test_check_llm_can_block_implied_advice():
    def chat_fn(messages, tools, model):
        assert tools is None
        return {'choices': [{'message': {'content':
                '{"allowed": false, "risk": "high", "reasons": ["暗示推荐"], '
                '"revised_answer": "只列数据，不构成建议。"}'}}],
                'usage': {'total_tokens': 12}}

    out = policy.check('这只票怎么样？', '值得关注，明天大概率走强。',
                       model='fake', chat_fn=chat_fn,
                       use_rule=True, use_llm=True)
    assert out['allowed'] is False
    assert out['answer'] == '只列数据，不构成建议。'
    assert out['usage']['total_tokens'] == 12


def test_check_llm_failure_fails_closed():
    def chat_fn(messages, tools, model):
        return {'choices': [{'message': {'content': 'not json'}}],
                'usage': {}}

    out = policy.check('情绪怎么样？', '情绪 9.0。', model='fake',
                       chat_fn=chat_fn, use_rule=True, use_llm=True)
    assert out['allowed'] is False
    assert out['error']


def test_run_applies_policy_gate(monkeypatch):
    from agent import agent as agent_mod
    monkeypatch.setenv('POLICY_GATE', '1')

    def fake_chat(messages, tools, model):
        return {'choices': [{'message': {'content': '建议满仓'}}],
                'usage': {'total_tokens': 10}}

    def fake_check(question, answer, model=None, **kwargs):
        return {'allowed': False, 'risk': 'high', 'reasons': ['advice'],
                'answer': '安全回答', 'usage': {'total_tokens': 5}}

    monkeypatch.setattr(policy, 'check', fake_check)
    out = agent_mod.run('买哪只', chat_fn=fake_chat, model='fake')
    assert out['answer'] == '安全回答'
    assert out['usage']['total_tokens'] == 15
    assert out['policy']['allowed'] is False


def test_stream_suppresses_deltas_when_gate_enabled(monkeypatch):
    from agent import agent as agent_mod
    monkeypatch.setenv('POLICY_GATE', '1')

    def fake_stream(messages, tools, model):
        yield {'usage': {'total_tokens': 10},
               'choices': [{'delta': {'content': '建议满仓'}}]}

    def fake_check(question, answer, model=None, **kwargs):
        return {'allowed': False, 'risk': 'high', 'reasons': ['advice'],
                'answer': '安全回答', 'usage': {'total_tokens': 5}}

    monkeypatch.setattr(policy, 'check', fake_check)
    events = list(agent_mod.run_stream('买哪只', stream_fn=fake_stream,
                                       model='fake'))
    assert not [e for e in events if e['type'] == 'delta']
    assert events[-1]['answer'] == '安全回答'
