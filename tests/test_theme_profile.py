# -*- coding: utf-8 -*-
"""题材档案工具测试。"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app

ROOT = Path(__file__).resolve().parents[1]
HAS_DATA = (ROOT / 'data' / 'limit_up_snapshots.csv').exists()
client = TestClient(app)


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_profile_robot():
    r = client.get('/tools/theme_profile', params={'theme': '机器人'})
    assert r.status_code == 200
    d = r.json()
    assert d['theme'] == '机器人'
    assert d['total'] > 0 and d['member_count'] > 0
    assert d['window']['days'] >= 2
    assert len(d['points']) == d['window']['days']


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_profile_alias():
    d = client.get('/tools/theme_profile', params={'theme': '人形机器人'}).json()
    assert d['theme'] == '机器人'


@pytest.mark.skipif(not HAS_DATA, reason='需要本地快照')
def test_profile_unknown():
    r = client.get('/tools/theme_profile', params={'theme': '不存在的题材'})
    assert r.status_code == 404
