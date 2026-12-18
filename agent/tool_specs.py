# -*- coding: utf-8 -*-
"""LLM function-calling 工具 schema 与进程内调度。

schema 与 agent/api.py 的 HTTP 契约保持同名同参；调度直接调用 agent.tools，
避免 Agent 依赖一个正在运行的 HTTP 服务。
"""
import json

from . import tools


class ToolError(Exception):
    """工具参数或数据问题；错误文本会原样交给模型，让它解释而不是编造。"""


TOOLS = [
    {
        'type': 'function',
        'function': {
            'name': 'list_days',
            'description': '列出有涨停快照的交易日，按日期升序。',
            'parameters': {'type': 'object', 'properties': {}},
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_sentiment',
            'description': '查某个交易日的情绪温度、档位和近一年分位。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_ranking',
            'description': '查某个交易日的题材排名：涨停家数和题材内最高板。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_breadth',
            'description': '查某个交易日各题材近 10 日成员的涨>5%、跌<-5% 家数和净差。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_ladder',
            'description': '查连板天梯：前 top_n 个题材中两板以上的票，按板数分层。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                    'top_n': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '只看排名前 N 的题材，默认 10'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_members',
            'description': '查某题材近 window 个交易日（不含当天）的涨停成员。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'theme': {'type': 'string', 'description': '题材名，如 机器人'},
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                    'window': {'type': 'integer', 'minimum': 1, 'maximum': 40,
                               'description': '回看交易日数，默认 10'},
                },
                'required': ['theme'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_summary',
            'description': '一次返回情绪、题材排名、天梯和 10 日涨跌，适合整体复盘。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
]


def _day(date):
    day = str(date or '').strip()
    if not day:
        return ''
    # 模型常把问题里的 2026-12-18 原样传进来；调度层吃掉分隔符，
    # HTTP 契约仍然保持严格 YYYYMMDD。
    day = day.replace('-', '').replace('/', '')
    if len(day) != 8 or not day.isdigit():
        raise ToolError('日期必须是 YYYYMMDD')
    days = tools.available_days()
    if day not in days:
        raise ToolError(f'{day} 没有涨停快照；可用范围 {days[0]}~{days[-1]}')
    return day


def _int(args, key, default, low, high):
    v = args.get(key, default)
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise ToolError(f'{key} 必须是整数')
    if not low <= v <= high:
        raise ToolError(f'{key} 必须在 {low}~{high} 之间')
    return v


def dispatch(name, args):
    args = args or {}
    if name == 'list_days':
        return {'days': tools.available_days()}
    if name == 'get_sentiment':
        out = tools.sentiment(_day(args.get('date')))
        if out is None:
            raise ToolError('该交易日没有情绪温度数据')
        return out
    if name == 'get_ranking':
        return tools.ranking(_day(args.get('date')))
    if name == 'get_breadth':
        out = tools.breadth(_day(args.get('date')))
        if out is None:
            raise ToolError('该交易日的 10 日成员涨幅数据不足')
        return out
    if name == 'get_ladder':
        return tools.ladder(_day(args.get('date')),
                            _int(args, 'top_n', 10, 1, 20))
    if name == 'get_members':
        theme = str(args.get('theme') or '').strip()
        if not theme:
            raise ToolError('theme 不能为空')
        out = tools.members(theme, _day(args.get('date')),
                            _int(args, 'window', 10, 1, 40))
        if not out['members']:
            raise ToolError(f'近 {args.get("window", 10)} 个交易日没有'
                            f'「{theme}」的涨停成员')
        return out
    if name == 'get_summary':
        return tools.summary(_day(args.get('date')))
    raise ToolError(f'未知工具：{name}')


def tool_result_content(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
