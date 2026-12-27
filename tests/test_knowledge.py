# -*- coding: utf-8 -*-
"""口径知识库测试（不需要行情数据）。"""
from fastapi.testclient import TestClient

from agent import knowledge
from agent.api import app

client = TestClient(app)


def test_search_sentiment():
    hits = knowledge.search('情绪温度怎么算的')
    assert hits and hits[0]['id'] == 'sentiment'
    assert '封板率' in hits[0]['text']


def test_search_scope():
    assert knowledge.search('数据是实时的吗')[0]['id'] == 'scope'


def test_unknown_query_empty():
    assert knowledge.search('今天涨停几家') == []


def test_api_knowledge():
    r = client.get('/tools/knowledge', params={'query': '炸板率口径'})
    assert r.status_code == 200
    assert r.json()['hits'][0]['id'] == 'break'
    assert client.get('/tools/knowledge', params={'query': '火星天气'}).status_code == 404
