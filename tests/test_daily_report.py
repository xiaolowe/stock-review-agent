# -*- coding: utf-8 -*-
"""每日复盘报告的测试（不依赖行情数据）。"""
import pytest
from fastapi.testclient import TestClient

from agent import accounts, db, daily_report
from agent.api import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def test_report_template_asks_for_theme_news():
    q = daily_report.question_for('20261225')
    assert 'get_theme_news' in q
    assert 'get_market_news' in q
    assert '原文链接' in q
    assert '不要写成涨跌原因' in q


def test_generate_caches_and_get(monkeypatch):
    monkeypatch.setattr(daily_report, 'api_key', lambda: 'test')
    calls = {'n': 0}

    def fake_run(question, max_steps=4, **kwargs):
        calls['n'] += 1
        return {'answer': '## 复盘\n今天情绪 9.0，冰点。', 'trace': [],
                'usage': {'total_tokens': 100}, 'model': 'fake'}

    monkeypatch.setattr(daily_report, 'run', fake_run)
    first = daily_report.generate('20261225')
    assert first['cached'] is False and calls['n'] == 1
    second = daily_report.generate('20261225')
    assert second['cached'] is True and calls['n'] == 1
    assert second['answer'].startswith('## 复盘')


def test_report_endpoint(monkeypatch):
    from agent import api as api_module
    monkeypatch.setattr(api_module, '_resolve_day', lambda date: date or '20261225')
    monkeypatch.setattr(daily_report, 'api_key', lambda: 'test')
    monkeypatch.setattr(daily_report, 'run', lambda *a, **k: {
        'answer': '报告正文', 'trace': [], 'usage': {}, 'model': 'fake'})
    assert client.get('/report', params={'date': '20261225'}).status_code == 404
    daily_report.generate('20261225')
    r = client.get('/report', params={'date': '20261225'})
    assert r.status_code == 200 and r.json()['answer'] == '报告正文'


def test_reports_list_and_download(monkeypatch):
    monkeypatch.setattr(daily_report, 'api_key', lambda: 'test')
    monkeypatch.setattr(daily_report, 'run', lambda *a, **k: {
        'answer': '## 报告\n正文', 'trace': [], 'usage': {}, 'model': 'fake'})
    daily_report.generate('20261224')
    daily_report.generate('20261225')

    r = client.get('/reports')
    assert r.status_code == 200
    days = [x['day'] for x in r.json()['reports']]
    assert days[:2] == ['20261225', '20261224']
    assert r.json()['reports'][0]['title'] == '报告'

    md = client.get('/report/20261225.md')
    assert md.status_code == 200
    assert md.text.startswith('## 报告')
    assert 'attachment' in md.headers['content-disposition']


def test_get_backfills_archive_from_cache(monkeypatch):
    from agent import accounts
    q = daily_report.question_for('20261223')
    accounts.cache_put(q, '20261223', '缓存里的报告正文', [], {})
    data = daily_report.get('20261223')
    assert data['answer'] == '缓存里的报告正文'
    assert any(x['day'] == '20261223' for x in daily_report.list_recent())


def test_backfill_skips_existing(monkeypatch):
    monkeypatch.setattr(daily_report, 'api_key', lambda: 'test')
    calls = {'n': 0}

    def fake_run(question, max_steps=4, **kwargs):
        calls['n'] += 1
        return {'answer': f'报告{calls["n"]}', 'trace': [], 'usage': {},
                'model': 'fake'}

    monkeypatch.setattr(daily_report, 'run', fake_run)
    daily_report._save('20261224', '已有报告', {}, [])
    days = ['20261223', '20261224', '20261225']
    monkeypatch.setattr(daily_report.tools, 'available_days', lambda: days)
    out = daily_report.backfill(3)
    assert [x['status'] for x in out] == ['created', 'cached', 'created']
    assert calls['n'] == 2
