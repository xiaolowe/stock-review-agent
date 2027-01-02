# -*- coding: utf-8 -*-
"""不依赖本地数据的契约测试：CI 里即使没有 data/ 也要能跑。

只验证 tool schema / 调度参数校验 / 指标别名，不读取快照。
"""
import pytest

from agent import tool_specs
from agent.tool_specs import ToolError, dispatch
from agent.tools import metric_name

EXPECTED_TOOLS = {
    'list_days', 'get_sentiment', 'get_ranking', 'get_breadth',
    'get_ladder', 'get_members', 'get_summary', 'get_series',
    'get_extremes', 'get_stats', 'get_theme_series', 'get_screen',
    'get_ranking_diff', 'get_run_length', 'get_persistence',
    'get_premium', 'get_stock_profile', 'get_breaks', 'get_auction',
    'get_conditional', 'get_reasons', 'get_theme_compare', 'get_cap_breadth',
    'get_knowledge', 'get_money_flow', 'get_theme_profile',
    'get_theme_news', 'get_market_review', 'get_week_review',
    'get_market_news', 'get_stock_news', 'get_stock_dossier', 'get_disclosures', 'get_theme_strength',
    'get_classification', 'get_limitup_attribution',
}


def test_tool_schemas_complete_and_unique():
    names = [t['function']['name'] for t in tool_specs.TOOLS]
    assert len(names) == len(set(names))
    assert set(names) == EXPECTED_TOOLS


def test_every_tool_schema_has_description():
    for t in tool_specs.TOOLS:
        fn = t['function']
        assert fn['description']
        assert fn['parameters']['type'] == 'object'


def test_dispatch_unknown_tool():
    with pytest.raises(ToolError):
        dispatch('no_such_tool', {})


def test_range_validation_is_data_free():
    with pytest.raises(ToolError):
        dispatch('get_series', {'start': '2026-1-1'})
    with pytest.raises(ToolError):
        dispatch('get_stats', {'start': '20261225', 'end': '20261218'})


def test_bad_metric_rejected():
    with pytest.raises(ToolError):
        dispatch('get_stats', {'metric': 'foo'})


def test_theme_news_requires_theme():
    with pytest.raises(ToolError):
        dispatch('get_theme_news', {})


def test_metric_aliases():
    assert metric_name('sentiment') == 'sentiment'
    assert metric_name('情绪') == 'sentiment'
    assert metric_name('涨停家数') == 'limit_up_count'
    with pytest.raises(ValueError):
        metric_name('foo')
