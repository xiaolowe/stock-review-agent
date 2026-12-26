# -*- coding: utf-8 -*-
"""首屏建议问题：首页、预生成和测试共用同一套生成逻辑。"""
from . import tools


def build(day=''):
    day = day or tools.latest_day()
    human = f'{day[:4]}-{day[4:6]}-{day[6:]}'
    s = tools.sentiment(day)
    r = tools.ranking(day)
    lv = tools.ladder(day)
    questions = []
    if s:
        questions.append(f'{human} 的情绪温度是多少，处于什么档位？')
    if r.get('themes'):
        questions.append(f'{human} 涨停最多的题材是哪个？')
    if lv.get('levels'):
        questions.append(f'{human} 连板天梯最高几板，是谁？')
    questions += [
        '最近 5 个交易日的情绪趋势如何？',
        '这两个月最冷的 5 天是哪几天？',
        '近 20 日「机器人」涨停家数走势如何？',
    ]
    return {'latest_day': day, 'questions': questions[:6]}
