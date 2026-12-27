# -*- coding: utf-8 -*-
"""一周复盘工具测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要涨停快照')
def test_week_review_endpoint():
    r = client.get('/tools/week_review', params={'days': 5})
    assert r.status_code == 200
    d = r.json()
    assert d['window']['days'] == 5
    assert d['limit_up']['total'] > 0
    assert d['top_themes'] and d['max_board'] >= 2
    assert d['sentiment']['stats']['mean'] is not None
