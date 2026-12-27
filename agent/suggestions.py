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
    try:
        pm = tools.premium()
        prev = f'{pm["date"][:4]}-{pm["date"][4:6]}-{pm["date"][6:]}'
        questions.append(f'{prev} 涨停的股票，第二天整体表现怎么样？')
    except Exception:  # 数据不足时不建议这类问题
        pass
    try:
        if tools.money_flow(day, top=1)['themes']:
            questions.append(f'{human} 资金流入最多的是哪个题材？')
    except Exception:  # 资金流缺失时不建议这类问题
        pass
    try:
        top_theme = r['themes'][0]['theme'] if r.get('themes') else ''
        if top_theme and tools.theme_news(top_theme, day, days=3,
                                          limit=1)['items']:
            questions.append(f'{human} {top_theme} 有什么消息？')
    except Exception:  # 没有资讯缓存时不建议这类问题
        pass
    try:
        wr = tools.week_review(day, 5)
        if wr['window']['days'] >= 3:
            questions.append('最近一周的复盘怎么样？')
    except Exception:  # 数据不足时不建议
        pass
    questions += [
        '最近 5 个交易日的情绪趋势如何？',
        '这两个月最冷的 5 天是哪几天？',
        '近 20 日「机器人」涨停家数走势如何？',
    ]
    return {'latest_day': day, 'questions': questions[:6]}
