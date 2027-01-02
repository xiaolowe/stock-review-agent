# -*- coding: utf-8 -*-
"""涨停归因卡只读工具测试。"""
import json

import pytest

from agent import tools


def _write(path, cards):
    path.write_text(json.dumps({
        'date': '20261231', 'cards': cards,
    }, ensure_ascii=False), encoding='utf-8')


def test_attribution_filters_stock_and_theme(tmp_path, monkeypatch):
    _write(tmp_path / 'attribution-20261231.json', [
        {'code': '000017', 'name': '深中华A', 'theme': '有色金属',
         'category_label': '情绪/资金驱动'},
        {'code': '605133', 'name': '嵘泰股份', 'theme': '机器人',
         'category_label': '题材事件驱动'},
    ])
    monkeypatch.setattr(tools, 'ATTRIBUTION_DIR', str(tmp_path))
    out = tools.limitup_attribution('20261231', stock='000017')
    assert out['count'] == 1 and out['cards'][0]['name'] == '深中华A'
    out = tools.limitup_attribution('20261231', theme='机器人')
    assert out['count'] == 1 and out['cards'][0]['code'] == '605133'
    assert '不确认因果' in out['note']


def test_attribution_missing_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, 'ATTRIBUTION_DIR', str(tmp_path))
    with pytest.raises(ValueError):
        tools.limitup_attribution('20261231')
