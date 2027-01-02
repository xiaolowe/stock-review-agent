# -*- coding: utf-8 -*-
"""个股档案聚合工具测试。"""
from agent import tools


def test_stock_dossier_aggregates_sections(monkeypatch):
    monkeypatch.setattr(tools, 'resolve_stock',
                        lambda q: ('000001', '测试股份'))
    monkeypatch.setattr(tools, 'stock_profile', lambda code: {
        'code': code, 'name': '测试股份', 'limit_up_count': 2,
        'max_boards': 2, 'themes': ['机器人'], 'last_date': '20261231',
        'recent': [{'date': '20261231', 'theme': '机器人'}],
    })
    monkeypatch.setattr(tools, 'theme_profile', lambda theme, days, end: {
        'theme': theme, 'today': {'count': 3}})
    monkeypatch.setattr(tools, 'theme_strength',
                        lambda day, top_n: {'themes': [{'theme': '机器人'}]})
    monkeypatch.setattr(tools, 'money_flow',
                        lambda day, theme, top: {'total_net': 100})
    monkeypatch.setattr(tools, 'stock_news',
                        lambda *a, **k: {'count': 1, 'items': []})
    monkeypatch.setattr(tools, 'disclosures',
                        lambda *a, **k: {'count': 1, 'announcements': []})
    monkeypatch.setattr(tools, 'limitup_attribution',
                        lambda *a, **k: {'cards': [{'code': '000001'}]})
    out = tools.stock_dossier('测试股份', '20261231')
    assert out['code'] == '000001' and out['theme'] == '机器人'
    assert out['theme_strength']['theme'] == '机器人'
    assert out['attribution']['code'] == '000001'
    assert out['missing'] == []


def test_stock_dossier_marks_missing(monkeypatch):
    monkeypatch.setattr(tools, 'resolve_stock',
                        lambda q: ('000001', '测试股份'))
    monkeypatch.setattr(tools, 'stock_profile', lambda code: {
        'code': code, 'name': '测试股份', 'themes': ['机器人'],
        'last_date': '20261231', 'recent': [],
    })
    monkeypatch.setattr(tools, 'theme_profile',
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(tools, 'theme_strength',
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(tools, 'money_flow',
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(tools, 'stock_news',
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(tools, 'disclosures',
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(tools, 'limitup_attribution',
                        lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    out = tools.stock_dossier('测试股份', '20261231')
    assert set(out['missing']) == {
        '题材档案', '题材强度', '题材资金流', '个股资讯',
        '公告/研报', '涨停归因'}
