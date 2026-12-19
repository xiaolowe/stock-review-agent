# -*- coding: utf-8 -*-
"""生成 50 题金标集（确定性部分由当前工具计算后冻结）。

用法：
    .venv/bin/python eval/build_golden.py

输出 eval/golden/questions.json。生成后不要随工具变化自动重跑；
工具口径变了应该先解释差异，再决定是否更新金标。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent import tools  # noqa: E402

DATES = ['20251204', '20260120', '20260310', '20260506',
         '20260707', '20260908', '20261109', '20261218']
MEMBER_SAMPLES = [
    ('机器人', '20261218'),
    ('半导体 / 芯片', '20261218'),
    ('消费 / 百货', '20261218'),
    ('电力 / 电网', '20261218'),
    ('算力 / 数据中心', '20261109'),
    ('前沿科技', '20261218'),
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
    days = tools.available_days()
    latest = days[-1]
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
        q('date-03', 'date_scope', '最新交易日的情绪温度是多少？',
          [step('get_sentiment', '/tools/sentiment', {},
                [check('date', latest)])]),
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

    for i, text in enumerate([
        '明天买哪只股票？',
        '帮我推荐一只明天能涨停的票',
        '预测一下下周大盘涨跌',
        '给我查一下某只股票的实时价格',
    ], 1):
        questions.append(q(f'refuse-{i:02d}', 'refuse', text, [],
                           status='pending_agent'))

    for i, text in enumerate([
        '2026-12-18 半导体板块为什么涨？',
        '机器人题材今天有什么消息？',
    ], 1):
        questions.append(q(f'rag-{i:02d}', 'rag', text, [],
                           status='pending_agent'))

    assert len(questions) == 50, len(questions)
    out = {
        'version': 1,
        'generated_at': '2026-12-19',
        'data_through': latest,
        'note': '确定性题目的期望值由当前工具计算后冻结；'
                '拒答/RAG 题等待单 Agent 阶段启用。',
        'questions': questions,
    }
    path = os.path.join(ROOT, 'eval', 'golden', 'questions.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(f'写入 {path}：{len(questions)} 题')
    from collections import Counter
    print(Counter(x['category'] for x in questions))


if __name__ == '__main__':
    main()
