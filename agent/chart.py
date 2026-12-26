# -*- coding: utf-8 -*-
"""把工具结果压成图表数据点：前端只负责画，不再解析工具 JSON。"""

MAX_POINTS = 30
MAX_BARS = 10


def _fmt_date(value):
    text = str(value or '')
    if len(text) == 8 and text.isdigit():
        return f'{text[4:6]}-{text[6:8]}'
    return text


def _from_points(points, title, unit, kind='line'):
    pts = [p for p in (points or []) if p.get('value') is not None][-MAX_POINTS:]
    if len(pts) < 2:
        return None
    return {'type': kind, 'title': title, 'unit': unit or '',
            'labels': [_fmt_date(p.get('date')) for p in pts],
            'values': [float(p['value']) for p in pts]}


def build(trace):
    """按优先级挑一个最适合画的工具结果；没有合适数据就返回 None。"""
    for item in trace or []:
        result = item.get('result')
        if not isinstance(result, dict):
            continue
        tool = item.get('tool')
        if tool in ('get_series', 'get_theme_series'):
            name = result.get('theme') or result.get('name') or '走势'
            chart = _from_points(result.get('points'), f'{name} 走势',
                                 result.get('unit'))
            if chart:
                return chart
        elif tool == 'get_extremes':
            name = result.get('name') or '极值'
            order = '最低' if result.get('order') == 'bottom' else '最高'
            chart = _from_points(result.get('points'), f'{name} {order}',
                                 result.get('unit'), 'bar')
            if chart:
                return chart
        elif tool == 'get_ranking':
            themes = [t for t in result.get('themes') or [] if t.get('count')]
            themes = themes[:MAX_BARS]
            if len(themes) >= 2:
                return {'type': 'bar', 'title': '题材涨停家数', 'unit': '家',
                        'labels': [t.get('theme') or '' for t in themes],
                        'values': [float(t['count']) for t in themes]}
    return None
