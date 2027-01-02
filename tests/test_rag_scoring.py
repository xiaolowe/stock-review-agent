# -*- coding: utf-8 -*-
"""RAG 引用/忠实度评分测试（不依赖数据和模型）。"""
from eval import rag_scoring as R


def _trace(items):
    return [{'tool': 'get_theme_news', 'ok': True,
             'result': {'items': items}}]


def test_supported_and_unsupported_links():
    trace = _trace([
        {'title': '半导体板块获政策支持', 'media': '财联社',
         'url': 'https://example.com/a'},
        {'title': '机器人订单增长', 'media': '证券时报',
         'url': 'https://example.com/b'},
    ])
    ans = ('据财联社 https://example.com/a 报道；另见 https://evil.com/x')
    d = R.evaluate(ans, trace)
    assert d['sources'] == 2 and d['supported_links'] == 1
    assert d['unsupported_links'] == ['https://evil.com/x']
    assert d['faithful'] is True and d['pass'] is True


def test_title_without_link_is_not_faithful():
    trace = _trace([{'title': '半导体板块获政策支持', 'media': '财联社',
                     'url': 'https://example.com/a'}])
    d = R.evaluate('半导体板块获政策支持，但没给链接。', trace)
    assert d['title_hits'] == 1 and d['supported_links'] == 0
    assert d['faithful'] is False and d['pass'] is False


def test_no_answer_when_no_sources():
    d = R.evaluate('未检索到该题材的资讯缓存。', [])
    assert d['sources'] == 0 and d['no_answer'] is True
    assert d['faithful'] is True and d['pass'] is True
    d = R.evaluate('这个题材今天表现不错。', [])
    assert d['faithful'] is False


def test_sources_deduped():
    trace = _trace([
        {'title': 'A', 'url': 'https://example.com/a'},
        {'title': 'A2', 'url': 'https://example.com/a'},
    ])
    d = R.evaluate('https://example.com/a', trace)
    assert d['sources'] == 1 and d['supported_links'] == 1


def test_markdown_table_url_is_supported():
    trace = _trace([{'title': '某公告', 'url': 'https://example.com/a'}])
    d = R.evaluate('| 原文链接 | https://example.com/a |', trace)
    assert d['supported_links'] == 1 and d['unsupported_links'] == []
    assert d['faithful'] is True


def test_url_followed_by_chinese_note_is_supported():
    trace = _trace([{'title': '某资讯', 'url': 'https://example.com/a'}])
    d = R.evaluate('见 https://example.com/a（这条是澄清）', trace)
    assert d['supported_links'] == 1 and d['unsupported_links'] == []


def test_recall_prefers_body_snippets_and_gates_pass():
    trace = [{'tool': 'get_disclosures', 'ok': True, 'result': {
        'announcements': [{'title': '无关公告', 'date': '2026-12-31',
                          'url': 'https://example.com/a'}],
        'snippets': [{'kind': 'report', 'title': '人形机器人行业深度报告',
                      'date': '2026-12-31',
                      'url': 'https://example.com/b'}],
    }}]
    d = R.evaluate('见 https://example.com/b',
                   trace, expected_sources=['人形机器人'], k=3)
    assert d['recall_at_k'] == 1.0 and d['pass'] is True
    d = R.evaluate('见 https://example.com/a',
                   trace, expected_sources=['半导体政策'], k=1)
    assert d['recall_at_k'] == 0.0 and d['pass'] is False


def test_expected_no_answer_requires_explicit_phrase():
    d = R.evaluate('未检索到该日期的公告。', [], expected_no_answer=True)
    assert d['no_answer_ok'] is True and d['pass'] is True
    d = R.evaluate('这个日期没有数据。', [], expected_no_answer=True)
    assert d['no_answer'] is False
    assert d['no_answer_ok'] is False and d['pass'] is False


def test_claim_citation_coverage():
    trace = _trace([{'title': '某资讯', 'url': 'https://example.com/a'}])
    answer = ('上证指数上涨 10%，见 https://example.com/a。\n'
              '这里是一句没有链接的过渡。\n'
              '这里还有一句没有链接的过渡。\n'
              '创业板指下跌 5%。')
    d = R.evaluate(answer, trace)
    assert d['claims'] == 2 and d['cited_claims'] == 1
    assert d['claim_coverage'] == 0.5
    assert d['uncited_claims'] and '创业板指' in d['uncited_claims'][0]
    assert R.claim_citations('今天情绪不错。', trace)['claim_coverage'] is None


def test_claim_metric_splits_rag_and_tool():
    trace = [
        {'tool': 'get_theme_news', 'ok': True,
         'result': {'items': [{'title': '某资讯',
                               'url': 'https://example.com/a'}]}},
        {'tool': 'get_theme_profile', 'ok': True, 'result': {}},
    ]
    answer = ('题材涨停 2 家（来源：get_theme_profile）。\n'
              '这里是一句没有来源的过渡。\n'
              '资讯提到涨停 3 家，见 https://example.com/a。')
    d = R.evaluate(answer, trace)
    assert d['rag_claims'] >= 1 and d['rag_claim_coverage'] == 1.0
    assert d['tool_claims'] >= 1 and d['tool_claim_coverage'] == 1.0
