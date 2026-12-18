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

from .prompts import SYSTEM_PROMPT
from .tool_specs import TOOLS, ToolError, dispatch, tool_result_content

DEFAULT_BASE = 'https://api.deepseek.com/v1'
DEFAULT_MODEL = 'deepseek-flash'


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
        'tools': tools,
        'tool_choice': 'auto',
        'temperature': 0,
    }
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


def run(question, model=None, max_steps=4, chat_fn=None,
        system_prompt=None):
    """跑一轮问答，返回 {answer, trace, usage, steps}。"""
    chat_fn = chat_fn or chat
    model = model or os.environ.get('DEEPSEEK_MODEL', DEFAULT_MODEL)
    messages = [
        {'role': 'system', 'content': system_prompt or SYSTEM_PROMPT},
        {'role': 'user', 'content': question},
    ]
    trace, usage = [], {'prompt_tokens': 0, 'completion_tokens': 0,
                        'total_tokens': 0}

    for step in range(1, max_steps + 1):
        data = chat_fn(messages, TOOLS, model)
        if data.get('usage'):
            for k in usage:
                usage[k] += int(data['usage'].get(k) or 0)
        choices = data.get('choices') or []
        if not choices:
            raise RuntimeError(f'DeepSeek 返回没有 choices：{str(data)[:200]}')
        msg = choices[0].get('message') or {}
        calls = msg.get('tool_calls') or []
        messages.append(_assistant_message(msg))
        if not calls:
            return {'answer': msg.get('content') or '', 'trace': trace,
                    'usage': usage, 'steps': step, 'model': model}

        for call in calls:
            name = (call.get('function') or {}).get('name') or ''
            raw = (call.get('function') or {}).get('arguments') or '{}'
            t0 = time.perf_counter()
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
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
            trace.append({'step': step, 'tool': name, 'args': args,
                          'ok': ok, 'error': error, 'latency_ms': elapsed,
                          'result': result})
            messages.append({'role': 'tool',
                             'tool_call_id': call.get('id') or '',
                             'content': content})

    return {'answer': f'工具调用超过 {max_steps} 步，已停止。',
            'trace': trace, 'usage': usage, 'steps': max_steps,
            'model': model}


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
                          'usage': out['usage'],
                          'trace': out['trace']},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
