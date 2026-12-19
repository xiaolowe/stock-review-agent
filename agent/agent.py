# -*- coding: utf-8 -*-
"""DeepSeek 单 Agent：只读工具 + function calling。

配置（按优先级）：
    DEEPSEEK_API_KEY 环境变量，或 ~/.config/deepseek/api_key
    DEEPSEEK_BASE_URL 默认 https://api.deepseek.com/v1
    DEEPSEEK_MODEL    默认 deepseek-flash

用法：
    python -m agent.agent "2026-12-18 的情绪和题材排名"
    python -m agent.agent "..." --trace
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx
from opentelemetry.trace import Status, StatusCode

from .prompts import SYSTEM_PROMPT
from .tool_specs import TOOLS, ToolError, dispatch, tool_result_content
from .tracing import span, trace_id

DEFAULT_BASE = 'https://api.deepseek.com/v1'
DEFAULT_MODEL = 'deepseek-flash'
FALLBACK_EMPTY = '工具调用超过上限，且模型未返回可用回答。'


def api_key():
    key = (os.environ.get('DEEPSEEK_API_KEY')
           or os.environ.get('DEEPSEEK_KEY') or '').strip()
    if key:
        return key
    path = Path(os.environ.get('DEEPSEEK_KEY_FILE',
                               '~/.config/deepseek/api_key')).expanduser()
    if path.exists():
        key = path.read_text(encoding='utf-8').strip()
        if key:
            return key
    raise RuntimeError(
        '未配置 DeepSeek API key：设置 DEEPSEEK_API_KEY，'
        f'或写入 {path}（chmod 600）')


def chat(messages, tools, model):
    base = os.environ.get('DEEPSEEK_BASE_URL', DEFAULT_BASE).rstrip('/')
    payload = {
        'model': model,
        'messages': messages,
        'temperature': 0,
    }
    if tools:
        payload['tools'] = tools
        payload['tool_choice'] = 'auto'
    try:
        r = httpx.post(f'{base}/chat/completions', json=payload,
                       headers={'Authorization': f'Bearer {api_key()}',
                                'Content-Type': 'application/json'},
                       timeout=120)
    except httpx.HTTPError as e:
        raise RuntimeError(f'DeepSeek 请求失败：{e}') from e
    if r.status_code >= 400:
        raise RuntimeError(f'DeepSeek {r.status_code}: {r.text[:300]}')
    return r.json()


def list_models():
    base = os.environ.get('DEEPSEEK_BASE_URL', DEFAULT_BASE).rstrip('/')
    r = httpx.get(f'{base}/models',
                  headers={'Authorization': f'Bearer {api_key()}'},
                  timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f'DeepSeek {r.status_code}: {r.text[:300]}')
    return [m.get('id') for m in r.json().get('data', [])]



def _assistant_message(msg):
    out = {'role': 'assistant', 'content': msg.get('content')}
    if msg.get('tool_calls'):
        out['tool_calls'] = msg['tool_calls']
    return out


def _finish_root(root, answer, steps, usage, ok=True):
    root.set_attribute('agent.steps', steps)
    root.set_attribute('agent.answer_chars', len(answer))
    root.set_attribute('agent.answer', answer)
    root.set_attribute('agent.total_tokens', usage['total_tokens'])
    root.set_status(Status(StatusCode.OK if ok else StatusCode.ERROR,
                           '' if ok else answer))


def run(question, model=None, max_steps=4, chat_fn=None,
        system_prompt=None):
    """跑一轮问答，返回 {answer, trace, usage, steps, trace_id}。"""
    chat_fn = chat_fn or chat
    model = model or os.environ.get('DEEPSEEK_MODEL', DEFAULT_MODEL)
    messages = [
        {'role': 'system', 'content': system_prompt or SYSTEM_PROMPT},
        {'role': 'user', 'content': question},
    ]
    trace, usage = [], {'prompt_tokens': 0, 'completion_tokens': 0,
                        'total_tokens': 0}

    with span('agent.run', **{'agent.question': question,
                              'agent.model': model,
                              'agent.max_steps': max_steps}) as root:
        for step in range(1, max_steps + 1):
            with span('agent.step', **{'agent.step': step}):
                t0 = time.perf_counter()
                with span('llm.chat', **{'llm.model': model,
                                         'llm.step': step}) as llm_span:
                    data = chat_fn(messages, TOOLS, model)
                    if data.get('usage'):
                        for k in usage:
                            usage[k] += int(data['usage'].get(k) or 0)
                        llm_span.set_attribute('llm.prompt_tokens',
                                               usage['prompt_tokens'])
                        llm_span.set_attribute('llm.completion_tokens',
                                               usage['completion_tokens'])
                        llm_span.set_attribute('llm.total_tokens',
                                               usage['total_tokens'])
                    llm_span.set_attribute(
                        'llm.latency_ms',
                        round((time.perf_counter() - t0) * 1000, 1))
                    choices = data.get('choices') or []
                    if not choices:
                        raise RuntimeError(
                            f'DeepSeek 返回没有 choices：{str(data)[:200]}')
                    msg = choices[0].get('message') or {}
                    calls = msg.get('tool_calls') or []
                    llm_span.set_attribute('llm.tool_calls', len(calls))
                    llm_span.set_attribute(
                        'llm.finish_reason',
                        choices[0].get('finish_reason') or '')

                messages.append(_assistant_message(msg))
                if not calls:
                    answer = msg.get('content') or ''
                    _finish_root(root, answer, step, usage)
                    return {'answer': answer, 'trace': trace,
                            'usage': usage, 'steps': step, 'model': model,
                            'trace_id': trace_id()}

                for call in calls:
                    name = (call.get('function') or {}).get('name') or ''
                    raw = (call.get('function') or {}).get('arguments') or '{}'
                    t0 = time.perf_counter()
                    with span(f'tool.{name or "unknown"}',
                              **{'tool.name': name, 'tool.step': step,
                                 'tool.arguments': raw}) as tool_span:
                        try:
                            args = (json.loads(raw) if isinstance(raw, str)
                                    else raw)
                            result = dispatch(name, args)
                            ok, error = True, None
                        except (json.JSONDecodeError, ToolError) as e:
                            args, result, ok = raw, None, False
                            error = f'{type(e).__name__}: {e}'
                        except Exception as e:  # 数据文件缺失等
                            args, result, ok = raw, None, False
                            error = f'{type(e).__name__}: {e}'
                        elapsed = round((time.perf_counter() - t0) * 1000, 1)
                        content = (tool_result_content(result) if ok
                                   else tool_result_content({'error': error}))
                        tool_span.set_attribute('tool.ok', ok)
                        tool_span.set_attribute('tool.latency_ms', elapsed)
                        tool_span.set_attribute(
                            'tool.result_bytes', len(content.encode('utf-8')))
                        if error:
                            tool_span.set_attribute('tool.error', error)
                        tool_span.set_status(Status(
                            StatusCode.OK if ok else StatusCode.ERROR,
                            error or ''))
                    trace.append({'step': step, 'tool': name, 'args': args,
                                  'ok': ok, 'error': error,
                                  'latency_ms': elapsed,
                                  'result': result})
                    messages.append({'role': 'tool',
                                     'tool_call_id': call.get('id') or '',
                                     'content': content})

        # 工具步数耗尽：禁用工具，强制模型基于已有结果收口。
        messages.append({
            'role': 'user',
            'content': ('已达到工具调用上限。请只基于上面已经返回的工具结果'
                        '直接回答；数据不足就说明缺什么，不要再调用工具。'),
        })
        with span('llm.final', **{'llm.model': model,
                                  'llm.step': max_steps + 1}) as final_span:
            t0 = time.perf_counter()
            data = chat_fn(messages, [], model)
            if data.get('usage'):
                for k in usage:
                    usage[k] += int(data['usage'].get(k) or 0)
            final_span.set_attribute(
                'llm.latency_ms',
                round((time.perf_counter() - t0) * 1000, 1))
            final_span.set_attribute('llm.total_tokens',
                                     usage['total_tokens'])
            final_span.set_attribute('llm.tool_calls', 0)
            choices = data.get('choices') or []
            answer = ''
            if choices:
                answer = (choices[0].get('message') or {}).get('content') or ''
                final_span.set_attribute(
                    'llm.finish_reason',
                    choices[0].get('finish_reason') or '')

        ok = bool(answer.strip())
        if not ok:
            answer = FALLBACK_EMPTY
        root.set_attribute('agent.fallback', True)
        root.set_attribute('agent.tool_steps', max_steps)
        _finish_root(root, answer, max_steps + 1, usage, ok=ok)
        return {'answer': answer, 'trace': trace, 'usage': usage,
                'steps': max_steps + 1, 'model': model,
                'fallback': True, 'trace_id': trace_id()}


def main():
    ap = argparse.ArgumentParser(prog='review-agent-chat')
    ap.add_argument('question', nargs='?', default='')
    ap.add_argument('--model', default=None)
    ap.add_argument('--max-steps', type=int, default=4)
    ap.add_argument('--trace', action='store_true')
    ap.add_argument('--list-models', action='store_true')
    args = ap.parse_args()
    if args.list_models:
        try:
            print('\n'.join(list_models()))
        except RuntimeError as e:
            print(f'错误：{e}', file=sys.stderr)
            return 2
        return 0
    if not args.question:
        ap.error('需要一个问题，或使用 --list-models')
    try:
        out = run(args.question, args.model, args.max_steps)
    except RuntimeError as e:
        print(f'错误：{e}', file=sys.stderr)
        return 2
    print(out['answer'])
    if args.trace:
        print('\n--- trace ---')
        print(json.dumps({'model': out['model'], 'steps': out['steps'],
                          'trace_id': out.get('trace_id'),
                          'usage': out['usage'],
                          'trace': out['trace']},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
