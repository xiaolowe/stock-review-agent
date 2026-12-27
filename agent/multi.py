# -*- coding: utf-8 -*-
"""P4 实验：Planner → 单 Agent 执行器 → Verifier 的最小多 Agent 链路。

只用评测开关打开，不改变线上默认链路；任何一步失败都退回单 Agent 的回答。
"""
import json

from . import llm, prompts
from .agent import run as run_single

PLANNER_PROMPT = """你是 A 股复盘 Agent 的规划器。只做规划，不回答问题、不编数字、不调用工具。
执行器可用：情绪/排名/天梯/宽度/区间、题材档案/成员/对比/资金、题材资讯、市场资讯、
公告与研报、口径知识库。请输出 1–3 条简短计划：先查什么、可能用哪些工具、需要注意的口径。
不要超过 120 字。"""

VERIFIER_PROMPT = """你是回答核对器。只根据下面给出的工具结果核对回答，不调用工具、不补充新事实。
检查：数字、日期、题材/股票名、引用链接是否都能在工具结果中找到；是否出现工具结果之外的断言。
通用风险提示（A 股 T+1、不构成投资建议）和口径知识库里的定义不算新增事实，可以保留。
只输出 JSON：
- 没问题：{"ok": true, "issues": [], "answer": ""}
- 有问题：{"ok": false, "issues": ["..."], "answer": "修订后的完整回答"}
修订只能删除或改正无依据内容，保留原有结论和引用，不能新增事实。"""


def _usage_add(total, usage):
    for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
        total[key] = total.get(key, 0) + int((usage or {}).get(key) or 0)


def _chat_text(messages, model, chat_fn):
    data = chat_fn(messages, None, model)
    choices = data.get('choices') or []
    msg = (choices[0].get('message') if choices else {}) or {}
    return (msg.get('content') or '').strip(), (data.get('usage') or {})


def parse_json(text):
    text = (text or '').strip()
    if text.startswith('```'):
        text = text.strip('`').strip()
        if text.lower().startswith('json'):
            text = text[4:].strip()
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None


def evidence_text(trace, per_item=2500, total=12000):
    parts = []
    for item in trace or []:
        if not item.get('ok'):
            continue
        try:
            result = json.dumps(item.get('result'), ensure_ascii=False)
        except (TypeError, ValueError):
            result = str(item.get('result'))
        parts.append(
            f"[{item.get('tool')}] args={json.dumps(item.get('args'), ensure_ascii=False)} "
            f"result={result[:per_item]}")
        if sum(len(p) for p in parts) >= total:
            break
    return '\n'.join(parts)[:total]


def run(question, model=None, max_steps=4, history=None,
        system_prompt=None, chat_fn=None):
    """Planner → 单 Agent 执行 → Verifier；失败时退回单 Agent 结果。"""
    chat_fn = chat_fn or llm.chat
    model = model or llm.model_name()
    plan, planner_usage = '', {}
    try:
        plan, planner_usage = _chat_text(
            [{'role': 'system', 'content': PLANNER_PROMPT},
             {'role': 'user', 'content': question}], model, chat_fn)
    except Exception as exc:  # noqa: BLE001
        plan = f'(planner failed: {exc})'

    base = system_prompt or prompts.system_prompt()
    hint = base
    if plan and not plan.startswith('(planner failed'):
        hint = f'{base}\n\n规划器建议（仅供参考，数字仍以工具结果为准）：\n{plan}'
    out = run_single(question, model=model, max_steps=max_steps,
                     chat_fn=chat_fn, system_prompt=hint, history=history)
    _usage_add(out.setdefault('usage', {}), planner_usage)

    evidence = evidence_text(out.get('trace'))
    verdict = {'ok': None, 'issues': [], 'revised': False, 'error': ''}
    if evidence:
        try:
            text, usage = _chat_text([
                {'role': 'system', 'content': VERIFIER_PROMPT},
                {'role': 'user', 'content':
                    f'问题：{question}\n\n回答：\n{out.get("answer") or ""}\n\n'
                    f'工具结果：\n{evidence}'},
            ], model, chat_fn)
            _usage_add(out['usage'], usage)
            data = parse_json(text)
            if data is None:
                verdict['error'] = 'verifier JSON 解析失败'
            else:
                verdict['ok'] = bool(data.get('ok'))
                verdict['issues'] = [str(x)[:200] for x in
                                     (data.get('issues') or [])][:5]
                revised = str(data.get('answer') or '').strip()
                if verdict['ok'] is False and revised:
                    out['answer'] = revised
                    verdict['revised'] = True
        except Exception as exc:  # noqa: BLE001
            verdict['error'] = f'{type(exc).__name__}: {exc}'
    out['multi'] = {'plan': plan, 'verifier': verdict}
    return out
