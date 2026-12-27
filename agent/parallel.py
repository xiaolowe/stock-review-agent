# -*- coding: utf-8 -*-
"""P4 补充实验：Data Agent + News Agent 并行，再由 Writer 合并。

只用于评测，不改变线上默认链路；工具按角色裁剪，失败时保留另一侧结果。
"""
import time
from concurrent.futures import ThreadPoolExecutor

from . import llm, prompts, tool_specs
from .agent import run as run_single

DATA_TOOLS = {
    'get_sentiment', 'get_ranking', 'get_breadth', 'get_ladder', 'get_members',
    'get_summary', 'get_series', 'get_extremes', 'get_stats',
    'get_theme_series', 'get_screen', 'get_ranking_diff', 'get_run_length',
    'get_persistence', 'get_premium', 'get_stock_profile', 'get_breaks',
    'get_auction', 'get_conditional', 'get_reasons', 'get_theme_compare',
    'get_cap_breadth', 'get_money_flow', 'get_theme_profile',
    'get_week_review',
}
NEWS_TOOLS = {
    'get_theme_news', 'get_market_news', 'get_disclosures', 'get_knowledge',
}

DATA_ROLE = """

当前是多 Agent 实验的 Data Agent：只回答/查询行情与题材数据部分，
不要查资讯、公告或研报；回答列出关键数字和口径。"""

NEWS_ROLE = """

当前是多 Agent 实验的 News Agent：只回答/查询资讯、公告与研报部分，
不要查行情数据；回答列标题、日期、媒体和原文链接，没有就明确说未检索到；
资讯只是线索，不能确认涨跌原因。"""

WRITER_PROMPT = """你是复盘 Agent 的 Writer。根据用户问题、Data Agent 的数据草稿和
News Agent 的资讯草稿写最终回答。只使用两份草稿里的事实，不新增数字或链接；
保留关键数字、日期、媒体和原文链接；资讯只作线索、不确认因果；
某一部分未检索到时明确说明。总长度不超过 500 字，先结论再要点，不要重复两份草稿。只输出 Markdown。"""


def _subset(names):
    return [t for t in tool_specs.TOOLS
            if t['function']['name'] in names]


def _safe_role(role, question, system_prompt, tools, model, max_steps,
               chat_fn, history):
    try:
        out = run_single(question, model=model, max_steps=max_steps,
                         chat_fn=chat_fn, system_prompt=system_prompt,
                         history=history, tools=tools)
        out['role'] = role
        return out
    except Exception as exc:  # noqa: BLE001
        return {'role': role, 'answer': '', 'trace': [], 'steps': 0,
                'usage': {}, 'error': f'{type(exc).__name__}: {exc}'}


def _usage_add(total, usage):
    for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
        total[key] = total.get(key, 0) + int((usage or {}).get(key) or 0)


def _write(question, data_answer, news_answer, model, chat_fn):
    data = chat_fn([
        {'role': 'system', 'content': WRITER_PROMPT},
        {'role': 'user', 'content':
            f'问题：{question}\n\nData Agent 草稿：\n{data_answer[:5000]}\n\n'
            f'News Agent 草稿：\n{news_answer[:5000]}'},
    ], None, model)
    choices = data.get('choices') or []
    msg = (choices[0].get('message') if choices else {}) or {}
    return (msg.get('content') or '').strip(), (data.get('usage') or {})


def run(question, model=None, max_steps=4, history=None,
        system_prompt=None, chat_fn=None):
    """Data/News 并行执行，Writer 合并；返回与单 Agent 同形状的结果。"""
    chat_fn = chat_fn or llm.chat
    model = model or llm.model_name()
    base = system_prompt or prompts.system_prompt()
    data_tools, news_tools = _subset(DATA_TOOLS), _subset(NEWS_TOOLS)
    role_steps = max(1, min(int(max_steps or 4), 3))
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        data_f = pool.submit(_safe_role, 'data', question, base + DATA_ROLE,
                             data_tools, model, role_steps, chat_fn, history)
        news_f = pool.submit(_safe_role, 'news', question, base + NEWS_ROLE,
                             news_tools, model, role_steps, chat_fn, history)
        data_out = data_f.result()
        data_latency = round(time.perf_counter() - started, 2)
        news_out = news_f.result()
        news_latency = round(time.perf_counter() - started, 2)

    answer, writer_usage = '', {}
    writer_started = time.perf_counter()
    try:
        answer, writer_usage = _write(
            question, data_out.get('answer') or '', news_out.get('answer') or '',
            model, chat_fn)
    except Exception as exc:  # noqa: BLE001
        writer_usage = {}
        answer = ('（Writer 失败，以下为两侧草稿）\n\n'
                  f'{data_out.get("answer") or ""}\n\n'
                  f'{news_out.get("answer") or ""}')
    writer_latency = round(time.perf_counter() - writer_started, 2)

    usage = {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}
    _usage_add(usage, data_out.get('usage'))
    _usage_add(usage, news_out.get('usage'))
    _usage_add(usage, writer_usage)
    trace = ([dict(t, role='data') for t in data_out.get('trace') or []]
             + [dict(t, role='news') for t in news_out.get('trace') or []])
    return {
        'answer': answer,
        'trace': trace,
        'usage': usage,
        'steps': (data_out.get('steps') or 0) + (news_out.get('steps') or 0) + 1,
        'model': model,
        'trace_id': data_out.get('trace_id') or news_out.get('trace_id') or '',
        'parallel': {
            'data': {'answer': data_out.get('answer') or '',
                     'tools': [t.get('tool') for t in data_out.get('trace') or []],
                     'tokens': (data_out.get('usage') or {}).get('total_tokens', 0),
                     'error': data_out.get('error', '')},
            'news': {'answer': news_out.get('answer') or '',
                     'tools': [t.get('tool') for t in news_out.get('trace') or []],
                     'tokens': (news_out.get('usage') or {}).get('total_tokens', 0),
                     'error': news_out.get('error', '')},
            'writer_tokens': (writer_usage or {}).get('total_tokens', 0),
            'role_steps': role_steps,
            'data_latency_s': data_latency,
            'news_latency_s': news_latency,
            'writer_latency_s': writer_latency,
        },
    }
