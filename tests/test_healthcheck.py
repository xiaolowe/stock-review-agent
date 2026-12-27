# -*- coding: utf-8 -*-
"""数据新鲜度检查测试。"""
from agent import healthcheck


def test_evaluate_ok():
    out = healthcheck.evaluate({'latest_day': '20261225', 'lag_days': 2,
                                'files': {'snapshots': True}})
    assert out['status'] == 'ok' and out['source'] == 'stock-agent'


def test_evaluate_stale_and_no_data():
    stale = healthcheck.evaluate({'latest_day': '20261201', 'lag_days': 9,
                                  'files': {}})
    empty = healthcheck.evaluate({'latest_day': '', 'lag_days': None,
                                  'files': {}})
    assert stale['status'] == 'stale'
    assert empty['status'] == 'no_data'


def test_serverchan_form():
    payload = healthcheck.evaluate({'latest_day': '20261201',
                                    'lag_days': 9, 'files': {}})
    form = healthcheck.serverchan_form(payload)
    assert 'stale' in form['title']
    assert '20261201' in form['desp'] and '9' in form['desp']
    test = healthcheck.serverchan_form({'status': 'test'})
    assert '测试' in test['title']
