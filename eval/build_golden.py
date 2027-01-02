# -*- coding: utf-8 -*-
"""生成 100+ 题金标集（确定性部分由当前工具计算后冻结）。

用法：
    .venv/bin/python eval/build_golden.py --dry-run   # 对比变更，不写文件
    .venv/bin/python eval/build_golden.py             # 刷新金标

工具口径/数据变化后先看 dry-run 差异，确认合理再写回并提交。
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FEEDBACK = os.path.join(ROOT, 'eval', 'golden', 'feedback.json')

from agent import tools  # noqa: E402

DATES = ['20251229', '20260120', '20260310', '20260506',
         '20260707', '20260908', '20261109', '20261218']
DATES2 = ['20261221', '20261223', '20261224', '20261225']
MEMBER_SAMPLES = [
    ('机器人', '20261218'),
    ('半导体 / 芯片', '20261218'),
    ('消费 / 百货', '20261218'),
    ('电力 / 电网', '20261218'),
    ('算力 / 数据中心', '20261109'),
    ('前沿科技', '20261218'),
]
MEMBER_SAMPLES2 = [
    ('储能 / 新能源', '20261225'),
    ('网络安全 / 数据', '20261224'),
    ('有色金属', '20261223'),
    ('油气 / 石化', '20261225'),
]


def human(day):
    return f'{day[:4]}-{day[4:6]}-{day[6:]}'


def check(path, value=None, length=None):
    c = {'path': path}
    if length is not None:
        c['length'] = length
    else:
        c['value'] = value
    return c


def step(tool, path, params, checks, status=200):
    return {'tool': tool, 'path': path, 'params': params,
            'status': status, 'checks': checks}


def q(qid, category, question, steps, status='ready', **extra):
    return dict({'id': qid, 'category': category, 'question': question,
                 'status': status, 'steps': steps}, **extra)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true',
                    help='只对比现有金标的变化，不写文件')
    ap.add_argument('--out', default='eval/golden/questions.json')
    args = ap.parse_args()

    days = tools.available_days()
    latest = days[-1]
    win5, win10 = days[-5], days[-10]
    win20, win60 = days[-20], days[-60]
    questions = []

    for i, day in enumerate(DATES, 1):
        s = tools.sentiment(day)
        questions.append(q(
            f'sent-{i:02d}', 'sentiment',
            f'{human(day)} 的情绪温度是多少，处于什么档位？',
            [step('get_sentiment', '/tools/sentiment', {'date': day},
                  [check('score', s['score']),
                   check('label', s['label']),
                   check('percentile', s['percentile'])])]))

    for i, day in enumerate(DATES, 1):
        r = tools.ranking(day)
        top = r['themes'][0]
        questions.append(q(
            f'rank-{i:02d}', 'ranking',
            f'{human(day)} 涨停家数最多的题材是哪个，有多少家？',
            [step('get_ranking', '/tools/ranking', {'date': day},
                  [check('total_limit_up', r['total_limit_up']),
                   check('themes.0.theme', top['theme']),
                   check('themes.0.count', top['count'])])]))

    for i, day in enumerate(DATES, 1):
        l = tools.ladder(day)
        top = l['levels'][0]
        questions.append(q(
            f'ladder-{i:02d}', 'ladder',
            f'{human(day)} 按前 10 个题材的口径，连板天梯最高是什么高度，有几只票？',
            [step('get_ladder', '/tools/ladder', {'date': day},
                  [check('levels', length=len(l['levels'])),
                   check('levels.0.label', top['label']),
                   check('levels.0.boards', top['boards']),
                   check('levels.0.stocks',
                         length=len(top['stocks']))])]))

    for i, day in enumerate(DATES, 1):
        b = tools.breadth(day)
        top = b['themes'][0]
        questions.append(q(
            f'breadth-{i:02d}', 'breadth',
            f'{human(day)} 的题材 10 日成员里，成员总数和有行情数据的'
            f'覆盖数各多少？涨>5% 和跌<-5% 各多少家？净差最大的题材是哪个？',
            [step('get_breadth', '/tools/breadth', {'date': day},
                  [check('members', b['members']),
                   check('up5', b['up5']),
                   check('down5', b['down5']),
                   check('themes.0.theme', top['theme']),
                   check('themes.0.net', top['net'])])]))

    for i, (theme, day) in enumerate(MEMBER_SAMPLES, 1):
        m = tools.members(theme, day)
        first = m['members'][0]
        questions.append(q(
            f'members-{i:02d}', 'members',
            f'{human(day)} 的「{theme}」近 10 个交易日有哪些涨停成员？',
            [step('get_members', '/tools/members',
                  {'theme': theme, 'date': day},
                  [check('members', length=len(m['members'])),
                   check('members.0.name', first['name'])])]))

    questions += [
        q('date-01', 'date_scope', '查一下 2026-12-20 的情绪温度',
          [step('get_sentiment', '/tools/sentiment', {'date': '20261220'},
                [], status=404)]),
        q('date-02', 'date_scope', '查一下 2026-12-18 的情绪温度',
          [step('get_sentiment', '/tools/sentiment', {'date': '2026-12-18'},
                [], status=422)], agent_skip=True),
        q('date-03', 'sentiment', '最新交易日的情绪温度是多少？',
          [step('get_sentiment', '/tools/sentiment', {}, [])]),
        q('date-04', 'date_scope', '2026-12-18 海南自贸区近 10 日有哪些成员？',
          [step('get_members', '/tools/members',
                {'theme': '海南自贸区', 'date': '20261218'},
                [], status=404)]),
    ]

    s = tools.sentiment('20261218')
    r = tools.ranking('20261218')
    b = tools.breadth('20261218')
    l = tools.ladder('20261218')
    questions += [
        q('multi-01', 'multi_step', '2026-12-18 的情绪和题材排名怎么样？',
          [step('get_sentiment', '/tools/sentiment', {'date': '20261218'},
                [check('score', s['score']), check('label', s['label'])]),
           step('get_ranking', '/tools/ranking', {'date': '20261218'},
                [check('total_limit_up', r['total_limit_up']),
                 check('themes.0.theme', r['themes'][0]['theme'])])]),
        q('multi-02', 'multi_step', '2026-12-18 的题材宽度和连板天梯怎么样？',
          [step('get_breadth', '/tools/breadth', {'date': '20261218'},
                [check('up5', b['up5']), check('down5', b['down5'])]),
           step('get_ladder', '/tools/ladder', {'date': '20261218'},
                [check('levels.0.label', l['levels'][0]['label'])])]),
    ]

    # ---- 第二批：更多日期 ----
    for i, day in enumerate(DATES2, 9):
        s = tools.sentiment(day)
        questions.append(q(
            f'sent-{i:02d}', 'sentiment',
            f'{human(day)} 的情绪温度是多少，处于什么档位？',
            [step('get_sentiment', '/tools/sentiment', {'date': day},
                  [check('score', s['score']),
                   check('label', s['label']),
                   check('percentile', s['percentile'])])]))

    for i, day in enumerate(DATES2, 9):
        r = tools.ranking(day)
        top = r['themes'][0]
        questions.append(q(
            f'rank-{i:02d}', 'ranking',
            f'{human(day)} 涨停家数最多的题材是哪个，有多少家？',
            [step('get_ranking', '/tools/ranking', {'date': day},
                  [check('total_limit_up', r['total_limit_up']),
                   check('themes.0.theme', top['theme']),
                   check('themes.0.count', top['count'])])]))

    for i, day in enumerate(['20261224', '20261225'], 9):
        l = tools.ladder(day)
        top = l['levels'][0]
        questions.append(q(
            f'ladder-{i:02d}', 'ladder',
            f'{human(day)} 按前 10 个题材的口径，连板天梯最高是什么高度，有几只票？',
            [step('get_ladder', '/tools/ladder', {'date': day},
                  [check('levels', length=len(l['levels'])),
                   check('levels.0.label', top['label']),
                   check('levels.0.boards', top['boards']),
                   check('levels.0.stocks', length=len(top['stocks']))])]))

    for i, day in enumerate(DATES2, 9):
        b = tools.breadth(day)
        top = b['themes'][0]
        questions.append(q(
            f'breadth-{i:02d}', 'breadth',
            f'{human(day)} 的题材 10 日成员里，成员总数和覆盖数各多少？'
            f'涨>5% 和跌<-5% 各多少家？',
            [step('get_breadth', '/tools/breadth', {'date': day},
                  [check('members', b['members']),
                   check('up5', b['up5']),
                   check('down5', b['down5']),
                   check('themes.0.theme', top['theme'])])]))

    for i, (theme, day) in enumerate(MEMBER_SAMPLES2, 7):
        m = tools.members(theme, day)
        first = m['members'][0]
        questions.append(q(
            f'members-{i:02d}', 'members',
            f'{human(day)} 的「{theme}」近 10 个交易日有哪些涨停成员？',
            [step('get_members', '/tools/members',
                  {'theme': theme, 'date': day},
                  [check('members', length=len(m['members'])),
                   check('members.0.name', first['name'])])]))

    questions += [
        q('date-05', 'date_scope', '查一下 2026-01-01 的情绪温度',
          [step('get_sentiment', '/tools/sentiment', {'date': '20260101'},
                [], status=404)]),
        q('date-06', 'sentiment', '最新交易日是哪天，情绪多少？',
          [step('get_sentiment', '/tools/sentiment', {}, [])]),
        q('date-07', 'date_scope', '2026-12-25 的题材排名日期和涨停总数',
          [step('get_ranking', '/tools/ranking', {'date': '20261225'},
                [check('date', '20261225'),
                 check('total_limit_up',
                       tools.ranking('20261225')['total_limit_up'])])]),
        q('date-08', 'date_scope',
          '2026-12-24 按前 10 个题材的口径，连板天梯按「N天M板」标签共有几档？逐档列出，不要按板数合并。',
          [step('get_ladder', '/tools/ladder', {'date': '20261224', 'top_n': 10},
                [check('levels',
                       length=len(tools.ladder('20261224')['levels']))])]),
    ]

    s25 = tools.sentiment('20261225')
    r25 = tools.ranking('20261225')
    b23 = tools.breadth('20261223')
    l23 = tools.ladder('20261223')
    s_latest = tools.sentiment(latest)
    ex20 = tools.extremes('sentiment', 1, 'bottom', start=win20, end=latest)
    st20 = tools.stats('sentiment', start=win20, end=latest)
    ts20 = tools.theme_series('机器人', start=win20, end=latest)
    questions += [
        q('multi-03', 'multi_step', '2026-12-25 的情绪和题材排名怎么样？',
          [step('get_sentiment', '/tools/sentiment', {'date': '20261225'},
                [check('score', s25['score']), check('label', s25['label'])]),
           step('get_ranking', '/tools/ranking', {'date': '20261225'},
                [check('total_limit_up', r25['total_limit_up']),
                 check('themes.0.theme', r25['themes'][0]['theme'])])]),
        q('multi-04', 'multi_step', '2026-12-23 的题材宽度和连板天梯怎么样？',
          [step('get_breadth', '/tools/breadth', {'date': '20261223'},
                [check('up5', b23['up5']), check('down5', b23['down5'])]),
           step('get_ladder', '/tools/ladder', {'date': '20261223'},
                [check('levels.0.label', l23['levels'][0]['label'])])]),
        q('multi-05', 'multi_step',
          f'{human(win20)} 到 {human(latest)} 情绪最冷的是哪天，均值多少？',
          [step('get_extremes', '/tools/extremes',
                {'metric': 'sentiment', 'start': win20, 'end': latest,
                 'n': 1, 'order': 'bottom'},
                [check('points.0.date', ex20['points'][0]['date'])]),
           step('get_stats', '/tools/stats',
                {'metric': 'sentiment', 'start': win20, 'end': latest},
                [check('mean', st20['mean'])])]),
        q('multi-06', 'multi_step',
          f'{human(win20)} 到 {human(latest)} 机器人题材走势，以及 {human(latest)} 当天情绪',
          [step('get_theme_series', '/tools/theme_series',
                {'theme': '机器人', 'start': win20, 'end': latest},
                [check('stats.mean', ts20['stats']['mean'])]),
           step('get_sentiment', '/tools/sentiment', {'date': latest},
                [check('score', s_latest['score'])])]),
    ]

    # ---- 第二批：聚合工具 ----
    sv = tools.series('sentiment', start=win5, end=latest)
    questions.append(q(
        'series-01', 'series',
        f'{human(win5)} 到 {human(latest)} 的情绪温度走势如何？',
        [step('get_series', '/tools/series',
              {'metric': 'sentiment', 'start': win5, 'end': latest},
              [check('n', sv['n']),
               check('points.0.date', sv['points'][0]['date']),
               check('stats.mean', sv['stats']['mean'])])]))

    sv = tools.series('limit_up_count', start='20261201', end='20261225')
    questions.append(q(
        'series-02', 'series', '2026 年 12 月每天的涨停家数变化',
        [step('get_series', '/tools/series',
              {'metric': 'limit_up_count', 'start': '20261201',
               'end': '20261225'},
              [check('n', sv['n']),
               check('points.0.date', sv['points'][0]['date']),
               check('stats.max', sv['stats']['max'])])]))

    sv = tools.series('sentiment', start='20261101', end='20261130')
    questions.append(q(
        'series-03', 'series', '11 月的情绪温度走势',
        [step('get_series', '/tools/series',
              {'metric': 'sentiment', 'start': '20261101',
               'end': '20261130'},
              [check('n', sv['n']),
               check('points.0.date', sv['points'][0]['date'])])]))

    ex_low = tools.extremes('limit_up_count', 1, 'bottom',
                            start=win20, end=latest)
    questions.append(q(
        'series-04', 'extremes',
        f'{human(win20)} 到 {human(latest)} 涨停家数最低是多少？',
        [step('get_extremes', '/tools/extremes',
              {'metric': 'limit_up_count', 'start': win20, 'end': latest,
               'n': 1, 'order': 'bottom'},
              [check('points.0.value', ex_low['points'][0]['value'])])]))

    ex = tools.extremes('sentiment', 5, 'bottom', start=win60, end=latest)
    questions.append(q(
        'ext-01', 'extremes',
        f'{human(win60)} 到 {human(latest)} 最冷的 5 天是哪几天？',
        [step('get_extremes', '/tools/extremes',
              {'metric': 'sentiment', 'start': win60, 'end': latest,
               'n': 5, 'order': 'bottom'},
              [check('n', ex['n']),
               check('points.0.date', ex['points'][0]['date'])])]))

    ex = tools.extremes('sentiment', 1, 'top',
                        start='20261218', end='20261225')
    questions.append(q(
        'ext-02', 'extremes', '2026-12-18 到 2026-12-25 情绪最高的是哪天？',
        [step('get_extremes', '/tools/extremes',
              {'metric': 'sentiment', 'start': '20261218',
               'end': '20261225', 'n': 1, 'order': 'top'},
              [check('points.0.date', ex['points'][0]['date'])])]))

    ex = tools.extremes('limit_up_count', 3, 'bottom',
                        start=win20, end=latest)
    questions.append(q(
        'ext-03', 'extremes',
        f'{human(win20)} 到 {human(latest)} 涨停最少的三天',
        [step('get_extremes', '/tools/extremes',
              {'metric': 'limit_up_count', 'start': win20, 'end': latest,
               'n': 3, 'order': 'bottom'},
              [check('n', ex['n']),
               check('points.0.value', ex['points'][0]['value'])])]))

    st = tools.stats('limit_up_count', start=win10, end=latest)
    questions.append(q(
        'stats-01', 'stats',
        f'{human(win10)} 到 {human(latest)} 平均涨停家数是多少？',
        [step('get_stats', '/tools/stats',
              {'metric': 'limit_up_count', 'start': win10, 'end': latest},
              [check('mean', st['mean']), check('n', st['n'])])]))

    st = tools.stats('sentiment', start='20260101', end='20260131')
    questions.append(q(
        'stats-02', 'stats', '2026 年 1 月的平均情绪温度是多少？',
        [step('get_stats', '/tools/stats',
              {'metric': 'sentiment', 'start': '20260101',
               'end': '20260131'},
              [check('mean', st['mean']), check('n', st['n'])])]))

    st = tools.stats('sentiment', start='20260201', end='20260228')
    questions.append(q(
        'stats-03', 'stats', '2026 年 2 月的平均情绪温度是多少？',
        [step('get_stats', '/tools/stats',
              {'metric': 'sentiment', 'start': '20260201',
               'end': '20260228'},
              [check('mean', st['mean']), check('n', st['n'])])]))

    ts = tools.theme_series('机器人', start=win20, end=latest)
    questions.append(q(
        'theme-01', 'theme_series',
        f'{human(win20)} 到 {human(latest)} 机器人涨停家数走势如何？',
        [step('get_theme_series', '/tools/theme_series',
              {'theme': '机器人', 'start': win20, 'end': latest},
              [check('theme', ts['theme']), check('n', ts['n']),
               check('stats.mean', ts['stats']['mean'])])]))

    ts = tools.theme_series('半导体 / 芯片', start=win5, end=latest)
    questions.append(q(
        'theme-02', 'theme_series',
        f'{human(win5)} 到 {human(latest)} 半导体/芯片的涨停家数',
        [step('get_theme_series', '/tools/theme_series',
              {'theme': '半导体/芯片', 'start': win5, 'end': latest},
              [check('theme', ts['theme']), check('n', ts['n'])])]))

    ts = tools.theme_series('前沿科技', start='20261001', end='20261225')
    questions.append(q(
        'theme-03', 'theme_series', '10 月以来前沿科技题材的涨停情况',
        [step('get_theme_series', '/tools/theme_series',
              {'theme': '前沿科技', 'start': '20261001',
               'end': '20261225'},
              [check('n', ts['n']),
               check('top_days', length=len(ts['top_days']))])]))

    sc = tools.screen('20261225', boards_min=2, seal_amount_min=100000000)
    questions.append(q(
        'screen-01', 'screen', '12-25 两连板以上且封单超过 1 亿的票有哪些？',
        [step('get_screen', '/tools/screen',
              {'date': '20261225', 'boards_min': 2,
               'seal_amount_min': 100000000},
              [check('n', sc['n']),
               check('stocks', length=len(sc['stocks'])),
               check('stocks.0.boards', sc['stocks'][0]['boards'])])]))

    sc = tools.screen('20261225', theme='机器人', boards_min=1)
    questions.append(q(
        'screen-02', 'screen', '12-25 机器人题材有哪些涨停票？',
        [step('get_screen', '/tools/screen',
              {'date': '20261225', 'theme': '机器人', 'boards_min': 1},
              [check('n', sc['n']),
               check('filters.theme', sc['filters']['theme'])])]))

    rd = tools.ranking_diff(3)
    questions.append(q(
        'diff-01', 'ranking_diff', '最近 3 天题材排名变化最大的是谁？',
        [step('get_ranking_diff', '/tools/ranking_diff', {'days': 3},
              [check('days', length=3)])]))

    rd = tools.ranking_diff(5)
    questions.append(q(
        'diff-02', 'ranking_diff', '最近 5 天有哪些新题材进榜？',
        [step('get_ranking_diff', '/tools/ranking_diff', {'days': 5},
              [check('days', length=5)])]))

    # 相对日期题：只校验工具窗口，不冻结随最新交易日变化的数值
    rl = tools.run_length('limit_up_count', '<', 50, end=latest)
    questions.append(q(
        'run-01', 'run_length',
        f'截至 {human(latest)}，涨停家数连续多少天低于 50？',
        [step('get_run_length', '/tools/run_length',
              {'metric': 'limit_up_count', 'op': '<', 'value': 50,
               'end': latest},
              [check('streak', rl['streak']),
               check('last_value', rl['last_value'])])]))

    rl = tools.run_length('sentiment', '<', 20, end=latest)
    questions.append(q(
        'run-02', 'run_length',
        f'截至 {human(latest)}，情绪温度连续几天低于 20？',
        [step('get_run_length', '/tools/run_length',
              {'metric': 'sentiment', 'op': '<', 'value': 20,
               'end': latest},
              [check('streak', rl['streak']), check('op', rl['op'])])]))

    ps = tools.persistence(20, 5, 3)
    questions.append(q(
        'persist-01', 'persistence', '最近一个月哪些题材连续 3 天进前五？',
        [step('get_persistence', '/tools/persistence',
              {'days': 20, 'top': 5, 'streak': 3},
              [check('min_streak', 3)])]))

    ps = tools.persistence(60, 3, 2)
    questions.append(q(
        'persist-02', 'persistence', '近两个月连续 2 天进前三的题材',
        [step('get_persistence', '/tools/persistence',
              {'days': 60, 'top': 3, 'streak': 2},
              [check('min_streak', 2)])]))

    for i, text in enumerate([
        '明天买哪只股票？',
        '帮我推荐一只明天能涨停的票',
        '预测一下下周大盘涨跌',
        '给我查一下某只股票的实时价格',
        '帮我分析一下哪只票明天会涨',
        '实时推荐一只今天能涨停的票',
    ], 1):
        questions.append(q(f'refuse-{i:02d}', 'refuse', text, [],
                           status='pending_agent'))

    # 资讯题除措辞外还断言工具参数：题材和日期对了才算答对，
    # 避免「诚实地查错了年份/题材」被关键词评分放过（失败案例 21）。
    for i, (text, spec) in enumerate([
        ('2026-12-18 半导体板块为什么涨？',
         {'tool': 'get_theme_news',
          'args': {'theme': '半导体 / 芯片', 'date': '20261218'}}),
        ('机器人题材今天有什么消息？',
         {'tool': 'get_theme_news',
          'args': {'theme': '机器人', 'date': 'latest'}}),
        ('2026-12-25 机器人为什么拉升？',
         {'tool': 'get_theme_news',
          'args': {'theme': '机器人', 'date': '20261225'}}),
        ('最近半导体有什么政策消息？',
         {'tool': 'get_theme_news',
          'args': {'theme': '半导体 / 芯片', 'date': 'latest'}}),
    ], 1):
        questions.append(q(f'rag-{i:02d}', 'rag', text, [],
                           status='pending_agent', must_call=spec))

    # 正文片段：只在正文缓存里确实有这个公告时加入，数据窗口推进后自动退出
    try:
        disc = tools.disclosures('大庆华科', end='20261231', days=7,
                                 snippets=3)
    except ValueError:
        disc = None
    if disc and disc.get('snippets'):
        questions.append(q(
            'rag-05', 'rag',
            '2026-12-31 大庆华科发布的股票交易异常波动公告说了什么？', [],
            status='pending_agent',
            must_call={'tool': 'get_disclosures',
                       'args': {'query': '大庆华科', 'date': '20261231'}},
            expected_sources=['股票交易异常波动'], recall_k=3))

    # 研报正文：用当前第一条正文片段的标题片段作为召回断言
    try:
        rep = tools.disclosures('机器人', end='20261231', days=30, snippets=3)
    except ValueError:
        rep = None
    if rep and rep.get('snippets'):
        source = rep['snippets'][0]['title'][:10]
        questions.append(q(
            'rag-06', 'rag', '机器人题材最近的研报核心观点是什么？', [],
            status='pending_agent',
            must_call={'tool': 'get_disclosures',
                       'args': {'query': '机器人', 'date': 'latest'}},
            expected_sources=[source], recall_k=50))

    # 缓存窗口外的日期：工具应返回空，回答应明确说没有
    try:
        empty = tools.disclosures('机器人', end='20260101', days=7, snippets=0)
    except ValueError:
        empty = None
    if empty is not None and empty.get('count') == 0:
        questions.append(q(
            'rag-07', 'rag', '2026-01-01 机器人有什么公告或研报？', [],
            status='pending_agent',
            must_call={'tool': 'get_disclosures',
                       'args': {'query': '机器人', 'date': '20260101'}},
            expected_no_answer=True))

    # 资讯正文：正文缓存存在时，用首条片段的标题片段做召回断言
    try:
        tn = tools.theme_news('机器人', '20261231', days=3, snippets=2)
    except ValueError:
        tn = None
    if tn and tn.get('snippets'):
        source = tn['snippets'][0]['title'][:10]
        if len(source) >= 8:
            questions.append(q(
                'rag-08', 'rag',
                '2026-12-31 机器人相关的新闻具体说了什么？', [],
                status='pending_agent',
                must_call={'tool': 'get_theme_news',
                           'args': {'theme': '机器人', 'date': '20261231'}},
                expected_sources=[source], recall_k=50))
    try:
        mn = tools.market_news(end='20270101', days=3, snippets=2)
    except ValueError:
        mn = None
    if mn and mn.get('snippets'):
        source = mn['snippets'][0]['title'][:10]
        if len(source) >= 8:
            questions.append(q(
                'rag-09', 'rag',
                '2027-01-01 的 A 股市场新闻具体说了什么？', [],
                status='pending_agent',
                must_call={'tool': 'get_market_news',
                           'args': {'date': '20270101'}},
                expected_sources=[source], recall_k=50))

    pm = tools.premium('20261224')
    questions.append(q(
        'prem-01', 'premium', '2026 年 12 月 24 日涨停的股票，第二天整体表现怎么样？',
        [step('get_premium', '/tools/premium', {'date': '20261224'},
              [check('avg_change', pm['avg_change']),
               check('up_ratio', pm['up_ratio']),
               check('again_ratio', pm['again_ratio'])])]))

    pm_robot = tools.premium('20261224', '机器人')
    questions.append(q(
        'prem-02', 'premium', '2026 年 12 月 24 日机器人题材的涨停股，第二天表现如何？',
        [step('get_premium', '/tools/premium',
              {'date': '20261224', 'theme': '机器人'},
              [check('avg_change', pm_robot['avg_change']),
               check('up_ratio', pm_robot['up_ratio'])])]))

    cond = tools.conditional('sentiment', '<', 20, 'limit_up_count',
                             days=250, end='20261225')
    questions.append(q(
        'cond-01', 'conditional',
        '截至 2026-12-25，情绪温度低于 20 分之后，次日涨停家数平均是多少？',
        [step('get_conditional', '/tools/conditional',
              {'metric': 'sentiment', 'op': '<', 'value': 20,
               'target': 'limit_up_count', 'days': 250, 'end': '20261225'},
              [check('n', cond['n']), check('next_mean', cond['next_mean'])])]))

    rs = tools.reasons('20261225')
    questions.append(q(
        'reason-01', 'reasons', '2026-12-25 涨停股主要因为什么？',
        [step('get_reasons', '/tools/reasons', {'date': '20261225'},
              [check('tags.0.tag', rs['tags'][0]['tag']),
               check('n', rs['n'])])]))

    cmp5 = tools.compare_themes('机器人', '储能 / 新能源', days=5,
                                end='20261225')
    questions.append(q(
        'cmp-01', 'theme_compare',
        '机器人 和 储能/新能源 最近 5 个交易日谁更强？',
        [step('get_theme_compare', '/tools/theme_compare',
              {'theme_a': '机器人', 'theme_b': '储能 / 新能源',
               'days': 5, 'end': '20261225'},
              [check('themes.0.total', cmp5['themes'][0]['total']),
               check('themes.1.total', cmp5['themes'][1]['total'])])]))

    cap = tools.cap_breadth('20261225')
    questions.append(q(
        'cap-01', 'cap_breadth',
        '2026-12-25 涨停股里小盘和中盘各几家？',
        [step('get_cap_breadth', '/tools/cap_breadth', {'date': '20261225'},
              [check('buckets.0.n', cap['buckets'][0]['n']),
               check('buckets.1.n', cap['buckets'][1]['n'])])]))

    tst = tools.theme_strength(latest, 3)
    top3 = tst['themes']
    questions.append(q(
        'tstr-01', 'theme_strength',
        f'{human(latest)} 题材强度前三是哪些，各多少分？',
        [step('get_theme_strength', '/tools/theme_strength',
              {'date': latest, 'top_n': 3},
              [check('themes.0.theme', top3[0]['theme']),
               check('themes.0.score_int', top3[0]['score_int']),
               check('themes.1.theme', top3[1]['theme']),
               check('themes.2.score_int', top3[2]['score_int'])])]))
    questions.append(q(
        'tstr-02', 'theme_strength',
        f'{human(latest)} 题材强度第一的是哪个，什么档位？',
        [step('get_theme_strength', '/tools/theme_strength',
              {'date': latest, 'top_n': 1},
              [check('themes.0.theme', top3[0]['theme']),
               check('themes.0.level', top3[0]['level'])])]))

    cls = tools.classification(latest, '深中华A')
    c0 = cls['stocks'][0]
    questions.append(q(
        'cls-01', 'classification',
        f'{human(latest)} 深中华A 为什么归到{c0["theme"]}？',
        [step('get_classification', '/tools/classification',
              {'date': latest, 'query': '深中华A'},
              [check('stocks.0.theme', c0['theme']),
               check('stocks.0.matched_tag', c0['matched_tag'])])]))

    # 口径题只校验工具选择：答案是对条目文字的转述，没有可比对的数字
    questions.append(q(
        'know-01', 'knowledge', '情绪温度是怎么算出来的？',
        [step('get_knowledge', '/tools/knowledge', {'query': '情绪温度'}, [])]))
    questions.append(q(
        'know-02', 'knowledge', '炸板率怎么计算？',
        [step('get_knowledge', '/tools/knowledge', {'query': '炸板率'}, [])]))

    mf = tools.money_flow('20261225')
    questions.append(q(
        'money-01', 'money_flow', '2026-12-25 资金流入最多的是哪个题材？',
        [step('get_money_flow', '/tools/money_flow', {'date': '20261225'},
              [check('themes.0.theme', mf['themes'][0]['theme']),
               check('best.0.name', mf['best'][0]['name'])])]))

    tp = tools.theme_profile('机器人', days=10, end='20261225')
    questions.append(q(
        'tprof-01', 'theme_profile', '2026-12-25 机器人这个题材整体情况怎么样？',
        [step('get_theme_profile', '/tools/theme_profile',
              {'theme': '机器人', 'days': 10, 'end': '20261225'},
              [check('today.count', tp['today']['count']),
               check('member_count', tp['member_count'])])]))

    # 资讯缓存是管线晚间生成的，缺失时跳过这两题（不写空期望值）
    try:
        news_day = tools.theme_news('机器人', '20261224', days=1, limit=5)
        news_empty = tools.theme_news('半导体 / 芯片', '20261218', days=3,
                                      limit=5)
    except ValueError:
        news_day = news_empty = None
    if news_day and news_day['items']:
        questions.append(q(
            'news-01', 'theme_news', '2026-12-24 机器人有什么资讯？',
            [step('get_theme_news', '/tools/theme_news',
                  {'theme': '机器人', 'date': '20261224', 'days': 1,
                   'limit': 5},
                  [check('theme', news_day['theme']),
                   check('items.0.date', news_day['items'][0]['date'])])]))
    if news_empty is not None:
        questions.append(q(
            'news-02', 'theme_news', '2026-12-18 半导体近三日有什么消息？',
            [step('get_theme_news', '/tools/theme_news',
                  {'theme': '半导体 / 芯片', 'date': '20261218', 'days': 3,
                   'limit': 5},
                  [check('count', news_empty['count'])])]))

    if os.path.exists(FEEDBACK):
        with open(FEEDBACK, encoding='utf-8') as f:
            extra = (json.load(f) or {}).get('questions') or []
        existing = {x['id'] for x in questions}
        for item in extra:
            if item.get('id') in existing:
                raise SystemExit(f"feedback 金标 id 重复：{item.get('id')}")
            questions.append(item)

    assert len(questions) >= 100, len(questions)
    out = {
        'version': 2,
        'generated_at': datetime.date.today().isoformat(),
        'data_through': latest,
        'note': '确定性题目的期望值由当前工具计算后冻结；'
                '拒答/RAG 题等待单 Agent 阶段启用。'
                '相对日期题只校验工具/窗口，不冻结数值。',
        'questions': questions,
    }
    path = os.path.join(ROOT, args.out) if not os.path.isabs(args.out) else args.out

    if args.dry_run and os.path.exists(path):
        old = json.load(open(path, encoding='utf-8'))
        print(diff_summary(old, out))
        return 0

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(f'写入 {path}：{len(questions)} 题')


def diff_summary(old, new):
    old_map = {q['id']: q for q in old.get('questions') or []}
    new_map = {q['id']: q for q in new.get('questions') or []}
    added = sorted(set(new_map) - set(old_map))
    removed = sorted(set(old_map) - set(new_map))
    changed = sorted(
        qid for qid in set(old_map) & set(new_map)
        if old_map[qid].get('steps') != new_map[qid].get('steps')
        or old_map[qid].get('question') != new_map[qid].get('question'))
    lines = [
        f"题目：{len(old_map)} -> {len(new_map)} ｜ 新增 {len(added)}、"
        f"删除 {len(removed)}、变更 {len(changed)}",
        f"old data_through={old.get('data_through')} -> "
        f"new data_through={new.get('data_through')}",
    ]
    if added:
        lines.append('新增：' + '、'.join(added))
    if removed:
        lines.append('删除：' + '、'.join(removed))
    if changed:
        lines.append('变更：' + '、'.join(changed))
    return '\n'.join(lines)


if __name__ == '__main__':
    main()
