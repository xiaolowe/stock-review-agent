# -*- coding: utf-8 -*-
"""题材强度工具测试（需要本地快照）。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app
from agent.tool_specs import dispatch

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_theme_strength_endpoint():
    r = client.get('/tools/theme_strength',
                   params={'date': '20261230', 'top_n': 5})
    assert r.status_code == 200
    d = r.json()
    assert d['date'] == '20261230' and len(d['themes']) == 5
    scores = [x['score'] for x in d['themes']]
    assert scores == sorted(scores, reverse=True)
    first = d['themes'][0]
    assert first['rank'] == 1 and first['level'] in ('强', '中', '弱')
    assert set(first['parts']) == {
        'count', 'height', 'ladder', 'breadth', 'persistence', 'money', 'seal'}


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_theme_strength_dispatch_dashed_date():
    out = dispatch('get_theme_strength', {'date': '2026-12-30', 'top_n': 3})
    assert out['date'] == '20261230' and len(out['themes']) == 3
