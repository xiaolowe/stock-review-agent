# -*- coding: utf-8 -*-
"""评测脚本的评分规则测试（不调用模型、不读数据）。"""
from eval.run_agent import TOOL_EQUIV, present, rag_ok


def test_present_accepts_date_variants():
    assert present('20261102', '11 月 2 日情绪回暖')
    assert present('20261102', '2026-11-02 的数据')
    assert present('20261225', '20261225 当天')
    assert present('20261225', '12-25 当天')
    assert present('电力 / 电网', '净差最大的是电力、电网')


def test_present_numeric_and_streak():
    assert present(9.0, '情绪温度 9.0')
    assert present('5天3板', '3板')
    assert not present(12.8, '情绪温度 9.0')


def test_summary_is_equivalent_to_components():
    covered = TOOL_EQUIV['get_summary']
    assert {'get_sentiment', 'get_ranking', 'get_breadth', 'get_ladder'} <= covered


def test_present_accepts_chinese_comparison_words():
    from eval.run_agent import present
    assert present('<', '情绪温度低于 20 分的有一天')
    assert present('<', '连续 1 天 < 20')
    assert not present('<', '情绪温度高于 20 分')
    assert present('>=', '不低于 10 家')


def test_present_accepts_one_or_two_decimals():
    from eval.run_agent import present
    assert present(-3.08, '平均涨跌幅 -3.08%')
    assert present(-3.08, '平均涨跌幅 -3.1%')
    assert present(32.3, '上涨占比 32.3%')
    assert not present(-3.08, '平均涨跌幅 -2.9%')


def test_present_accepts_slash_dates():
    from eval.run_agent import present
    assert present('20261201', '12/01 涨停 64 家')
    assert present('20261201', '12/1 涨停 64 家')
    assert not present('20261201', '12/02 涨停 83 家')


def test_present_accepts_unicode_minus():
    from eval.run_agent import present
    assert present(-1.43, '平均下跌 −1.43%')
    assert present(-1.43, '平均下跌 －1.43%')


def test_rag_passes_with_citation_or_no_cache():
    assert rag_ok('近 3 日检索到 2 条：…… https://finance.eastmoney.com/a/1.html')
    assert rag_ok('该题材这一窗口没有资讯缓存，未检索到相关报道')
    assert not rag_ok('机器人今天上涨是因为有新闻')
