# -*- coding: utf-8 -*-
"""差评导出评测候选的测试。"""
from datetime import date

import pytest

from agent import accounts, db, feedback_export


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def test_export_only_negative_feedback(tmp_path):
    day = date.today().strftime('%Y%m%d')
    accounts.feedback_put('t1', '20261231 的机器人怎么样？', '回答 A', -1,
                          '答非所问', 'web', day)
    accounts.feedback_put('t2', '20261231 情绪多少？', '回答 B', 1, '', 'web', day)

    data = feedback_export.build(days=30, limit=20)
    assert len(data['items']) == 1
    item = data['items'][0]
    assert item['question'] == '20261231 的机器人怎么样？'
    assert item['comment'] == '答非所问' and item['answer'] == '回答 A'

    path = feedback_export.write(tmp_path / 'negative.md', data)
    text = open(path, encoding='utf-8').read()
    assert '20261231 的机器人怎么样？' in text
    assert '答非所问' in text
    assert '回答 B' not in text
