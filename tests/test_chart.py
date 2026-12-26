# -*- coding: utf-8 -*-
"""图表数据点抽取的测试。"""
from agent import chart


def test_line_from_series():
    trace = [{'tool': 'get_series', 'result': {
        'name': '情绪温度', 'unit': '分',
        'points': [{'date': '20261224', 'value': 56.6},
                   {'date': '20261225', 'value': 9.0}]}}]
    out = chart.build(trace)
    assert out['type'] == 'line'
    assert out['title'] == '情绪温度 走势'
    assert out['labels'] == ['12-24', '12-25']
    assert out['values'] == [56.6, 9.0]
    assert out['unit'] == '分'


def test_bar_from_extremes():
    trace = [{'tool': 'get_extremes', 'result': {
        'name': '情绪温度', 'order': 'bottom', 'unit': '分',
        'points': [{'date': '20261222', 'value': 15.5},
                   {'date': '20261225', 'value': 9.0}]}}]
    out = chart.build(trace)
    assert out['type'] == 'bar'
    assert out['title'] == '情绪温度 最低'


def test_bar_from_ranking():
    trace = [{'tool': 'get_ranking', 'result': {
        'themes': [{'theme': '储能 / 新能源', 'count': 5},
                   {'theme': '网络安全 / 数据', 'count': 4}]}}]
    out = chart.build(trace)
    assert out['title'] == '题材涨停家数'
    assert out['values'] == [5.0, 4.0]


def test_no_chart_for_scalar_tools():
    assert chart.build([{'tool': 'get_sentiment', 'result': {'score': 9.0}}]) is None
    assert chart.build([]) is None


def test_single_point_is_not_charted():
    trace = [{'tool': 'get_series', 'result': {
        'points': [{'date': '20261225', 'value': 9.0}]}}]
    assert chart.build(trace) is None
