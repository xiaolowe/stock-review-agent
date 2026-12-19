# -*- coding: utf-8 -*-
"""稳定性汇总的纯函数测试。"""
from eval.stability import _agg, _per_question


def test_agg_reports_range_and_stability():
    out = _agg([{'x': 1}, {'x': 2}], 'x')
    assert out == {'values': [1, 2], 'mean': 1.5,
                   'min': 1, 'max': 2, 'stable': False}
    same = _agg([{'x': 3}, {'x': 3}], 'x')
    assert same['stable'] is True


def test_per_question_marks_flip_tools_and_missing():
    base = {'id': 'q1', 'category': 'sentiment',
            'actual_tools': ['get_sentiment'], 'missing_values': [],
            'passed': True, 'answer': 'a'}
    second = dict(base, passed=False, missing_values=[49.3])
    third = dict(base, actual_tools=['get_summary'], answer='b')
    row = _per_question([[base], [second], [third]])[0]
    assert row['passes'] == 2 and row['n'] == 3
    assert row['missing_values'] == ['49.3']
    assert len(row['tool_sets']) == 2
    assert len(row['answers']) == 3
