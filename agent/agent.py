# -*- coding: utf-8 -*-
"""单 Agent：只读工具 + function calling（模型走 agent.llm 适配层）。

配置（按优先级）：
    LLM_PROVIDER=deepseek|doubao
    DeepSeek: DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL
    doubao:   DOUBAO_BASE_URL / DOUBAO_API_KEY / DOUBAO_MODEL

用法：
    python -m agent.agent "2026-12-18 的情绪和题材排名"
    python -m agent.agent "..." --trace
"""
import argparse
import json
import os
import sys
import time

from opentelemetry.trace import Status, StatusCode

from . import llm, profile, prompts
from .tool_specs import TOOLS, ToolError, dispatch, tool_result_content
from .tracing import (context_of, detached_span, span, span_trace_id,
                      trace_id)

DEFAULT_BASE = llm.DEFAULT_DEEPSEEK_BASE
DEFAULT_MODEL = llm.DEFAULT_DEEPSEEK_MODEL
FALLBACK_EMPTY = '工具调用超过上限，且模型未返回可用回答。'


def api_key():
    return llm.api_key()


def chat(messages, tools, model):
    return llm.chat(messages, tools, model)


def list_models():
    return llm.list_models()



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


def build_messages(question, system_prompt=None, history=None):
    system = system_prompt or prompts.system_prompt()
    turns = [t for t in (history or []) if t.get('content')][-8:]
    if turns:
        system += ('\n\n当前是连续对话：用户可能在追问上文。先结合历史理解指代和省略'
                   '（如「它」「这个题材」「那昨天呢」），再重新调用工具核对数字；'
                   '历史里的数字不能直接复用。')
    messages = [{'role': 'system', 'content': system}]
    for turn in turns:
        role = 'assistant' if turn.get('role') == 'assistant' else 'user'
        messages.append({'role': role, 'content': str(turn['content'])})
    messages.append({'role': 'user', 'content': question})
    return messages




def _policy_gate(question, answer, model, usage):
    """用户版可选合规闸门；返回 (answer, meta)，默认关闭。"""
    if not profile.policy_gate_enabled():
        return answer, None
    from . import policy
    result = policy.check(question, answer, model=model)
    for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
        usage[key] = usage.get(key, 0) + int(
            (result.get('usage') or {}).get(key) or 0)
    return result['answer'], {'allowed': result['allowed'],
                              'risk': result['risk'],
                              'reasons': result['reasons']}

def run(question, model=None, max_steps=4, chat_fn=None,
        system_prompt=None, history=None, tools=None):
    """跑一轮问答，返回 {answer, trace, usage, steps, trace_id}。

    history 是最近几轮 [{'role': 'user'|'assistant', 'content': ...}]，
    只用来理解指代和省略；历史里的数字不作为答案依据。
    tools 可传工具 schema 子集（多 Agent 角色隔离用），默认全部。
    """
    chat_fn = chat_fn or chat
    model = model or llm.model_name()
    active_tools = tools or TOOLS
    messages = build_messages(question, system_prompt, history)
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
                    data = chat_fn(messages, active_tools, model)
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
                    answer, policy_meta = _policy_gate(question, answer, model,
                                                       usage)
                    _finish_root(root, answer, step, usage)
                    out = {'answer': answer, 'trace': trace,
                           'usage': usage, 'steps': step, 'model': model,
                           'trace_id': trace_id()}
                    if policy_meta:
                        out['policy'] = policy_meta
                    return out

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


def _tool_call_message(calls):
    return {'role': 'assistant', 'content': None,
            'tool_calls': [
                {'id': slot['id'] or f'call_{idx}', 'type': 'function',
                 'function': {'name': slot['name'],
                              'arguments': slot['arguments'] or '{}'}}
                for idx, slot in sorted(calls.items())]}


def run_stream(question, model=None, max_steps=4, history=None,
               stream_fn=None, system_prompt=None):
    """流式问答：逐步产出事件 dict。

    {'type': 'delta', 'text': ...}                      —— 回答片段
    {'type': 'step', 'tool': ..., 'ok': ..., ...}       —— 工具调用结果
    {'type': 'done', 'answer': ..., 'trace': ..., ...}  —— 最终结果（字段同 run()）
    """
    stream_fn = stream_fn or llm.chat_stream
    model = model or llm.model_name()
    gate_on = profile.policy_gate_enabled()
    messages = build_messages(question, system_prompt, history)
    trace, usage = [], {'prompt_tokens': 0, 'completion_tokens': 0,
                        'total_tokens': 0}
    state = {}
    holder = {}

    def consume(msgs, tools, step):
        content, calls = [], {}
        with detached_span('llm.chat', holder.get('ctx'),
                           **{'llm.model': model, 'llm.step': step}) as llm_span:
            t0 = time.perf_counter()
            for chunk in stream_fn(msgs, tools, model):
                for k in usage:
                    usage[k] += int((chunk.get('usage') or {}).get(k) or 0)
                for choice in chunk.get('choices') or []:
                    delta = choice.get('delta') or {}
                    text = delta.get('content')
                    if text:
                        content.append(text)
                        yield ('delta', text)
                    for tc in delta.get('tool_calls') or []:
                        idx = tc.get('index', 0)
                        slot = calls.setdefault(
                            idx, {'id': '', 'name': '', 'arguments': ''})
                        if tc.get('id'):
                            slot['id'] = tc['id']
                        fn = tc.get('function') or {}
                        if fn.get('name'):
                            slot['name'] += fn['name']
                        if fn.get('arguments'):
                            slot['arguments'] += fn['arguments']
            llm_span.set_attribute(
                'llm.latency_ms', round((time.perf_counter() - t0) * 1000, 1))
            llm_span.set_attribute('llm.total_tokens', usage['total_tokens'])
            llm_span.set_attribute('llm.tool_calls', len(calls))
        state['content'] = ''.join(content)
        state['calls'] = calls

    with detached_span('agent.run', **{
            'agent.question': question, 'agent.model': model,
            'agent.max_steps': max_steps, 'agent.stream': True}) as root:
        holder['ctx'] = context_of(root)
        for step in range(1, max_steps + 1):
            for kind, text in consume(messages, TOOLS, step):
                if kind == 'delta' and not gate_on:
                    yield {'type': 'delta', 'text': text}
            content, calls = state['content'], state['calls']
            if not calls:
                answer = content or ''
                answer, policy_meta = _policy_gate(question, answer, model,
                                                   usage)
                _finish_root(root, answer, step, usage)
                done = {'type': 'done', 'answer': answer, 'trace': trace,
                        'usage': usage, 'steps': step, 'model': model,
                        'fallback': False, 'trace_id': span_trace_id(root)}
                if policy_meta:
                    done['policy'] = policy_meta
                yield done
                return

            messages.append(_tool_call_message(calls))
            for idx in sorted(calls):
                call = calls[idx]
                name = call['name'] or ''
                raw = call['arguments'] or '{}'
                t0 = time.perf_counter()
                with detached_span(f'tool.{name or "unknown"}',
                                   holder.get('ctx'),
                                   **{'tool.name': name, 'tool.step': step,
                                      'tool.arguments': raw}) as tool_span:
                    try:
                        args = json.loads(raw) if isinstance(raw, str) else raw
                        result = dispatch(name, args)
                        ok, error = True, None
                    except (json.JSONDecodeError, ToolError) as e:
                        args, result, ok = raw, None, False
                        error = f'{type(e).__name__}: {e}'
                    except Exception as e:  # noqa: BLE001
                        args, result, ok = raw, None, False
                        error = f'{type(e).__name__}: {e}'
                    elapsed = round((time.perf_counter() - t0) * 1000, 1)
                    payload = (tool_result_content(result) if ok
                               else tool_result_content({'error': error}))
                    tool_span.set_attribute('tool.ok', ok)
                    tool_span.set_attribute('tool.latency_ms', elapsed)
                    tool_span.set_attribute(
                        'tool.result_bytes', len(payload.encode('utf-8')))
                    if error:
                        tool_span.set_attribute('tool.error', error)
                    tool_span.set_status(Status(
                        StatusCode.OK if ok else StatusCode.ERROR, error or ''))
                trace.append({'step': step, 'tool': name, 'args': args,
                              'ok': ok, 'error': error, 'latency_ms': elapsed,
                              'result': result})
                messages.append({'role': 'tool',
                                 'tool_call_id': call['id'] or f'call_{idx}',
                                 'content': payload})
                yield {'type': 'step', 'step': step, 'tool': name, 'ok': ok,
                       'latency_ms': elapsed, 'error': error}

        messages.append({
            'role': 'user',
            'content': ('已达到工具调用上限。请只基于上面已经返回的工具结果'
                        '直接回答；数据不足就说明缺什么，不要再调用工具。'),
        })
        for kind, text in consume(messages, [], max_steps + 1):
            if kind == 'delta' and not gate_on:
                yield {'type': 'delta', 'text': text}
        answer = (state['content'] or '').strip()
        ok = bool(answer)
        if not ok:
            answer = FALLBACK_EMPTY
        root.set_attribute('agent.fallback', True)
        answer, policy_meta = _policy_gate(question, answer, model, usage)
        _finish_root(root, answer, max_steps + 1, usage, ok=ok)
        done = {'type': 'done', 'answer': answer, 'trace': trace,
                'usage': usage, 'steps': max_steps + 1, 'model': model,
                'fallback': True, 'trace_id': span_trace_id(root)}
        if policy_meta:
            done['policy'] = policy_meta
        yield done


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
